"""Filesystem locations every domain shares."""

from __future__ import annotations

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ARTIFACTS = REPO / "artifacts"


def cache_dir() -> Path:
    return Path(os.environ.get("FIELDOPS_CACHE_DIR", REPO / "data" / "cache"))
