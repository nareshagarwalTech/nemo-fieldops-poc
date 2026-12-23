"""Manual retrieval: top 10 by vector or by keyword, optional Nemotron rerank of vector hits, keep top 4.

Vector search is used when its index exists and the embedding model answers. Otherwise keyword search takes over, and
the result says so. Keyword hits are not reranked: when the hosted embedder is down the hosted reranker usually is too,
and on 2026-12-22 it hung for 30 seconds before failing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import lancedb

from core.nim import Embedder, NimUnavailableError, Reranker
from core.tracing import span
from packs.fieldops.index import TABLE
from packs.fieldops.keyword import keyword_search
from packs.fieldops.paths import data_dir, index_dir

CANDIDATES, TOP_K = 10, 4
Method = Literal["vector", "keyword"]


@dataclass
class Passage:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    vector_rank: int | None = None
    vector_score: float | None = None
    keyword_score: float | None = None
    rerank_score: float | None = None
    rerank_rank: int | None = None


@dataclass
class RetrievalResult:
    query: str
    rerank: bool  # whether the reranker really ordered these passages
    method: Method = "vector"
    note: str | None = None  # why this is not what was asked for
    passages: list[Passage] = field(default_factory=list)
    candidates: list[Passage] = field(default_factory=list)


class Retriever:
    def __init__(
        self, embedder: Embedder | None = None, reranker: Reranker | None = None, index: Path | None = None
    ) -> None:
        self.embedder = embedder or Embedder()
        self.reranker = reranker or Reranker()
        self.index = index
        self._table: Any = None

    def _vector_table(self) -> Any:
        """The vector table, or None while it has not been built. Checked again each time until it exists."""
        if self._table is None:
            try:
                self._table = lancedb.connect(str(self.index or index_dir())).open_table(TABLE)
            except (ValueError, OSError):
                return None
        return self._table

    def _vector(self, query: str, where: str | None) -> list[Passage]:
        with span("retrieval.embed", input_type="query"):
            qvec = self.embedder.embed([query], input_type="query")[0]
        with span("retrieval.vector_search", k=CANDIDATES) as vs:
            q = self._vector_table().search(qvec).distance_type("cosine").limit(CANDIDATES)
            if where:
                q = q.where(where, prefilter=True)
            hits = []
            for i, r in enumerate(q.to_list()):
                p = _passage(r)
                p.vector_rank, p.vector_score = i + 1, round(1.0 - float(r["_distance"]), 4)
                hits.append(p)
            vs.set_attribute("fieldops.scores", ",".join(f"{c.chunk_id}={c.vector_score}" for c in hits))
            return hits

    def _keyword(self, query: str, where: str | None) -> list[Passage]:
        with span("retrieval.keyword_search", k=CANDIDATES) as ks:
            hits = []
            for r in keyword_search(data_dir() / "manuals", query, CANDIDATES, where):
                p = _passage(r)
                p.keyword_score = round(float(r["_score"]), 4)
                hits.append(p)
            ks.set_attribute("fieldops.scores", ",".join(f"{c.chunk_id}={c.keyword_score}" for c in hits))
            return hits

    def _rerank(self, query: str, candidates: list[Passage]) -> list[Passage]:
        with span("retrieval.rerank", count=len(candidates)) as rs:
            scores = self.reranker.rerank(query, [f"{c.title}. {c.section}. {c.text}" for c in candidates])
            for c, s in zip(candidates, scores, strict=True):
                c.rerank_score = round(s, 4)
            rs.set_attribute("fieldops.scores", ",".join(f"{c.chunk_id}={c.rerank_score}" for c in candidates))
        ordered = sorted(candidates, key=lambda c: c.rerank_score or 0.0, reverse=True)
        for i, c in enumerate(ordered):
            c.rerank_rank = i + 1
        return ordered

    def search(
        self, query: str, rerank: bool = True, asset_type: str | None = None, method: Method | None = None
    ) -> RetrievalResult:
        """`method` forces one kind of search, for evals. By default vector is tried first."""
        with span("retrieval.search", query=query, rerank=rerank, asset_type=asset_type) as root:
            where = f"asset_type = '{asset_type.replace(chr(39), '')}'" if asset_type else None
            used: Method = "keyword"
            note, candidates = None, []
            if method != "keyword":
                if self._vector_table() is None:
                    note = "keyword search: the vector index is not built"
                else:
                    try:
                        candidates, used = self._vector(query, where), "vector"
                    except NimUnavailableError:
                        note = "keyword search: the embedding model is unavailable"
                if method == "vector" and used != "vector":
                    raise NimUnavailableError(note)
            if used == "keyword":
                candidates = self._keyword(query, where)
            ordered, reranked = candidates, False
            if rerank and candidates and used == "vector":
                try:
                    ordered, reranked = self._rerank(query, candidates), True
                except NimUnavailableError:
                    note = "not reranked: the rerank model is unavailable"
            top = ordered[:TOP_K]
            root.set_attribute("fieldops.top_chunks", ",".join(p.chunk_id for p in top))
            root.set_attribute("fieldops.method", used)
            root.set_attribute("fieldops.reranked", reranked)
            return RetrievalResult(query, reranked, used, note, top, candidates)


def _passage(r: dict[str, Any]) -> Passage:
    return Passage(**{k: r[k] for k in ("chunk_id", "doc_id", "title", "section", "text")})
