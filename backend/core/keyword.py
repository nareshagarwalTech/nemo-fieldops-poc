"""Keyword search (BM25) with LanceDB full-text search, held in memory. It needs no model and no files.

Every pack that searches documents can build a table here from its own passages. Rows need a `search_text` column.
"""

from __future__ import annotations

from typing import Any

import lancedb
from lancedb.index import FTS
from lancedb.query import MatchQuery


def build_table(rows: list[dict[str, Any]]) -> Any:
    table = lancedb.connect("memory://").create_table("passages", data=rows)
    table.create_index("search_text", config=FTS())
    return table


def search_table(table: Any, query: str, limit: int, where: str | None = None) -> list[dict[str, Any]]:
    """Best matches first, each with a BM25 `_score`. MatchQuery takes the text as words, never as query syntax."""
    match = MatchQuery(query, "search_text")  # type: ignore[call-arg]  # defaults come from pydantic
    q = table.search(match, query_type="fts").limit(limit)
    if where:
        q = q.where(where, prefilter=True)
    return list(q.to_list())
