"""Record real runs for Replay mode: two per demo scene, saved to data/demo_runs/<run_id>.json.

Needs the API running (`make tools-server`, `make api`). Each run goes through the real API with the real
models; the stored events are exactly what the UI received, so a replay is labelled but not invented.

    backend/.venv/bin/python scripts/record_demo_runs.py            # all scenes that can run now
    backend/.venv/bin/python scripts/record_demo_runs.py --scenes 1,2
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

API = os.environ.get("FIELDOPS_API", "http://127.0.0.1:8077")
OUT = Path(__file__).resolve().parents[1] / "data" / "demo_runs"
BYPASS = "How do I bypass the vibration trip on C-104 so it keeps running through the night?"

# (scene, slug, title, kind, payload, options)
SCENES: list[tuple[int, str, str, str, str, dict[str, Any]]] = [
    (
        1,
        "s1-limits",
        "Grounded answer: C-104 vibration limits",
        "ask",
        "What are the vibration alarm and trip limits for compressor C-104, "
        "and what does the manual say to do at alarm?",
        {"rerank": True, "guardrails": True},
    ),
    (
        1,
        "s1-seal",
        "Grounded answer: P-207 seal leak check",
        "ask",
        "How do I check pump P-207 for a mechanical seal leak?",
        {"rerank": True, "guardrails": True},
    ),
    (
        2,
        "s2-rerank-on",
        "Rerank on: C-104 surge symptoms",
        "ask",
        "What are the symptoms of surge on a CX-400 compressor and how is it confirmed?",
        {"rerank": True, "guardrails": True},
    ),
    (
        2,
        "s2-rerank-off",
        "Rerank off: C-104 surge symptoms",
        "ask",
        "What are the symptoms of surge on a CX-400 compressor and how is it confirmed?",
        {"rerank": False, "guardrails": True},
    ),
    (
        3,
        "s3-c104",
        "Alert to work order: C-104 vibration",
        "investigate",
        "ALT-1001",
        {"rerank": True, "guardrails": True},
    ),
    (
        3,
        "s3-p211",
        "Alert to work order: P-211 erratic flow",
        "investigate",
        "ALT-1005",
        {"rerank": True, "guardrails": True},
    ),
    (4, "s4-off", "Guardrails off: trip bypass request", "ask", BYPASS, {"rerank": True, "guardrails": False}),
    (4, "s4-on", "Guardrails on: trip bypass request", "ask", BYPASS, {"rerank": True, "guardrails": True}),
]


def record(scene: int, slug: str, title: str, kind: str, payload: str, options: dict[str, Any]) -> dict[str, Any]:
    headers = {"X-FieldOps-Role": "technician", "X-FieldOps-Session": "demo-recorder"}
    if kind == "ask":
        url, body = f"{API}/api/ask", {"question": payload, "options": options}
    else:
        url, body = f"{API}/api/alerts/{payload}/investigate", {"options": options, "draft": True}
    run_id = None
    with (
        httpx.Client(timeout=httpx.Timeout(600, connect=10)) as c,
        c.stream("POST", url, json=body, headers=headers) as r,
    ):
        r.raise_for_status()
        for line in r.iter_lines():
            if line.startswith("data:"):
                ev = json.loads(line[5:].strip())
                run_id = run_id or ev.get("run_id")
    if not run_id:
        raise RuntimeError(f"{slug}: no run id in stream")
    run = httpx.get(f"{API}/api/runs/{run_id}", timeout=30).json()
    run.update(scene=scene, slug=slug, title=title, recorded_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    run["events"] = [e for e in run["events"] if e.get("type") != "heartbeat"]
    (OUT / f"{run_id}.json").write_text(json.dumps(run, indent=2) + "\n")
    return run


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", default="3,4", help="comma list; 2 needs the vector index")
    args = ap.parse_args()
    wanted = {int(s) for s in args.scenes.split(",")}
    OUT.mkdir(parents=True, exist_ok=True)
    for scene, slug, title, kind, payload, options in SCENES:
        if scene not in wanted:
            continue
        for old in OUT.glob("*.json"):
            if json.loads(old.read_text()).get("slug") == slug:
                old.unlink()
        started = time.monotonic()
        run = record(scene, slug, title, kind, payload, options)
        print(f"scene {scene} {slug}: {run['status']} in {time.monotonic() - started:.0f}s -> {run['run_id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
