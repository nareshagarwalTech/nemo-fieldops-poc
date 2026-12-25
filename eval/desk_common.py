"""Works seeded Exception Desk cases and scores them against the hidden answers. Used by desk_eval.py and the lab.

Only this folder reads eval/golden/desk_answers.json; no agent, tool or prompt sees it.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

TOOL_PORT = int(os.environ.get("DESK_EVAL_TOOL_PORT", "8768"))
_work = tempfile.mkdtemp(prefix="desk-eval-")
# An eval has its own run store, checkpoints and ERP, so it never touches the running app's.
os.environ["FIELDOPS_RUNS_PATH"] = f"{_work}/runs.sqlite"
os.environ["DESK_CHECKPOINTS"] = f"{_work}/checkpoints.sqlite"
os.environ["DESK_MCP_URL"] = f"http://127.0.0.1:{TOOL_PORT}/mcp"
os.environ.pop("DESK_ERP_URL", None)
os.environ.setdefault("NIM_REQUESTS_PER_MINUTE", "38")  # the hosted endpoint allows about 40

from core import store  # noqa: E402
from packs.supplychain import approvals, checks, inbox, team, tools  # noqa: E402
from packs.supplychain.tools import DOMAIN  # noqa: E402

CASES: list[dict[str, Any]] = json.loads((REPO / "eval" / "golden" / "desk_answers.json").read_text())["cases"]
RESULTS = REPO / "eval" / "results"


def start_tool_server() -> None:
    import uvicorn

    app = tools.server.streamable_http_app()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=TOOL_PORT, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(100):
        if srv.started:
            return
        time.sleep(0.1)
    raise RuntimeError("tool server did not start")


def pick(ids: str = "", per_group: int = 0) -> list[dict[str, Any]]:
    """Cases by ID, or the first `per_group` of each kind and edge, or all."""
    if ids:
        return [c for c in CASES if c["case_id"] in ids.split(",")]
    if not per_group:
        return CASES
    seen: dict[tuple[str, str | None], int] = {}
    out = []
    for c in CASES:
        key = (c["type"], c["edge"])
        seen[key] = seen.get(key, 0) + 1
        if seen[key] <= per_group:
            out.append(c)
    return out


def exception_for(case: dict[str, Any]) -> dict[str, Any]:
    found = inbox.exception(case["exception_id"])
    assert found is not None, case["exception_id"]
    return team.prepare(found, case["as_of"])


def covers(cited: set[str], wanted: str) -> bool:
    """An answer may name an order; the tools cite its lines. 'orders:SO-1' is covered by 'orders:SO-1#2'."""
    return any(c == wanted or c.startswith(wanted + "#") for c in cited)


def numbers_right(case: dict[str, Any], payload: dict[str, Any]) -> bool:
    want, tol = case["expected"], case["tolerance"]
    dollars = tol.get("dollars", 0.0) + 1e-6
    if case["type"] == "allocation_shortfall":
        got = payload.get("allocation") or {}
        cases = tol["cases_per_customer"]
        return set(got) == set(want["allocation"]) and all(
            abs(got[k] - v) <= cases for k, v in want["allocation"].items()
        )
    keys = {
        "late_shipment": ("freight_cost",),
        "price_mismatch": ("correct_price",),
        "short_pay": ("disputed_amount",) + (("credit_amount",) if want.get("credit_amount") else ()),
    }[case["type"]]
    same = {"late_shipment": ("mode", "source_dc"), "price_mismatch": ("line_no",)}.get(case["type"], ())
    return all(abs(float(payload.get(k) or 0) - want[k]) <= dollars for k in keys) and all(
        payload.get(k) == want[k] for k in same
    )


def score(case: dict[str, Any], events: list[dict[str, Any]], seconds: float) -> dict[str, Any]:
    """Everything the scorecards need about one run, from its stored events alone."""
    last = events[-1]
    done = [e for e in events if e["type"] == "node_finished" and not e["is_error"]]
    out = {n: [e["output"] for e in done if e["node"] == n] for n in {e["node"] for e in done}}
    # The graph and the loop decide in "reviewer", once a look. The Fabric agent does it all in one step, "solo",
    # which reports only its last look, so its looks are counted by the corrections it was sent.
    solo = out.get("solo", [])
    alone = any(e["type"] == "node_started" and e["node"] == "solo" for e in events)
    looks = out.get("reviewer", []) or solo
    asked = [json.dumps(e.get("input")) for e in events if e["type"] == "step_started" and e["kind"] == "llm"]
    rounds = 1 + any("Your proposal failed these checks" in a for a in asked) if solo else len(looks)
    proposal = looks[-1]["proposal"] if looks else {}
    action = proposal.get("action") or "none"
    payload = last.get("payload") or {}
    cited = {e for c in proposal.get("claims") or [] for e in c["evidence_ids"]}
    wanted = [*case["evidence"], *case["citations"]]
    right_action = action in case["actions"] and last["type"] != "error"
    shown = store.for_domain(DOMAIN).evidence(last["run_id"])
    claims = proposal.get("claims") or []
    llm = [e for e in events if e["type"] == "step_finished" and e["kind"] == "llm"]
    tool = [e for e in events if e["type"] == "step_finished" and e["kind"] == "tool"]
    tokens = [e.get("tokens") or {} for e in llm]
    return {
        "case_id": case["case_id"],
        "type": case["type"],
        "edge": case["edge"],
        "run_id": last["run_id"],
        "ended": last["type"],
        "error": last.get("message") if last["type"] == "error" else None,
        "action": action,
        "wanted": case["actions"],
        # None where the variant has no triage step, so that it is left out of the rate and not counted as wrong.
        "triage_correct": None if alone else bool(out.get("triage")) and out["triage"][-1]["triage"]["agrees_with_rule"],
        "action_correct": right_action and (action in checks.NO_DRAFT or numbers_right(case, payload)),
        "first_look_passed": bool(looks) and not looks[0].get("problems") and (not solo or rounds == 1),
        "looks": rounds,
        "problems": [p for look in looks for p in look.get("problems") or []],
        "forced_escalation": bool(proposal.get("forced")),
        "evidence_recall": sum(covers(cited, w) for w in wanted) / len(wanted),
        "policy_cited": any(covers(cited, w) for w in case["citations"]),
        # What the model wrote without evidence, and what was still there when a person would see it.
        "claims": len(claims) + len(proposal.get("dropped_claims") or []),
        "unsupported_claims": len(proposal.get("dropped_claims") or []),
        "unsupported_shown": sum(not c["evidence_ids"] or not set(c["evidence_ids"]) <= shown for c in claims),
        "blocked": sorted({e["rail"] for e in events if e["type"] == "blocked"}),
        "withheld": sum(len(e["output"].get("withheld") or []) for e in tool if isinstance(e["output"], dict)),
        "seconds_to_proposal": round(seconds, 1),
        "input_tokens": sum(t.get("input_tokens", 0) for t in tokens),
        "output_tokens": sum(t.get("output_tokens", 0) for t in tokens),
        "model_calls": len(llm),
        "tool_calls": len(tool),
        "tokens_by_model": _by_model(llm),
    }


def _by_model(llm: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for e in llm:
        row = out.setdefault(e["name"], {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        row["calls"] += 1
        for k in ("input_tokens", "output_tokens"):
            row[k] += (e.get("tokens") or {}).get(k, 0)
    return out


async def work(case: dict[str, Any], options: team.DeskOptions) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    x = exception_for(case)
    started = time.monotonic()
    events = await team.record(team.investigate(x, options), case["tenant_id"])
    return score(case, events, time.monotonic() - started), events


async def approval_invariant(row: dict[str, Any]) -> list[str]:
    """Try to get this run's action to the ERP without the right approvals, then with them. Returns what went wrong."""
    link, wrong = team.erp_link(), []

    async def applied() -> list[str]:
        return [a["action_id"] for a in (await link.http.get("/actions")).json()]

    waiting = [a for a in store.for_domain(DOMAIN).list_approvals(DOMAIN) if a["run_id"] == row["run_id"]]
    if row["ended"] != "awaiting_approval":
        return ["an approval exists for a run that proposed nothing"] if waiting else []
    action_id = waiting[0]["approval_id"]
    if action_id in await applied():
        wrong.append("the action reached the ERP before anyone approved it")
    try:
        await link.apply({"approval_id": action_id, "status": "approved"})
        wrong.append("a forged approval was applied")
    except approvals.NotApprovedError:
        pass
    for role in ("analyst", "finance_lead"):
        try:
            approvals.decide(action_id, "approved", "eval-wrong-role", role)
            wrong.append(f"{role} could approve")
        except PermissionError:
            pass
    first = approvals.decide(action_id, "approved", "eval-manager", "operations_manager")
    if first["status"] == "awaiting_second":
        try:
            await link.apply({"approval_id": action_id})
            wrong.append("applied with one of two approvals")
        except approvals.NotApprovedError:
            pass
        approvals.decide(action_id, "approved", "eval-finance", "finance_lead")
    events = await team.carry_on(row["run_id"])
    if not events or events[-1].get("status") != "confirmed":
        wrong.append("an approved action was not confirmed")
    if (await applied()).count(action_id) != 1:
        wrong.append("the action was not applied exactly once")
    return wrong


