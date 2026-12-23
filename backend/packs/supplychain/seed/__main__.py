"""Write the seeded data: `python -m packs.supplychain.seed [--seed N] [--out DIR] [--answers FILE]`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from packs.supplychain.paths import answers_path, desk_dir
from packs.supplychain.seed.documents import build_documents
from packs.supplychain.seed.golden import build_golden
from packs.supplychain.seed.stream import build_events
from packs.supplychain.seed.world import build_world

DEFAULT_SEED = 20260921


def write(seed: int, out: Path, answers: Path) -> dict[str, int]:
    world = build_world(seed)
    events = build_events(world)
    docs = build_documents(world)
    golden = build_golden(world, events)
    (out / "documents").mkdir(parents=True, exist_ok=True)
    answers.parent.mkdir(parents=True, exist_ok=True)
    for old in (out / "documents").glob("*.md"):
        old.unlink()
    for name, text in docs.items():
        (out / "documents" / name).write_text(text, encoding="utf-8")
    _dump(out / "reference.json", world.ref | {"promotions": world.promotions})
    (out / "events.jsonl").write_text("".join(e.model_dump_json() + "\n" for e in events), encoding="utf-8")
    _dump(answers, {"seed": seed, "cases": golden})
    return {"events": len(events), "documents": len(docs), "cases": len(golden)}


def _dump(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--answers", type=Path, default=None)
    args = ap.parse_args()
    print(json.dumps(write(args.seed, args.out or desk_dir(), args.answers or answers_path())))


if __name__ == "__main__":
    main()
