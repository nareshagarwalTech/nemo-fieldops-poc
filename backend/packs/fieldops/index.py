"""Build the LanceDB index of manual chunks. Run: python -m packs.fieldops.index (from backend/)."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import lancedb

from core.nim import Embedder
from core.tracing import span
from packs.fieldops.chunking import chunk_all, embedding_text
from packs.fieldops.paths import data_dir, index_dir

TABLE = "manual_chunks"


def build_index(manual_dir: Path | None = None, out_dir: Path | None = None, embedder: Embedder | None = None) -> int:
    manual_dir = manual_dir or data_dir() / "manuals"
    out_dir = out_dir or index_dir()
    embedder = embedder or Embedder()
    with span("index.build", manuals=str(manual_dir)):
        chunks = chunk_all(manual_dir)
        vectors = embedder.embed([embedding_text(c) for c in chunks], input_type="passage")
        rows = [{**asdict(c), "vector": v} for c, v in zip(chunks, vectors, strict=True)]
        out_dir.mkdir(parents=True, exist_ok=True)
        db = lancedb.connect(str(out_dir))
        db.create_table(TABLE, data=rows, mode="overwrite")
        (out_dir / "manifest.json").write_text(
            json.dumps({"embed_model": embedder.model, "chunks": len(rows), "dim": len(vectors[0])}, indent=2) + "\n"
        )
        return len(rows)


if __name__ == "__main__":
    print(f"indexed {build_index()} chunks into {index_dir()}")
