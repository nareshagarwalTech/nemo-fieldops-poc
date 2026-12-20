"""Shared fixtures: a fresh synthetic dataset and a fake (offline) embedder per test session."""

from __future__ import annotations

import hashlib
import math
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "data"))


class FakeEmbedder:
    """Deterministic hashed bag-of-words vectors: good enough to exercise retrieval without NIM."""

    model = "fake-embed"
    dim = 256

    def __init__(self) -> None:
        self.calls: list[tuple[int, str]] = []

    def embed(self, texts, input_type):  # type: ignore[no-untyped-def]
        self.calls.append((len(texts), input_type))
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1.0  # noqa: S324 - not security
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class FakeReranker:
    model = "fake-rerank"

    def rerank(self, query, passages):  # type: ignore[no-untyped-def]
        q = set(re.findall(r"[a-z0-9]+", query.lower()))
        return [float(len(q & set(re.findall(r"[a-z0-9]+", p.lower())))) for p in passages]


@pytest.fixture(scope="session")
def dataset(tmp_path_factory: pytest.TempPathFactory) -> Path:
    import generate

    out = tmp_path_factory.mktemp("generated")
    generate.generate(generate.DEFAULT_SEED, out)
    return out


@pytest.fixture(scope="session")
def index(dataset: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    from tools.index import build_index

    out = tmp_path_factory.mktemp("index")
    build_index(dataset / "manuals", out, embedder=FakeEmbedder())  # type: ignore[arg-type]
    return out


@pytest.fixture()
def env(dataset: Path, index: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the tools at a private copy of the CMMS so writes do not leak between tests."""
    import shutil

    db = tmp_path / "cmms.sqlite"
    shutil.copy(dataset / "cmms.sqlite", db)
    monkeypatch.setenv("FIELDOPS_DATA_DIR", str(dataset))
    monkeypatch.setenv("FIELDOPS_INDEX_DIR", str(index))
    monkeypatch.setenv("FIELDOPS_CMMS_PATH", str(db))
    from tools import server
    from tools.retrieval import Retriever

    monkeypatch.setattr(server, "_retriever", Retriever(FakeEmbedder(), FakeReranker(), index))  # type: ignore[arg-type]
    return db
