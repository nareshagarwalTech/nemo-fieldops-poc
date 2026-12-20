"""Hosted NIM clients for embedding and reranking, with an on-disk embedding cache.

Payloads confirmed live on 2026-12-20 (docs/STACK_NOTES.md). The key comes from NVIDIA_API_KEY and is never logged.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

import httpx

from agent.models import EMBED_MODEL, NIM_BASE_URL, NIM_RETRIEVAL_BASE_URL, RERANK_MODEL
from tools.paths import cache_dir
from tools.tracing import span

InputType = Literal["query", "passage"]


class NimUnavailableError(RuntimeError):
    """Hosted NIM returned an error such as DEGRADED or end of life."""


def _headers() -> dict[str, str]:
    key = os.environ.get("NVIDIA_API_KEY")
    if not key:
        raise NimUnavailableError("NVIDIA_API_KEY is not set")
    return {"Authorization": f"Bearer {key}", "Accept": "application/json"}


class Embedder:
    """Embeds text with the pinned Nemotron embedding model. Queries and passages use different input types."""

    def __init__(
        self,
        model: str = EMBED_MODEL,
        cache: Path | None = None,
        client: httpx.Client | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.model = model
        self.cache = (cache or cache_dir()) / "embeddings"
        self.client = client or httpx.Client(timeout=timeout)

    def _key(self, text: str, input_type: InputType) -> Path:
        digest = hashlib.sha256(f"{self.model}\x00{input_type}\x00{text}".encode()).hexdigest()
        return self.cache / digest[:2] / f"{digest}.json"

    def embed(self, texts: Sequence[str], input_type: InputType) -> list[list[float]]:
        with span("retrieval.embed", model=self.model, input_type=input_type, count=len(texts)) as s:
            out: list[list[float] | None] = []
            missing: list[int] = []
            for i, text in enumerate(texts):
                path = self._key(text, input_type)
                if path.exists():
                    out.append(json.loads(path.read_text()))
                else:
                    out.append(None)
                    missing.append(i)
            s.set_attribute("fieldops.cache_hits", len(texts) - len(missing))
            for start in range(0, len(missing), 32):
                batch = missing[start : start + 32]
                vectors = self._call([texts[i] for i in batch], input_type)
                for i, vec in zip(batch, vectors, strict=True):
                    path = self._key(texts[i], input_type)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(vec))
                    out[i] = vec
            return [v for v in out if v is not None]

    def _call(self, texts: list[str], input_type: InputType) -> list[list[float]]:
        body = {
            "model": self.model,
            "input": texts,
            "input_type": input_type,
            "encoding_format": "float",
            "truncate": "END",
        }
        try:
            resp = self.client.post(f"{NIM_BASE_URL}/embeddings", headers=_headers(), json=body)
        except httpx.HTTPError as exc:
            raise NimUnavailableError(f"embedding request failed: {type(exc).__name__}") from exc
        if resp.status_code != 200:
            raise NimUnavailableError(f"embedding returned {resp.status_code}: {resp.text[:200]}")
        data = sorted(resp.json()["data"], key=lambda d: d["index"])
        return [d["embedding"] for d in data]


class Reranker:
    def __init__(self, model: str = RERANK_MODEL, client: httpx.Client | None = None, timeout: float = 30.0) -> None:
        self.model = model
        self.client = client or httpx.Client(timeout=timeout)

    def rerank(self, query: str, passages: Sequence[str]) -> list[float]:
        """Return one relevance logit per passage, in the input order."""
        with span("retrieval.rerank", model=self.model, count=len(passages)):
            url = f"{NIM_RETRIEVAL_BASE_URL}/{self.model}/reranking"
            body = {
                "model": self.model,
                "query": {"text": query},
                "passages": [{"text": p} for p in passages],
                "truncate": "END",
            }
            try:
                resp = self.client.post(url, headers=_headers(), json=body)
            except httpx.HTTPError as exc:
                raise NimUnavailableError(f"rerank request failed: {type(exc).__name__}") from exc
            if resp.status_code != 200:
                raise NimUnavailableError(f"rerank returned {resp.status_code}: {resp.text[:200]}")
            scores = [0.0] * len(passages)
            for r in resp.json()["rankings"]:
                scores[r["index"]] = float(r["logit"])
            return scores
