"""Where Exception Desk keeps its generated data. Set EXCEPTIONDESK_DATA_DIR to use another folder."""

from __future__ import annotations

import os
from pathlib import Path

from core.paths import REPO

GOLDEN_NAME = "desk_answers.json"


def desk_dir() -> Path:
    return Path(os.environ.get("EXCEPTIONDESK_DATA_DIR", REPO / "data" / "generated" / "desk"))


def answers_path() -> Path:
    """The hidden answers sit outside the data folder, so nothing that serves the data can serve them."""
    return Path(os.environ.get("EXCEPTIONDESK_ANSWERS", REPO / "eval" / "golden" / GOLDEN_NAME))
