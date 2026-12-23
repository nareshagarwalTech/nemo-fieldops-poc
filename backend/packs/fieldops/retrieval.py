"""Manual retrieval: embed the query, vector top 10, optional Nemotron rerank, keep top 4."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import lancedb

from core.nim import Embedder, Reranker
from core.tracing import span
from packs.fieldops.index import TABLE
from packs.fieldops.paths import index_dir

CANDIDATES, TOP_K = 10, 4


@dataclass
class Passage:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    vector_rank: int
    vector_score: float
    rerank_score: float | None = None
    rerank_rank: int | None = None


@dataclass
class RetrievalResult:
    query: str
    rerank: bool
    passages: list[Passage] = field(default_factory=list)
    candidates: list[Passage] = field(default_factory=list)


class Retriever:
    def __init__(
        self, embedder: Embedder | None = None, reranker: Reranker | None = None, index: Path | None = None
    ) -> None:
        self.embedder = embedder or Embedder()
        self.reranker = reranker or Reranker()
        self.table = lancedb.connect(str(index or index_dir())).open_table(TABLE)

    def search(self, query: str, rerank: bool = True, asset_type: str | None = None) -> RetrievalResult:
        with span("retrieval.search", query=query, rerank=rerank, asset_type=asset_type) as root:
            with span("retrieval.embed", input_type="query"):
                qvec = self.embedder.embed([query], input_type="query")[0]
            with span("retrieval.vector_search", k=CANDIDATES) as vs:
                q = self.table.search(qvec).distance_type("cosine").limit(CANDIDATES)  # type: ignore[attr-defined]
                if asset_type:
                    q = q.where(f"asset_type = '{asset_type.replace(chr(39), '')}'", prefilter=True)
                rows = q.to_list()
            candidates = [
                Passage(
                    chunk_id=r["chunk_id"],
                    doc_id=r["doc_id"],
                    title=r["title"],
                    section=r["section"],
                    text=r["text"],
                    vector_rank=i + 1,
                    vector_score=round(1.0 - float(r["_distance"]), 4),
                )
                for i, r in enumerate(rows)
            ]
            vs.set_attribute("fieldops.scores", ",".join(f"{c.chunk_id}={c.vector_score}" for c in candidates))
            if rerank and candidates:
                with span("retrieval.rerank", count=len(candidates)) as rs:
                    scores = self.reranker.rerank(query, [f"{c.title}. {c.section}. {c.text}" for c in candidates])
                    for c, s in zip(candidates, scores, strict=True):
                        c.rerank_score = round(s, 4)
                    rs.set_attribute("fieldops.scores", ",".join(f"{c.chunk_id}={c.rerank_score}" for c in candidates))
                ordered = sorted(candidates, key=lambda c: c.rerank_score or 0.0, reverse=True)
                for i, c in enumerate(ordered):
                    c.rerank_rank = i + 1
            else:
                ordered = candidates
            top = ordered[:TOP_K]
            root.set_attribute("fieldops.top_chunks", ",".join(p.chunk_id for p in top))
            return RetrievalResult(query=query, rerank=rerank, passages=top, candidates=candidates)
