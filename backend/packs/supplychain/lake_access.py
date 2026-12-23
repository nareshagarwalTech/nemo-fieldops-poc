"""Which data plane a run reads: "local" or "databricks". DESK_DATA_PLANE sets the default, "local" if it is unset."""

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

PLANES = ("local", "databricks")
_planes: dict[str, DataPlane] = {}
_lock = threading.Lock()


def mirror_path() -> Path:
    return Path(os.environ.get("DESK_MIRROR", ARTIFACTS / "desk" / "mirror.duckdb"))


def default_plane() -> str:
    return os.environ.get("DESK_DATA_PLANE", "local")


def offered() -> list[str]:
    """Planes this deployment can read. Databricks needs a sign-in, so it is offered only when one is set up."""
    signed_in = default_plane() == "databricks" or os.environ.get("DESK_DATABRICKS") == "on"
    return ["local", "databricks"] if signed_in else ["local"]


def plane(name: str = "") -> DataPlane:
    name = name or default_plane()
    if name not in PLANES:
        raise ValueError(f"the data plane must be one of {', '.join(PLANES)}")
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
