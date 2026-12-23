"""Keyword search over the manuals: LanceDB full-text search (BM25), built in memory from the manual files.

It needs no model, so manual search keeps working when the hosted embedding model is down. 120 passages index in
well under a second, so each process builds its own copy on first use and there is no file to ship or to go stale.
"""

from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from typing import Any

import lancedb
from lancedb.index import FTS
from lancedb.query import MatchQuery

from core.tracing import span
from packs.fieldops.chunking import chunk_all, embedding_text


@lru_cache(maxsize=4)
def keyword_table(manual_dir: Path) -> Any:
    with span("index.build_keyword", manuals=str(manual_dir)):
        rows = [{**asdict(c), "search_text": embedding_text(c)} for c in chunk_all(manual_dir)]
        table = lancedb.connect("memory://").create_table("manual_keywords", data=rows)
        table.create_index("search_text", config=FTS())
        return table


def keyword_search(manual_dir: Path, query: str, limit: int, where: str | None = None) -> list[dict[str, Any]]:
    """Best matches first, each with a BM25 `_score`. MatchQuery takes the text as words, never as query syntax."""
    match = MatchQuery(query, "search_text")  # type: ignore[call-arg]  # defaults come from pydantic
    q = keyword_table(manual_dir).search(match, query_type="fts").limit(limit)
    if where:
        q = q.where(where, prefilter=True)
    return list(q.to_list())
