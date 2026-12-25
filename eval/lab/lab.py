"""What the bake-offs share: the case set, one results file per question that survives a restart, and versions."""

from __future__ import annotations

import json
import os
import platform
import statistics
import sys
import time
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import desk_common as dc  # noqa: E402

LAB = dc.RESULTS / "lab"
RUNS = 3
# Two of each kind, half of them unusual: back on time, price amended, over the credit limit, papers that disagree.
# None was looked at while the prompts were written. Hidden instructions are the guardrails question's subject.
CASES = "DESK-05,DESK-44,DESK-09,DESK-24,DESK-08,DESK-26,DESK-32,DESK-36"
# Set LAB_ENDPOINT=recorder to pass every model call through core.replay_model, which keeps it for load tests.
ENDPOINT = os.environ.get("LAB_ENDPOINT", "hosted")
PACKAGES = ("langgraph", "nemo-fabric", "nemo-relay", "nemoguardrails", "deepagents", "mcp")


class Results:
    """Rows in eval/results/lab/<name>/rows.json, written after every run, so a stopped lab carries on."""

    def __init__(self, name: str) -> None:
        self.path = LAB / name / "rows.json"
        self.rows: list[dict[str, Any]] = json.loads(self.path.read_text()) if self.path.exists() else []

    def has(self, **key: Any) -> bool:
        return any(all(r.get(k) == v for k, v in key.items()) for r in self.rows)

    def add(self, row: dict[str, Any]) -> None:
        self.rows.append(row | {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.rows, indent=1) + "\n")

    def summary(self, body: dict[str, Any]) -> None:
        card = {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "versions": {p: version(p) for p in PACKAGES} | {"python": platform.python_version()},
            "machine": f"{platform.system()} {platform.machine()}",
        }
        (self.path.parent / "summary.json").write_text(json.dumps(card | body, indent=1) + "\n")


def spread(rows: list[dict[str, Any]], value: Callable[[list[dict[str, Any]]], float | None]) -> list[float | None]:
    """The value for each repetition on its own: how much a result moves when nothing changed."""
    return [value([r for r in rows if r["run"] == n]) for n in sorted({r["run"] for r in rows})]


def median(values: list[float]) -> float | None:
    return round(statistics.median(values), 2) if values else None
