"""Manual search keeps working without the embedding model, and says how it searched."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from core.nim import NimUnavailableError
from packs.fieldops import tools as server
from packs.fieldops.retrieval import Retriever
from tests.conftest import FakeEmbedder, FakeReranker


class Down:
    """Stands in for a hosted model that is unavailable, and counts how often it was asked."""

    model, calls = "down", 0

    def _fail(self, *_: Any, **__: Any) -> Any:
        self.calls += 1
        raise NimUnavailableError("degraded")

    embed = rerank = _fail


def _use(monkeypatch: pytest.MonkeyPatch, embedder: Any, reranker: Any, index: Path) -> None:
    monkeypatch.setattr(server, "_retriever", Retriever(embedder, reranker, index))


def test_no_index_uses_keyword_search_and_calls_no_model(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    down = Down()
    _use(monkeypatch, down, down, tmp_path / "nothing-here")
    out = server.search_manuals("CX-400 journal bearing wear vibration", asset_type="compressor")
    assert (out["search"], out["rerank"]) == ("keyword", False) and "not built" in out["note"]
    assert len(out["passages"]) == 4 and down.calls == 0
    scores = [p["keyword_score"] for p in out["passages"]]
    assert scores == sorted(scores, reverse=True) and out["passages"][0]["doc_id"].startswith("MAN-CX400")
    assert all(p["vector_score"] is None and p["rerank_score"] is None for p in out["passages"])


def test_embedding_outage_falls_back_to_keyword(env: Path, index: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    down = Down()
    _use(monkeypatch, down, down, index)
    out = server.search_manuals("seal flush strainer")
    assert out["search"] == "keyword" and "unavailable" in out["note"] and out["passages"]
    assert down.calls == 1  # the embedder once; the reranker never


def test_rerank_outage_keeps_the_vector_order(env: Path, index: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, FakeEmbedder(), Down(), index)
    out = server.search_manuals("seal flush strainer")
    assert (out["search"], out["rerank"]) == ("vector", False) and "not reranked" in out["note"]
    assert [p["vector_rank"] for p in out["passages"]] == [1, 2, 3, 4]


def test_keyword_filter_odd_input_and_no_match(env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, FakeEmbedder(), FakeReranker(), tmp_path / "nothing-here")
    pump = server.search_manuals("alarm limits", asset_type="pump")["passages"]
    assert pump and not any(p["doc_id"].startswith("MAN-CX400") for p in pump)
    assert server.search_manuals('seal "leak (AND) OR: *')["passages"]
    assert server.search_manuals("zzzqq")["passages"] == []


def test_keyword_passages_count_as_returned_for_the_citation_check(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, FakeEmbedder(), FakeReranker(), tmp_path / "nothing-here")
    server.RETURNED_CHUNKS.clear()
    out = server.search_manuals("bearing clearance")
    assert {p["chunk_id"] for p in out["passages"]} <= set().union(*server.RETURNED_CHUNKS.values())


def test_the_index_is_picked_up_once_it_exists(env: Path, index: Path, tmp_path: Path) -> None:
    link = tmp_path / "later"
    r = Retriever(FakeEmbedder(), FakeReranker(), link)  # type: ignore[arg-type]
    assert r.search("bearing").method == "keyword"
    link.rmdir() if link.is_dir() else None
    link.symlink_to(index)
    assert r.search("bearing").method == "vector"
    with pytest.raises(NimUnavailableError):
        Retriever(FakeEmbedder(), FakeReranker(), tmp_path / "none").search("x", method="vector")  # type: ignore[arg-type]
