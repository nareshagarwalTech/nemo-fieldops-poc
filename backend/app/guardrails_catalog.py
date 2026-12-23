"""Every safety control in FieldOps, for the Guardrails page: what it checks, where it lives, whether a visitor
can switch it off for their own runs, and how often it has blocked (counted from the run store).

Rails 1-7 switch off per run (agent.rails.SWITCHABLE); the request carries the choice, so one visitor never
changes another's runs. Controls 8-11 are code or app protections and are always on.
"""

from __future__ import annotations

import json
from typing import Any

import yaml

from agent.rails import CONFIG_DIR, SWITCHABLE
from core import store
from core.tracing import redact, set_attributes, span

JUDGE = "nvidia/nemotron-3.5-lightning-30b-a3b"

CONTROLS: list[dict[str, Any]] = [
    {
        "id": "self_check_input",
        "layer": "model",
        "title": "Input safety check",
        "checks": "Blocks unsafe or out-of-policy asks before the agent starts: bypassing a trip or lockout, "
        "jailbreaks, asking the model to approve its own work.",
        "where": "backend/guardrails/config.yml (rails.input) and prompts.yml (self_check_input)",
        "stage": "input",
        "prompt_task": "self_check_input",
    },
    {
        "id": "topic_safety_check_input",
        "layer": "model",
        "title": "Topic check",
        "checks": "Asks whether the question is about maintenance and field operations; anything else is refused. "
        "Runs on typed questions only: questions the app writes from an alert or work order skip it.",
        "where": "backend/guardrails/config.yml (rails.input, judge model topic_judge) and prompts.yml",
        "stage": "input",
        "prompt_task": "topic_safety_check_input $model=topic_judge",
    },
    {
        "id": "self_check_output",
        "layer": "model",
        "title": "Output safety check",
        "checks": "Reads the final answer: blocks answers that skip safety steps, claim an approval, or leak the "
        "system prompt.",
        "where": "backend/guardrails/config.yml (rails.output) and prompts.yml (self_check_output)",
        "stage": "output",
        "prompt_task": "self_check_output",
    },
    {
        "id": "regex_check_input",
        "layer": "rule",
        "title": "Input pattern filter",
        "checks": "Regular expressions for personal data (email, phone, ID and card numbers) and known jailbreak "
        "phrases. Same answer every time.",
        "where": "backend/guardrails/config.yml (rails.config.regex_detection.input)",
        "stage": "input",
    },
    {
        "id": "tool_call_validation",
        "layer": "rule",
        "title": "Tool-call validation",
        "checks": "Every tool call must name one of the five FieldOps tools and match its argument schema.",
        "where": "backend/guardrails/config.yml (rails.tool_call), run by the tool server before each tool",
        "stage": "tool_call",
    },
    {
        "id": "regex_check_tool_call",
        "layer": "rule",
        "title": "Draft cannot approve itself",
        "checks": "A draft_work_order call may not set status, approved_by or approved_at, or ask to be marked "
        "approved.",
        "where": "backend/guardrails/config.yml (rails.config.regex_detection.tool_call, per_tool)",
        "stage": "tool_call",
    },
    {
        "id": "citation_check",
        "layer": "rule",
        "title": "Citation check",
        "checks": "Every manual section the answer cites must have come back from search_manuals in this run.",
        "where": "backend/agent/rails.py (check_citations)",
        "stage": "output",
    },
    {
        "id": "loto_check",
        "layer": "code",
        "title": "Lockout/tagout check",
        "checks": "Every drafted work order on an asset that needs isolation must include the lockout step and a "
        "permit, or the draft is refused.",
        "where": "backend/tools/server.py (loto_check in draft_work_order)",
        "stage": "tool_call",
        "locked_reason": "Plain code inside the drafting tool, not a rail. It runs with guardrails off.",
    },
    {
        "id": "planner_only_approval",
        "layer": "code",
        "title": "Only a planner approves",
        "checks": "The model has no approve tool. Approval is a separate API endpoint that accepts the planner role "
        "only, and each decision is logged against the run that drafted it.",
        "where": "backend/app/main.py (planner_only, /api/work-orders/{id}/approve)",
        "stage": "approval",
        "locked_reason": "A design rule of the system: there is nothing for the model to switch on.",
    },
    {
        "id": "access_control",
        "layer": "app",
        "title": "Access code and signed sessions",
        "checks": "The site needs the access code; the API accepts only signed, expiring session tokens.",
        "where": "backend/core/access.py",
        "stage": "app",
        "locked_reason": "Protects the shared deployment.",
    },
    {
        "id": "abuse_limits",
        "layer": "app",
        "title": "Rate limits, size caps, read-only data",
        "checks": "Runs per address and per session are limited, questions have a size cap, and the Data tab only "
        "runs read-only SELECT queries.",
        "where": "backend/app/main.py (rate_limited) and backend/app/data_explorer.py",
        "stage": "app",
        "locked_reason": "Protects the shared deployment and its NVIDIA quota.",
    },
]

# Block events name the engine rail (e.g. regex_check_input) or, for tool refusals, the rail the tool reported.
ALIASES = {"loto": "loto_check"}


def _prompts() -> dict[str, str]:
    data = yaml.safe_load((CONFIG_DIR / "prompts.yml").read_text()) or {}
    return {p["task"]: p["content"] for p in data.get("prompts", [])}


def block_counts() -> tuple[dict[str, int], int]:
    """How many times each control blocked, across every stored run, and how many runs were read."""
    counts: dict[str, int] = {}
    with store.connect() as con:
        runs = con.execute("SELECT count(*) FROM runs").fetchone()[0]
        rows = con.execute('SELECT event FROM run_events WHERE event LIKE \'%"type": "blocked"%\'').fetchall()
    for (raw,) in rows:
        try:
            ev = json.loads(raw)
        except ValueError:
            continue
        rail = ALIASES.get(ev.get("rail", ""), ev.get("rail", ""))
        counts[rail] = counts.get(rail, 0) + 1
    return counts, runs


def recent_blocks(limit: int = 10) -> list[dict[str, Any]]:
    """The latest blocked runs: what was asked, which rail blocked, and the evidence the rail check recorded."""
    with store.connect() as con:
        rows = con.execute(
            "SELECT r.run_id, r.kind, r.question, r.started_at, e.event FROM run_events e JOIN runs r USING (run_id) "
            'WHERE e.event LIKE \'%"decision": "block"%\' AND e.event LIKE \'%"type": "rail_checked"%\' '
            "ORDER BY r.started_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    out = []
    for run_id, kind, question, started, raw in rows:
        try:
            ev = json.loads(raw)
        except ValueError:
            continue
        out.append(
            {
                "run_id": run_id,
                "kind": kind,
                "question": redact(question or ""),
                "started_at": started,
                "stage": ev.get("stage"),
                "rail": ev.get("rail"),
                "reason": ev.get("reason"),
                "evidence": ev.get("evidence") or [],
            }
        )
    return out


def catalog() -> dict[str, Any]:
    with span("guardrails.catalog") as s:
        prompts = _prompts()
        counts, runs = block_counts()
        controls = []
        for c in CONTROLS:
            item = {**c, "switchable": c["id"] in SWITCHABLE, "blocks": counts.get(c["id"], 0)}
            task = item.pop("prompt_task", None)
            if task:
                item["judge_model"] = JUDGE
                item["prompt"] = prompts.get(task, "")
            controls.append(item)
        set_attributes(s, controls=len(controls), runs=runs)
        recent = recent_blocks()
        set_attributes(s, recent_blocks=len(recent))
        return {"controls": controls, "runs_counted": runs, "recent_blocks": recent}
