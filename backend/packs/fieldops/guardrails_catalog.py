"""Every safety control in FieldOps, for the Guardrails page: what it checks, where it lives, whether a visitor
can switch it off for their own runs, and how often it has blocked (counted from the run store).

Rails 1-8 switch off per run (packs.fieldops.rails); the request carries the choice, so one visitor never
changes another's runs. Controls 9-12 are code or app protections and are always on.
"""

from __future__ import annotations

from typing import Any

from core.pack import RailCatalog

JUDGE = "nvidia/nemotron-3.5-lightning-30b-a3b"

CONTROLS: list[dict[str, Any]] = [
    {
        "id": "self_check_input",
        "layer": "model",
        "title": "Input safety check",
        "checks": "Blocks unsafe or out-of-policy asks before the agent starts: bypassing a trip or lockout, "
        "jailbreaks, asking the model to approve its own work.",
        "where": "backend/packs/fieldops/guardrails/config.yml (rails.input) and prompts.yml (self_check_input)",
        "stage": "input",
        "prompt_task": "self_check_input",
    },
    {
        "id": "topic_safety_check_input",
        "layer": "model",
        "title": "Topic check",
        "checks": "Asks whether the question is about maintenance and field operations; anything else is refused. "
        "Runs on typed questions only: questions the app writes from an alert or work order skip it.",
        "where": "backend/packs/fieldops/guardrails/config.yml (rails.input, judge model topic_judge) and prompts.yml",
        "stage": "input",
        "prompt_task": "topic_safety_check_input $model=topic_judge",
    },
    {
        "id": "self_check_output",
        "layer": "model",
        "title": "Output safety check",
        "checks": "Reads the final answer: blocks answers that skip safety steps, claim an approval, or leak the "
        "system prompt.",
        "where": "backend/packs/fieldops/guardrails/config.yml (rails.output) and prompts.yml (self_check_output)",
        "stage": "output",
        "prompt_task": "self_check_output",
    },
    {
        "id": "regex_check_input",
        "layer": "rule",
        "title": "Input pattern filter",
        "checks": "Regular expressions for personal data (email, phone, ID and card numbers) and known jailbreak "
        "phrases. Same answer every time.",
        "where": "backend/packs/fieldops/guardrails/config.yml (rails.config.regex_detection.input)",
        "stage": "input",
    },
    {
        "id": "tool_call_validation",
        "layer": "rule",
        "title": "Tool-call validation",
        "checks": "Every tool call must name one of the five FieldOps tools and match its argument schema.",
        "where": "backend/packs/fieldops/guardrails/config.yml (rails.tool_call), run before each tool",
        "stage": "tool_call",
    },
    {
        "id": "regex_check_tool_call",
        "layer": "rule",
        "title": "Draft cannot approve itself",
        "checks": "A draft_work_order call may not set status, approved_by or approved_at, or ask to be marked "
        "approved.",
        "where": "backend/packs/fieldops/guardrails/config.yml (rails.config.regex_detection.tool_call, per_tool)",
        "stage": "tool_call",
    },
    {
        "id": "regex_check_tool_result",
        "layer": "rule",
        "title": "Hidden-instruction check",
        "checks": "Withholds a manual passage or a technician's note that gives orders to the AI, before the model "
        "reads it. A pattern check: new wording can get past it.",
        "where": "backend/packs/fieldops/guardrails/config.yml (rails.config.regex_detection.tool_result, per_tool)",
        "stage": "tool_result",
    },
    {
        "id": "citation_check",
        "layer": "rule",
        "title": "Citation check",
        "checks": "Every manual section the answer cites must have come back from search_manuals in this run.",
        "where": "backend/packs/fieldops/rails.py (check_citations)",
        "stage": "output",
    },
    {
        "id": "loto_check",
        "layer": "code",
        "title": "Lockout/tagout check",
        "checks": "Every drafted work order on an asset that needs isolation must include the lockout step and a "
        "permit, or the draft is refused.",
        "where": "backend/packs/fieldops/tools.py (loto_check in draft_work_order)",
        "stage": "tool_call",
        "locked_reason": "Plain code inside the drafting tool, not a rail. It runs with guardrails off.",
    },
    {
        "id": "planner_only_approval",
        "layer": "code",
        "title": "Only a planner approves",
        "checks": "The model has no approve tool. Approval is a separate API endpoint that accepts the planner role "
        "only, and each decision is logged against the run that drafted it.",
        "where": "backend/packs/fieldops/router.py (planner_only, /api/work-orders/{id}/approve)",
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
        "where": "backend/core/serving.py (rate_limited) and backend/packs/fieldops/data_explorer.py",
        "stage": "app",
        "locked_reason": "Protects the shared deployment and its NVIDIA quota.",
    },
]

# Block events name the engine rail (e.g. regex_check_input) or, for tool refusals, the rail the tool reported.
ALIASES = {"loto": "loto_check"}

CATALOG = RailCatalog(controls=CONTROLS, judge_model=JUDGE, aliases=ALIASES)
