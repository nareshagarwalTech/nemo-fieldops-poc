"""The exceptions people see: the detector's rules run over the committed events, the same rules and events as a replay
through the event log, so the inbox also works with no event log running."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from packs.supplychain.detector import Detector
from packs.supplychain.paths import desk_dir
from packs.supplychain.replay import load_events


@lru_cache(maxsize=2)
def _detected(folder: Path) -> dict[str, dict[str, Any]]:
    detector = Detector(json.loads((folder / "reference.json").read_text(encoding="utf-8")))
    found = {}
    for event in load_events(folder / "events.jsonl"):
        for x in detector.handle(event):
            found[x.exception_id] = x.model_dump(mode="json")
    return found


def exceptions() -> list[dict[str, Any]]:
    """Newest first."""
    return sorted(_detected(desk_dir()).values(), key=lambda x: str(x["detected_at"]), reverse=True)


def exception(exception_id: str) -> dict[str, Any] | None:
    return _detected(desk_dir()).get(exception_id)
