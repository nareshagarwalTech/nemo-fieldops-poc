"""The FieldOps HTTP and event contract, saved before the code moved into core and packs (Stage 1).

The snapshot was written from the pre-move code. The move may add routes and event types; it may not change or
drop one. Rewrite it only for a deliberate API change: FIELDOPS_WRITE_SNAPSHOT=1 pytest tests/test_contract.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

SNAPSHOT = Path(__file__).parent / "snapshots" / "fieldops_contract.json"
REPO = Path(__file__).resolve().parents[2]


def _contract() -> dict[str, Any]:
    from app.main import app
    from core.events import EVENT_MODELS

    spec = app.openapi()
    return {
        "paths": spec["paths"],
        "schemas": spec.get("components", {}).get("schemas", {}),
        "events": {m.__name__: m.model_json_schema() for m in EVENT_MODELS},
    }


def _strip(node: Any) -> Any:
    """Drop prose (descriptions, summaries): wording may change, shapes may not."""
    if isinstance(node, dict):
        return {k: _strip(v) for k, v in node.items() if not (k in ("description", "summary") and isinstance(v, str))}
    return [_strip(v) for v in node] if isinstance(node, list) else node


def test_fieldops_contract_is_unchanged() -> None:
    now = json.loads(json.dumps(_strip(_contract())))
    if os.environ.get("FIELDOPS_WRITE_SNAPSHOT") == "1":
        SNAPSHOT.parent.mkdir(exist_ok=True)
        SNAPSHOT.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n")
    saved = json.loads(SNAPSHOT.read_text())
    for section, items in saved.items():
        for name, value in items.items():
            assert now[section].get(name) == value, f"{section}: {name} changed"


def test_recorded_runs_still_parse() -> None:
    from core.events import BY_TYPE

    checked = 0
    for path in sorted((REPO / "data" / "demo_runs").glob("*.json")):
        data = json.loads(path.read_text())
        runs = data if isinstance(data, list) else [data]
        for run in runs:
            for event in run.get("events", []) if isinstance(run, dict) else []:
                BY_TYPE[event["type"]].model_validate(event)
                checked += 1
    assert checked > 0
