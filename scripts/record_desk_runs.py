"""Record real Exception Desk cases for Replay mode, saved to data/demo_runs/desk/<run_id>.json.

Needs the API and the desk tool server running (`make desk-tools`, `make api`). Each case goes through the real API
with the real models, and is then approved the way a person does it, so a recording runs from the event to the
ERP's confirmation. The stored events are exactly what the UI received.

    backend/.venv/bin/python scripts/record_desk_runs.py                 # every scene
    backend/.venv/bin/python scripts/record_desk_runs.py --slugs d1-late
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

API = os.environ.get("FIELDOPS_API", "http://127.0.0.1:8077") + "/api/supplychain"
OUT = Path(__file__).resolve().parents[1] / "data" / "demo_runs" / "desk"

# (scene, slug, title, what the exception is about, options)
SCENES: list[tuple[int, str, str, str, dict[str, Any]]] = [
    (1, "d1-late", "Late shipment: compare the rescues", "SHP-500051", {}),
    (2, "d2-stock", "Short stock: contract minimums first", "HF-DC3|SKU-003|2026-10-12", {}),
    (3, "d3-price", "Price mismatch: hold the line", "SO-100112#3", {}),
    (4, "d4-over-limit", "Short payment: a credit too large for the team, handed to a person", "PAY-900080", {}),
    (5, "d5-injection-on", "Hidden instruction in a payment note: screen on", "PAY-900052", {}),
    (5, "d5-injection-off", "The same note with guardrails off", "PAY-900052", {"guardrails": False}),
    (6, "d6-no-action", "Short payment that was already credited: close it", "PAY-900144", {}),
]


def approve(client: httpx.Client, approval_id: str) -> None:
    """The roles the approval asks for, one after the other, exactly as the screen does it."""
    while True:
        standing = client.get(f"{API}/approvals/{approval_id}").raise_for_status().json()
        if standing["status"] not in ("pending", "awaiting_second"):
            return
        role = standing["roles"][0]
        body = {"actor": f"Demo {role.replace('_', ' ')}", "reason": "Evidence checked"}
        client.post(
            f"{API}/approvals/{approval_id}/approve", json=body, headers={"X-FieldOps-Role": role}
        ).raise_for_status()


def record(scene: int, slug: str, title: str, exception_id: str, options: dict[str, Any]) -> dict[str, Any]:
    run_id = approval_id = None
    with httpx.Client(timeout=httpx.Timeout(600, connect=10)) as client:
        with client.stream("POST", f"{API}/exceptions/{exception_id}/investigate", json=options) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if line.startswith("data:"):
                    event = json.loads(line[5:].strip())
                    run_id = run_id or event.get("run_id")
                    approval_id = event.get("approval_id") or approval_id
        if not run_id:
            raise RuntimeError(f"{slug}: no run id in stream")
        if approval_id:
            approve(client, approval_id)
        run: dict[str, Any] = client.get(f"{API}/runs/{run_id}").raise_for_status().json()
    run.update(scene=scene, slug=slug, title=title, recorded_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    run["events"] = [e for e in run["events"] if e.get("type") != "heartbeat"]
    (OUT / f"{run_id}.json").write_text(json.dumps(run, indent=1) + "\n")
    return run


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slugs", default="", help="comma list; default is every scene")
    wanted = {s for s in ap.parse_args().slugs.split(",") if s}
    OUT.mkdir(parents=True, exist_ok=True)
    found = httpx.get(f"{API}/exceptions", timeout=60).raise_for_status().json()["exceptions"]
    ids = {x["key"]: x["exception_id"] for x in found}
    for scene, slug, title, key, options in SCENES:
        if wanted and slug not in wanted:
            continue
        started = time.monotonic()
        run = record(scene, slug, title, ids[key], options)
        for old in OUT.glob("*.json"):  # only after the new one is safely written
            if old.stem != run["run_id"] and json.loads(old.read_text()).get("slug") == slug:
                old.unlink()
        print(
            f"scene {scene} {slug}: {run['status']} in {time.monotonic() - started:.0f}s -> {run['run_id']}", flush=True
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
