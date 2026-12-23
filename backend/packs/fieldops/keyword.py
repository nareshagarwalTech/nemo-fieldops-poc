"""Keyword search over the manuals, so manual search keeps working when the hosted embedding model is down.

120 passages index in well under a second, so each process builds its own copy on first use and there is no file to
ship or to go stale.
"""

from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.keyword import build_table, search_table
from core.tracing import span
from packs.fieldops.chunking import chunk_all, embedding_text


@lru_cache(maxsize=4)
def keyword_table(manual_dir: Path) -> Any:
    with span("index.build_keyword", manuals=str(manual_dir)):
        return build_table([{**asdict(c), "search_text": embedding_text(c)} for c in chunk_all(manual_dir)])


def keyword_search(manual_dir: Path, query: str, limit: int, where: str | None = None) -> list[dict[str, Any]]:
    return search_table(keyword_table(manual_dir), query, limit, where)
