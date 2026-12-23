"""Find the cases whose model traffic was recorded in full, for each version of the team.

    cd backend && DESK_EVAL_TOOL_PORT=8778 .venv/bin/python ../eval/scale/recorded_cases.py

Runs every seeded case against the replay model, which refuses a request it has not seen, and keeps the cases that
reach the same end without one refusal. Writes data/recordings/desk_cases.json, which the load generator reads.
"""

# ruff: noqa: S603, S608, E501 - fixed commands and our own batch names; long sentences

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PORT = 8792
os.environ["CORE_ENDPOINTS"] = f"replay=http://127.0.0.1:{PORT}/v1"
os.environ["CORE_ENDPOINT_KEY_REPLAY"] = "unused"
os.environ["NIM_REQUESTS_PER_MINUTE"] = "100000"  # nothing leaves this computer
os.environ["METRICS"] = "off"

import desk_common as dc  # noqa: E402

from packs.supplychain import team  # noqa: E402
from packs.supplychain.loadgen import RECORDED  # noqa: E402


async def replays(case: dict[str, object], orchestration: str) -> tuple[bool, str]:
    row, _ = await dc.work(case, team.DeskOptions(memory=False, endpoint="replay", orchestration=orchestration))
    return row["ended"] != "error", str(row["error"] or row["action"])[:140]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--orchestrations", default="langgraph,loop,fabric")
    ap.add_argument("--ids", default="")
    args = ap.parse_args()
    env = os.environ | {"REPLAY_SPEED": "50"}
    server = subprocess.Popen([sys.executable, "-m", "core.replay_model", "replay", "--port", str(PORT)], env=env)
    try:
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{PORT}/health")
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        dc.start_tool_server()
        found: dict[str, list[dict[str, object]]] = {}
        for name in args.orchestrations.split(","):
            found[name] = []
            for case in dc.pick(args.ids):
                ok, note = await replays(case, name)
                print(name, case["case_id"], "ok" if ok else "left out", note, flush=True)
                if ok:
                    found[name].append({k: case[k] for k in ("case_id", "exception_id", "as_of")})
        RECORDED.write_text(json.dumps({"cases": found}, indent=1) + "\n")
        print({k: len(v) for k, v in found.items()})
    finally:
        server.terminate()
        server.wait()


if __name__ == "__main__":
    asyncio.run(main())
