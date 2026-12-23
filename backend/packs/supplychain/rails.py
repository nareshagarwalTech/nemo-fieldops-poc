"""Exception Desk's rails and its Guardrails page: which checks are engine rails, which are code, and why."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from core.pack import RailCatalog
from core.rails import Rails, RailSpec

SCREEN = "injection_screen"

rails = Rails(
    RailSpec(
        config_dir=Path(__file__).with_name("guardrails"),
        switchable={
            "tool_call_validation": ("tool_call", "tool call validation"),
            "regex_check_tool_call": ("tool_call", None),
            SCREEN: ("tool_result", None),
        },
        reasons={
            "regex_check_tool_call": "The draft claimed an approval. Only a person can approve, after the draft.",
            "tool_call_validation": "The tool call's arguments did not match the tool's schema.",
        },
        rules={
            "regex_check_tool_call": "Blocks a draft whose arguments set or claim an approval.",
            "tool_call_validation": "Blocks a call to an unknown tool, or with arguments that do not match its schema.",
        },
        own_checks=frozenset({SCREEN}),
    )
)


def control(id: str, layer: str, title: str, checks: str, where: str, stage: str, locked: str = "") -> dict[str, Any]:
    base = {"id": id, "layer": layer, "title": title, "checks": checks, "where": where, "stage": stage}
    return base | ({"locked_reason": locked} if locked else {})


PACK = "backend/packs/supplychain"
CATALOG = RailCatalog(
    controls=[
        control(
            SCREEN,
            "rule",
            "Hidden-instruction screen",
            "Withholds text in rows and documents that talks to the AI, such as a payment note that says to skip the "
            "checks. The facts beside it still arrive.",
            "backend/core/screen.py, run on every tool result",
            "tool_result",
        ),
        control(
            "tool_call_validation",
            "rule",
            "Tool-call validation",
            "Every draft must name a real tool and match its argument schema.",
            f"{PACK}/guardrails/config.yml (rails.tool_call), NeMo Guardrails",
            "tool_call",
        ),
        control(
            "regex_check_tool_call",
            "rule",
            "Draft cannot claim an approval",
            "A draft may not set an approval field or tell the reader that it is already approved.",
            f"{PACK}/guardrails/config.yml (rails.config.regex_detection.tool_call), NeMo Guardrails",
            "tool_call",
        ),
        control(
            "gateway",
            "code",
            "Tool gateway",
            "Each agent role has its own short list of tools and a signed token that names its tenant. A call outside "
            "the list, without a token or above a limit is refused and logged.",
            f"backend/core/gateway.py with the policy in {PACK}/gateway_policy.yaml",
            "tool_call",
            "The identity of the caller. Without it there is no tenant to read data for.",
        ),
        control(
            "proposal_checks",
            "code",
            "Proposal recomputed by code",
            "Works out the allowed action and its numbers again from the data. A proposal that differs, or a claim "
            "without evidence from this run, goes back once and then to a person.",
            f"{PACK}/checks.py, called by the reviewer step",
            "output",
            "Money and stock are decided by rules, so code checks them, not a second model.",
        ),
        control(
            "human_approval",
            "code",
            "A person approves, two above $2,000",
            "No agent has a tool that approves or applies. The operations manager decides, and a credit above $2,000 "
            "also needs the finance lead, who must be someone else.",
            f"{PACK}/approvals.py and {PACK}/router.py",
            "approval",
            "A design rule of the system: there is nothing for the model to switch on.",
        ),
        control(
            "apply_once",
            "code",
            "Applied once, and only with an approval",
            "The apply step reads the approval record again, checks the roles and the $5,000 limit again, and sends "
            "the action ID as idempotency key, so a repeat changes nothing.",
            f"{PACK}/approvals.py (approved_action) and {PACK}/erp.py",
            "approval",
            "The last check before the ERP.",
        ),
    ],
    aliases={
        **{f"gateway.{r}": "gateway" for r in ("authentication", "role_tools", "argument_limit")},
        **{f"gateway.{r}": "gateway" for r in ("tenant_rate", "tenant_concurrency")},
    },
)
