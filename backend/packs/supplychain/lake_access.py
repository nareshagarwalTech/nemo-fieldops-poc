"""Which data plane the tools read: DESK_DATA_PLANE is "local" (default) or "databricks"."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from core.paths import ARTIFACTS
from packs.supplychain.lake.planes import Databricks, DataPlane, LocalMirror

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
            _planes[key] = LocalMirror(mirror_path()) if name == "local" else Databricks.from_env()
        return _planes[key]