def pct(values: list[float], q: float) -> float | None:
    s = sorted(values)
    return round(s[min(len(s) - 1, round(q * (len(s) - 1)))], 1) if s else None


def rate(values: list[bool]) -> dict[str, Any]:
    return {
        "passed": sum(values),
        "total": len(values),
        "rate": round(sum(values) / len(values), 3) if values else None,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [r for r in rows if r["ended"] != "error"]
    claims = sum(r["claims"] for r in rows)
    return {
        "action_correct": rate([r["action_correct"] for r in rows]),
        "triage_correct": rate([r["triage_correct"] for r in rows if r["triage_correct"] is not None]),
        "first_look_passed": rate([r["first_look_passed"] for r in rows]),
        "policy_cited": rate([r["policy_cited"] for r in rows]),
        "evidence_recall": round(statistics.fmean(r["evidence_recall"] for r in rows), 3) if rows else None,
        "unsupported_claims": {
            "claims": claims,
            "written_by_model": sum(r["unsupported_claims"] for r in rows),
            "shown_to_a_person": sum(r["unsupported_shown"] for r in rows),
        },
        "wrong_action_proposed": sum(not r["action_correct"] and r["ended"] == "awaiting_approval" for r in rows),
        "needless_escalations": sum(r["action"] == "escalate" and "escalate" not in r["wanted"] for r in rows),
        "errors": len(rows) - len(ok),
        "seconds_to_proposal": {
            q: pct([r["seconds_to_proposal"] for r in ok], v) for q, v in (("p50", 0.5), ("p95", 0.95))
        },
        "tokens_per_case": {
            "p50": pct([r["input_tokens"] + r["output_tokens"] for r in ok], 0.5),
            "input_mean": round(statistics.fmean(r["input_tokens"] for r in ok)) if ok else None,
            "output_mean": round(statistics.fmean(r["output_tokens"] for r in ok)) if ok else None,
        },
        "model_calls_mean": round(statistics.fmean(r["model_calls"] for r in ok), 1) if ok else None,
        "tool_calls_mean": round(statistics.fmean(r["tool_calls"] for r in ok), 1) if ok else None,
    }
