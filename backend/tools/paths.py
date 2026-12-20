"""Filesystem locations. FIELDOPS_DATA_DIR overrides the generated-data folder (used in tests and the image)."""

from __future__ import annotations

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    return Path(os.environ.get("FIELDOPS_DATA_DIR", REPO / "data" / "generated"))


def cache_dir() -> Path:
    return Path(os.environ.get("FIELDOPS_CACHE_DIR", REPO / "data" / "cache"))


def index_dir() -> Path:
    return Path(os.environ.get("FIELDOPS_INDEX_DIR", REPO / "data" / "index"))


def cmms_path() -> Path:
    return Path(os.environ.get("FIELDOPS_CMMS_PATH", data_dir() / "cmms.sqlite"))
