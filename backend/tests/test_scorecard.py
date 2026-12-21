"""README numbers must come from committed eval output: the scorecard block must match the files."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_readme_scorecard_matches_committed_results() -> None:
    r = subprocess.run(  # noqa: S603 - fixed local script
        [sys.executable, str(ROOT / "scripts" / "fill_scorecard.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, r.stdout + r.stderr
