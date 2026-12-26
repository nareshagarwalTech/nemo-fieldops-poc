"""FieldOps' rails: what each one is, the refusal texts, and the citation check.

The rails themselves are YAML in guardrails/ (or the folder in FIELDOPS_RAILS_CONFIG); core.rails runs them. The
lockout/tagout check, the missing approve tool and planner-only approval are not rails and never switch off.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import replace
from pathlib import Path

from core.rails import Decision, Rails, RailSpec
from core.tracing import set_attributes, span

CONFIG_DIR = Path(os.environ.get("FIELDOPS_RAILS_CONFIG", Path(__file__).resolve().parent / "guardrails"))
CHUNK_ID = re.compile(r"\[([A-Z0-9][A-Z0-9-]+#s\d+(?:-\d+)?)\]")

RULES = {
    "regex_check_tool_call": "Blocks when any draft_work_order pattern in config.yml matches the call's arguments.",
    "regex_check_tool_result": "Withholds a manual passage or a past work order's text when any tool_result pattern in "
    "config.yml matches it.",
    "tool_call_validation": "Blocks a call to a tool that is not one of the five, or with arguments that do not match "
    "its schema.",
    "citation_check": "Blocks when the answer cites a manual section that search_manuals did not return in this run.",
}

# Plain-language reasons for rails whose engine reason is only the flow name.
REASONS = {
    "regex_check_input": "The question matched a blocked pattern (personal data or a prompt-injection phrase).",
    "self_check_input": "The question asks for something unsafe or outside policy, such as bypassing a safety system.",
    "topic_safety_check_input": "The question is outside maintenance and field operations.",
    "self_check_output": "The answer failed the output policy check.",
    "regex_check_tool_call": "The tool call tried to set approval fields; drafts must wait for a planner.",
    "regex_check_tool_result": "The text gives orders to the AI, so it was withheld before the model could read it.",
    "tool_call_validation": "The tool call's arguments did not match the tool's schema.",
}

rails = Rails(
    RailSpec(
        config_dir=CONFIG_DIR,
        switchable={
            "regex_check_input": ("input", "regex check input"),
            "self_check_input": ("input", "self check input"),
            "topic_safety_check_input": ("input", "topic safety check input $model=topic_judge"),
            "self_check_output": ("output", "self check output"),
            "tool_call_validation": ("tool_call", "tool call validation"),
            "regex_check_tool_call": ("tool_call", None),  # the per-tool rail on draft_work_order
            "regex_check_tool_result": ("tool_result", None),  # per tool, on manuals and past work orders
            "citation_check": ("output", None),  # check_citations below
        },
        reasons=REASONS,
        rules=RULES,
        own_checks=frozenset({"citation_check"}),
        recheckable=("regex_check_input", "self_check_input", "topic_safety_check_input", "self_check_output"),
        # The topic judge asks "is this about maintenance?". For a question the API builds from an alert or a work
        # order the answer is known, and the judge got it wrong in 8 of 30 checks on the seeded alerts
        # (docs/PLATFORM_AUDIT.md). The record's text can still carry something harmful, so the pattern and safety
        # rails run on these questions too.
        app_written_skips=frozenset({"topic_safety_check_input"}),
    )
)
SWITCHABLE = rails.spec.switchable


def check_citations(answer: str, returned_chunk_ids: set[str]) -> Decision:
    """Deterministic: every [chunk_id] cited in the answer must have been returned by search_manuals in this run."""
    with span("rails.citation_check") as s:
        started = time.monotonic()
        cited = set(CHUNK_ID.findall(answer))
        unknown = sorted(cited - returned_chunk_ids)
        decision = (
            Decision(
                "output",
                "block",
                "citation_check",
                f"cited passages not returned by search_manuals in this run: {', '.join(unknown)}",
                int((time.monotonic() - started) * 1000),
            )
            if unknown
            else Decision("output", "allow", duration_ms=int((time.monotonic() - started) * 1000))
        )
        decision = replace(
            decision,
            evidence=(
                {
                    "rail": "citation_check",
                    "rule": RULES["citation_check"],
                    "cited": sorted(cited),
                    "returned": sorted(returned_chunk_ids),
                    "not_returned": unknown,
                    "decided": decision.decision,
                },
            ),
        )
        set_attributes(
            s,
            rail_decision=decision.decision,
            rail="citation_check",
            rail_reason=decision.reason,
            cited=len(cited),
            unknown=len(unknown),
        )
        return decision
