"""Which data plane the tools read: DESK_DATA_PLANE is "local" (default) or "databricks"."""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path

from core.bus import MemoryBus
from core.paths import ARTIFACTS
from packs.supplychain import events as ev
from packs.supplychain.lake.planes import Databricks, DataPlane, LocalMirror, build_mirror
from packs.supplychain.lake.writer import write_batch
from packs.supplychain.paths import desk_dir
from packs.supplychain.replay import load_events

_planes: dict[str, DataPlane] = {}
_lock = threading.Lock()


def mirror_path() -> Path:
    return Path(os.environ.get("DESK_MIRROR", ARTIFACTS / "desk" / "mirror.duckdb"))


def plane() -> DataPlane:
    name = os.environ.get("DESK_DATA_PLANE", "local")
    if name not in ("local", "databricks"):
        raise ValueError("DESK_DATA_PLANE must be local or databricks")
    key = f"local:{mirror_path()}" if name == "local" else name
    with _lock:
        if key not in _planes:
            if name == "local" and not mirror_path().exists():
                _build(mirror_path())
            _planes[key] = LocalMirror(mirror_path()) if name == "local" else Databricks.from_env()
        return _planes[key]


def _build(target: Path) -> None:
    """Make the mirror from the committed events when no replay has made one: same writer, same SQL, no event log."""
    target.parent.mkdir(parents=True, exist_ok=True)
    bus = MemoryBus()
    for e in load_events(desk_dir() / "events.jsonl"):
        bus.publish(e.topic, e.tenant_id, e.model_dump_json().encode())
    consumer = bus.consumer("lake", ev.SOURCE_TOPICS)
    with tempfile.TemporaryDirectory() as lake:
        while write_batch(consumer, Path(lake)):
            pass
        build_mirror(Path(lake), desk_dir() / "reference.json", target)
