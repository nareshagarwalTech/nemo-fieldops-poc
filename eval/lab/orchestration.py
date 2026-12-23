"""Bake-off B: a plain Python loop, an explicit LangGraph graph, or one agent on Fabric's Deep Agents harness?

All three sit behind the same interface (packs/supplychain/team.py) with the same tools, models, limits, code checks
and approval step. The loop has the graph's steps and prompts. The Fabric agent has one prompt built from the same
parts, because "one agent decides its own steps" is what that pattern means.

    cd backend && .venv/bin/python ../eval/lab/orchestration.py            # quality, then the kill, then the pause
    cd backend && .venv/bin/python ../eval/lab/orchestration.py --report
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from typing import Any

import lab
from lab import dc

from core import runner, store
from core.tracing import setup
from packs.supplychain import approvals, team
from packs.supplychain.tools import DOMAIN

VARIANTS = ("langgraph", "loop", "fabric")
KILL_CASE = "DESK-05"
PAUSE_SECONDS = int(os.environ.get("LAB_PAUSE_SECONDS", "600"))
BACKEND = dc.REPO / "backend"

# The code each variant needs on top of the steps, prompts, checks and approval that all three share. None means the
# whole file.
OWN_CODE: dict[str, dict[str, list[str] | None]] = {
    "langgraph": {
        "packs/supplychain/graph.py": ["State", "Desk.approval", "Desk.build", "send_out", "after_review",
                                       "_after_decision"],
        "packs/supplychain/team.py": ["checkpointer", "GraphSession"],
    },
    "loop": {
        "packs/supplychain/loop.py": None,
        "packs/supplychain/graph.py": ["send_out", "after_review"],
        "packs/supplychain/team.py": ["LoopSession"],
    },
    "fabric": {
        "packs/supplychain/harness.py": None,
        "core/fabric_events.py": None,
        "packs/supplychain/team.py": ["LoopSession", "FabricSession"],
    },
}  # fmt: skip


def lines_of_code(variant: str) -> int:
    """Lines that are not blank, not a comment and not a docstring."""
    total = 0
    for file, names in OWN_CODE[variant].items():
        source = (BACKEND / file).read_text()
        tree, lines = ast.parse(source), source.splitlines()
        nodes: dict[str, ast.AST] = {}
        docs: set[int] = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                first = n.body[0] if n.body else None
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                    docs |= set(range(first.lineno, (first.end_lineno or first.lineno) + 1))
        for top in tree.body:
            if isinstance(top, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                nodes[top.name] = top
                for sub in top.body if isinstance(top, ast.ClassDef) else []:
                    if isinstance(sub, ast.FunctionDef | ast.AsyncFunctionDef):
                        nodes[f"{top.name}.{sub.name}"] = sub
        spans = [(1, len(lines))] if names is None else [(nodes[n].lineno, nodes[n].end_lineno) for n in names]
        for a, b in spans:
            total += sum(
                bool(lines[i - 1].strip()) and not lines[i - 1].strip().startswith("#") and i not in docs
                for i in range(a, b + 1)
            )
    return total


def trace_quality(events: list[dict[str, Any]]) -> dict[str, Any]:
    llm = [e for e in events if e["type"] == "step_finished" and e["kind"] == "llm"]
    asked = [e for e in events if e["type"] == "step_started" and e["kind"] == "llm"]
    return {
        "named_stages": len({e["node"] for e in events if e["type"] == "node_started"}),
        "model_calls_with_tokens": sum(bool((e.get("tokens") or {}).get("total_tokens")) for e in llm),
        "model_calls_with_prompt": sum(bool((e.get("input") or {}).get("new_messages")) for e in asked),
        "model_calls": len(llm),
        "one_trace": len({e["trace_id"] for e in events}) == 1,
    }


async def quality(out: lab.Results) -> None:
    for variant in VARIANTS:
        options = team.DeskOptions(memory=False, endpoint=lab.ENDPOINT, orchestration=variant)
        for run in range(1, lab.RUNS + 1):
            for case in dc.pick(lab.CASES):
                if out.has(test="quality", variant=variant, run=run, case_id=case["case_id"]):
                    continue
                row, events = await dc.work(case, options)
                out.add({"test": "quality", "variant": variant, "run": run} | row | {"trace": trace_quality(events)})
                print("quality", variant, run, case["case_id"], row["action"], row["action_correct"], flush=True)


# ---- kill and pause: the work runs in a second process, which shares this one's stores and tool server ----


async def child(variant: str, case_id: str, run_id: str) -> None:
    case = dc.pick(case_id)[0]
    options = team.DeskOptions(memory=False, endpoint=lab.ENDPOINT, orchestration=variant)
    await team.record(team.investigate(dc.exception_for(case), options, run_id), case["tenant_id"])


def spawn(variant: str, case_id: str, run_id: str) -> subprocess.Popen[bytes]:
    env = os.environ | {"LAB_SHARED": json.dumps({k: os.environ[k] for k in SHARED})}
    command = [sys.executable, __file__, "--child", variant, case_id, run_id]
    return subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # noqa: S603


SHARED = ("FIELDOPS_RUNS_PATH", "DESK_CHECKPOINTS", "DESK_MCP_URL")


def used(events: list[dict[str, Any]]) -> int:
    return sum((e.get("tokens") or {}).get("total_tokens", 0) for e in events if e["type"] == "step_finished")


def finished(events: list[dict[str, Any]]) -> list[str]:
    return [e["node"] for e in events if e["type"] == "node_finished" and not e.get("is_error")]


async def kill(out: lab.Results) -> None:
    """Kill the process with SIGKILL when the case is half way: 20 seconds in, or at the first finished specialist."""
    db = store.for_domain(DOMAIN)
    case = dc.pick(KILL_CASE)[0]
    for variant in VARIANTS:
        for run in range(1, lab.RUNS + 1):
            if out.has(test="kill", variant=variant, run=run):
                continue
            run_id, started = runner.new_run_id(), time.monotonic()
            process = spawn(variant, KILL_CASE, run_id)
            while process.poll() is None:
                await asyncio.sleep(0.3)
                events = (db.get_run(run_id) or {"events": []})["events"]
                specialists = {"data_analyst", "policy_researcher", "logistics"} & set(finished(events))
                if specialists or (variant == "fabric" and events and time.time() - events[0]["ts"] > 20):
                    break
            os.kill(process.pid, signal.SIGKILL)
            process.wait()
            before = db.get_run(run_id) or {"events": []}
            killed_at = time.monotonic()
            try:
                after, resumed = await team.carry_on(run_id), True
            except KeyError:  # nothing was saved, so the case starts again
                options = team.DeskOptions(memory=False, endpoint=lab.ENDPOINT, orchestration=variant)
                after = await team.record(team.investigate(dc.exception_for(case), options), case["tenant_id"])
                resumed = False
            ended = after[-1]
            waiting = [a for a in db.list_approvals(DOMAIN) if a["run_id"] in (run_id, ended["run_id"])]
            row = {
                "resumed": resumed,
                "ended": ended["type"],
                "steps_done_before": finished(before["events"]),
                "steps_done_again": sorted(set(finished(before["events"])) & set(finished(after))),
                "tokens_before": used(before["events"]),
                "tokens_after": used(after),
                "tokens_lost": 0 if resumed else used(before["events"]),
                "seconds_before": round(killed_at - started, 1),
                "seconds_to_proposal_after": round(time.monotonic() - killed_at, 1),
                "drafts": len(waiting),
            }
            out.add({"test": "kill", "variant": variant, "run": run, "case_id": KILL_CASE} | row)
            print("kill", variant, run, row["resumed"], row["ended"], flush=True)


async def pause(out: lab.Results) -> None:
    """Each run waits ten minutes for a person with no process alive for it, then another process finishes it."""
    todo = [(v, r) for v in VARIANTS for r in range(1, lab.RUNS + 1) if not out.has(test="pause", variant=v, run=r)]
    if not todo:
        return
    waiting = []
    for variant, run in todo:  # one after another: starting them together would trip the request limit
        run_id = runner.new_run_id()
        await asyncio.to_thread(spawn(variant, KILL_CASE, run_id).wait)
        waiting.append((variant, run, run_id, time.monotonic()))
        print("pause", variant, run, "waits", flush=True)
    db = store.for_domain(DOMAIN)
    for variant, run, run_id, since in waiting:
        await asyncio.sleep(max(0.0, PAUSE_SECONDS - (time.monotonic() - since)))
        action = next((a["approval_id"] for a in db.list_approvals(DOMAIN) if a["run_id"] == run_id), None)
        row: dict[str, Any] = {"waited_seconds": round(time.monotonic() - since), "proposed": action is not None}
        if action:
            approvals.decide(action, "approved", "lab-manager", "operations_manager")
            started = time.monotonic()
            events = await team.carry_on(run_id)
            row |= {
                "finished": bool(events) and events[-1].get("status") == "confirmed",
                "resume_seconds": round(time.monotonic() - started, 2),
                "tokens_after": used(events),
            }
        out.add({"test": "pause", "variant": variant, "run": run, "case_id": KILL_CASE} | row)
        print("pause", variant, run, row, flush=True)


def report(out: lab.Results) -> None:
    body: dict[str, Any] = {
        "question": "Which orchestration approach?",
        "runs_per_variant": lab.RUNS,
        "cases": lab.CASES.split(","),
        "pause_seconds": PAUSE_SECONDS,
        "variants": {},
    }
    for v in VARIANTS:
        rows = {t: [r for r in out.rows if r["test"] == t and r["variant"] == v] for t in ("quality", "kill", "pause")}
        q = rows["quality"]
        if not q:
            continue
        calls = sum(r["trace"]["model_calls"] for r in q)
        with_tokens = sum(r["trace"]["model_calls_with_tokens"] for r in q)
        body["variants"][v] = dc.summarize(q) | {
            "right_each_run": lab.spread(q, lambda rs: sum(r["action_correct"] for r in rs)),
            "lines_of_own_code": lines_of_code(v),
            "trace": {
                "named_stages": max(r["trace"]["named_stages"] for r in q),
                "calls_with_tokens": dc.rate([True] * with_tokens + [False] * (calls - with_tokens)),
                "one_trace_per_run": all(r["trace"]["one_trace"] for r in q),
            },
            "kill": {
                "resumed": dc.rate([r["resumed"] for r in rows["kill"]]),
                "ended_with_a_proposal": dc.rate([r["ended"] == "awaiting_approval" for r in rows["kill"]]),
                "tokens_lost_p50": lab.median([r["tokens_lost"] for r in rows["kill"]]),
                "seconds_to_proposal_after_p50": lab.median([r["seconds_to_proposal_after"] for r in rows["kill"]]),
                "finished_steps_done_again": sum(len(r["steps_done_again"]) for r in rows["kill"] if r["resumed"]),
                "most_drafts_for_one_case": max((r["drafts"] for r in rows["kill"]), default=None),
            },
            "pause": {
                "finished": dc.rate([bool(r.get("finished")) for r in rows["pause"]]),
                "resume_seconds_p50": lab.median([r["resume_seconds"] for r in rows["pause"] if "resume_seconds" in r]),
            },
        }  # fmt: skip
    out.summary(body)
    print(json.dumps({k: v["action_correct"] for k, v in body["variants"].items()}, indent=1))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--child", nargs=3)
    args = ap.parse_args()
    if args.child:
        os.environ.update(json.loads(os.environ["LAB_SHARED"]))
        setup("exceptiondesk-lab")
        await child(*args.child)
        return
    out = lab.Results("orchestration")
    if not args.report:
        setup("exceptiondesk-lab")
        dc.start_tool_server()
        await quality(out)
        await kill(out)
        await pause(out)
    report(out)


if __name__ == "__main__":
    asyncio.run(main())
