"""Filesystem locations. FIELDOPS_DATA_DIR overrides the generated-data folder (used in tests and the image)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    return Path(os.environ.get("FIELDOPS_DATA_DIR", REPO / "data" / "generated"))


def cache_dir() -> Path:
    return Path(os.environ.get("FIELDOPS_CACHE_DIR", REPO / "data" / "cache"))


def index_dir() -> Path:
    return Path(os.environ.get("FIELDOPS_INDEX_DIR", REPO / "data" / "index"))


def cmms_path() -> Path:
    """The working CMMS. Defaults to a copy of the seeded database under artifacts/, so drafts and approvals
    never modify the committed seed in data/generated/. Delete the copy (make reset-cmms) to start fresh."""
    if "FIELDOPS_CMMS_PATH" in os.environ:
        return Path(os.environ["FIELDOPS_CMMS_PATH"])
    working = REPO / "artifacts" / "cmms.sqlite"
    if not working.exists():
        working.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(data_dir() / "cmms.sqlite", working)
    return working
