"""Contracts, terms and playbooks as citable passages: one passage per numbered section, `<doc_id>#s<number>`."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.keyword import build_table, search_table
from core.tracing import span

TOP_K = 4


@dataclass(frozen=True)
class Passage:
    chunk_id: str
    doc_id: str
    title: str
    kind: str
    tenant_id: str  # a tenant, or "all" for shared playbooks and policies
    contract_id: str
    section: str
    text: str


def passages(folder: Path) -> list[Passage]:
    out = []
    for path in sorted(folder.glob("*.md")):
        head, body = path.read_text(encoding="utf-8").removeprefix("---\n").split("\n---\n", 1)
        meta = dict(line.split(": ", 1) for line in head.splitlines())
        for m in re.finditer(r"^## (\d+)\. (.+?)\n\n(.*?)(?=\n## |\Z)", body, re.S | re.M):
            out.append(
                Passage(
                    chunk_id=f"{meta['doc_id']}#s{m.group(1)}",
                    doc_id=meta["doc_id"],
                    title=meta["title"],
                    kind=meta["kind"],
                    tenant_id=meta["tenant_id"],
                    contract_id=meta["contract_id"],
                    section=m.group(2),
                    text=m.group(3).strip(),
                )
            )
    return out


@lru_cache(maxsize=4)
def _table(folder: Path) -> Any:
    with span("index.build_keyword", documents=str(folder)):
        return build_table(
            [{**asdict(p), "search_text": f"{p.title}. {p.section}. {p.text}"} for p in passages(folder)]
        )


def search(folder: Path, query: str, tenant_id: str, contract_id: str | None = None) -> list[dict[str, Any]]:
    """The best passages this tenant may read. With a contract ID, other customers' contracts are left out."""
    if not re.fullmatch(r"[a-z]+", tenant_id) or (contract_id and not re.fullmatch(r"[A-Z0-9\-]+", contract_id)):
        raise ValueError("not a valid tenant or contract ID")
    where = f"tenant_id IN ('{tenant_id}', 'all')"
    if contract_id:
        where += f" AND contract_id IN ('{contract_id}', 'none')"
    with span("documents.search", query=query, tenant_id=tenant_id, contract_id=contract_id) as s:
        hits = search_table(_table(folder), query, TOP_K, where)
        s.set_attribute("fieldops.top_chunks", ",".join(h["chunk_id"] for h in hits))
    keep = ("chunk_id", "doc_id", "title", "section", "text")
    return [{k: h[k] for k in keep} | {"score": round(float(h["_score"]), 4)} for h in hits]
