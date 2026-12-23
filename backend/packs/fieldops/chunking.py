"""Section-aware chunking of the synthetic manuals.

A chunk never crosses a section boundary. Sections longer than MAX_TOKENS are split into windows of
TARGET_TOKENS with OVERLAP_TOKENS overlap. Token counts are estimated as words x 1.3 (no tokenizer download).
The synthetic sections are short (about 80-200 tokens), so most sections become one chunk.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

TARGET_TOKENS, MAX_TOKENS, OVERLAP_TOKENS = 500, 600, 80
TOKENS_PER_WORD = 1.3


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    asset_type: str
    equipment_class: str
    model: str
    text: str


def _front_matter(raw: str) -> tuple[dict[str, str], str]:
    m = re.match(r"^---\n(.*?)\n---\n", raw, re.S)
    if not m:
        raise ValueError("manual has no front matter")
    meta = dict(line.split(": ", 1) for line in m.group(1).splitlines())
    return meta, raw[m.end() :]


def _windows(words: list[str]) -> list[list[str]]:
    size = int(TARGET_TOKENS / TOKENS_PER_WORD)
    step = size - int(OVERLAP_TOKENS / TOKENS_PER_WORD)
    return [words[i : i + size] for i in range(0, max(1, len(words) - int(OVERLAP_TOKENS / TOKENS_PER_WORD)), step)]


def chunk_manual(path: Path) -> list[Chunk]:
    meta, body = _front_matter(path.read_text(encoding="utf-8"))
    chunks: list[Chunk] = []
    for m in re.finditer(r"^## (\d+)\. (.+?)\n\n(.*?)(?=\n## |\Z)", body, re.S | re.M):
        num, section, text = m.group(1), m.group(2).strip(), m.group(3).strip()
        words = text.split()
        parts = [words] if len(words) * TOKENS_PER_WORD <= MAX_TOKENS else _windows(words)
        for j, part in enumerate(parts):
            suffix = f"-{j + 1}" if len(parts) > 1 else ""
            chunks.append(
                Chunk(
                    chunk_id=f"{meta['doc_id']}#s{num}{suffix}",
                    doc_id=meta["doc_id"],
                    title=meta["title"],
                    section=section,
                    asset_type=meta["asset_type"],
                    equipment_class=meta["equipment_class"],
                    model=meta["model"],
                    text=" ".join(part),
                )
            )
    return chunks


def chunk_all(manual_dir: Path) -> list[Chunk]:
    return [c for p in sorted(manual_dir.glob("*.md")) for c in chunk_manual(p)]


def embedding_text(c: Chunk) -> str:
    """What gets embedded: title and section give the passage context the bare text lacks."""
    return f"{c.title}. {c.section}. {c.text}"
