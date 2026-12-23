"""Bake-off A: which model for which step?

Three tests on the same cases. "whole" runs the full team with one model everywhere, and with the router (the small
model for triage, asked again of the large one when it is not sure). "triage" and "planner" run one step alone, to see
where a small model is enough. Cases run one at a time, so the request limit of the hosted endpoint does not add
waiting time.

    cd backend && .venv/bin/python ../eval/lab/models.py            # carries on where it stopped
    cd backend && .venv/bin/python ../eval/lab/models.py --report   # only rebuild summary.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import uuid
from typing import Any

import lab
from lab import dc

from core.models import CHAT_MODEL, CHAT_MODEL_FAST
from core.tracing import setup
from packs.supplychain import team
from packs.supplychain.graph import Desk

# Every hosted chat model that answered a tool-call probe in under 3 seconds on 2026-12-22 (docs/STACK_NOTES.md).
MODELS = [
    CHAT_MODEL,
    CHAT_MODEL_FAST,
    "nvidia/nemotron-3-ultra-550b-a55b",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
    "qwen/qwen4-35b-a3b",
    "poolside/laguna-xs-2.1",
]
WHOLE = {"router": (CHAT_MODEL_FAST, CHAT_MODEL)} | {m: (m, m) for m in MODELS}
NODE_CASES = 20
WORKER = {"late_shipment": "logistics"}  # the other three kinds need the data analyst


def bad_calls(events: list[dict[str, Any]]) -> int:
    """Tool calls the model got wrong: not JSON, an unknown name, or arguments that do not fit."""
    outs = [e["output"] for e in events if e["type"] == "step_finished" and e["kind"] == "tool"]
    return sum(isinstance(o, dict) and o.get("status") == "rejected" for o in outs)


async def whole(out: lab.Results) -> None:
    for name, (small, large) in WHOLE.items():
        options = team.DeskOptions(small=small, large=large, memory=False, endpoint=lab.ENDPOINT)
        for run in range(1, lab.RUNS + 1):
            for case in dc.pick(lab.CASES):
                if out.has(test="whole", variant=name, run=run, case_id=case["case_id"]):
                    continue
                row, events = await dc.work(case, options)
                llm = [e["duration_ms"] for e in events if e["type"] == "step_finished" and e["kind"] == "llm"]
                row |= {"invalid_tool_calls": bad_calls(events), "model_ms": llm}
                out.add({"test": "whole", "variant": name, "run": run} | row)
                print("whole", name, run, case["case_id"], row["action"], row["action_correct"], flush=True)


async def one_step(out: lab.Results) -> None:
    cases = dc.CASES[:: len(dc.CASES) // NODE_CASES][:NODE_CASES]
    for test in ("triage", "planner"):
        for model in MODELS:
            for run in range(1, lab.RUNS + 1):
                for case in cases if test == "triage" else cases[::2]:
                    if out.has(test=test, variant=model, run=run, case_id=case["case_id"]):
                        continue
                    out.add({"test": test, "variant": model, "run": run} | await _step(test, model, case))
                print(test, model, run, flush=True)


async def _step(test: str, model: str, case: dict[str, Any]) -> dict[str, Any]:
    options = team.DeskOptions(small=model, large=model, memory=False, endpoint=lab.ENDPOINT)
    chat, events = options.client(), []
    desk = Desk(team.services(options, chat), events.append)
    x = dc.exception_for(case)
    started, error = time.monotonic(), None
    try:
        work = getattr(desk, test)
        out = await desk.node(test, work)({"run_id": f"lab-{uuid.uuid4().hex[:8]}", "exception": x})
    except Exception as exc:
        out, error = {}, f"{type(exc).__name__}: {exc}"[:200]
    finally:
        await chat.aclose()
    if test == "triage":
        right = bool(out) and out["triage"]["agrees_with_rule"]
        said: Any = out.get("triage")
    else:
        # A usable plan is valid, asks for the policy, and sends the specialist who can work out the numbers.
        said = out.get("plan")
        who = {t["specialist"] for t in said["tasks"]} if said else set()
        right = {"policy_researcher", WORKER.get(case["type"], "data_analyst")} <= who
        right = right and not said["goal"].startswith("Fixed plan")
    calls = [e for e in events if e["type"] == "step_finished" and e["kind"] == "llm"]
    return {
        "case_id": case["case_id"],
        "type": case["type"],
        "correct": right,
        "confidence": said.get("confidence") if test == "triage" and said else None,
        "seconds": round(time.monotonic() - started, 2),
        "tokens": out.get("tokens", 0),
        "calls": len(calls),
        "error": error,
    }


def report(out: lab.Results) -> None:
    whole_rows = [r for r in out.rows if r["test"] == "whole"]
    body: dict[str, Any] = {
        "question": "Which model for which step?",
        "runs_per_variant": lab.RUNS,
        "cases": lab.CASES.split(","),
        "whole": {},
        "triage": {},
        "planner": {},
    }
    for name in WHOLE:
        rows = [r for r in whole_rows if r["variant"] == name]
        if rows:
            calls = [ms / 1000 for r in rows for ms in r["model_ms"] if ms is not None]
            body["whole"][name] = dc.summarize(rows) | {
                "right_each_run": lab.spread(rows, lambda rs: sum(r["action_correct"] for r in rs)),
                "invalid_tool_calls": sum(r["invalid_tool_calls"] for r in rows),
                "seconds_per_model_call": {"p50": dc.pct(calls, 0.5), "p95": dc.pct(calls, 0.95)},
                "approx_requests_per_case": round(sum(len(r["model_ms"]) for r in rows) / len(rows), 1),
            }
    for test in ("triage", "planner"):
        for model in MODELS:
            rows = [r for r in out.rows if r["test"] == test and r["variant"] == model]
            if rows:
                body[test][model] = {
                    "correct": dc.rate([r["correct"] for r in rows]),
                    "right_each_run": lab.spread(rows, lambda rs: sum(r["correct"] for r in rs)),
                    "errors": sum(bool(r["error"]) for r in rows),
                    "seconds": {q: dc.pct([r["seconds"] for r in rows], v) for q, v in (("p50", 0.5), ("p95", 0.95))},
                    "tokens_p50": lab.median([r["tokens"] for r in rows]),
                }
    out.summary(body)
    print(json.dumps({t: {k: v.get("action_correct") or v.get("correct") for k, v in body[t].items()}
                      for t in ("whole", "triage", "planner")}, indent=1))  # fmt: skip


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    out = lab.Results("models")
    if not args.report:
        setup("exceptiondesk-lab")
        dc.start_tool_server()
        await one_step(out)
        await whole(out)
    report(out)


if __name__ == "__main__":
    asyncio.run(main())
