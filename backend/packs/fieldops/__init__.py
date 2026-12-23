"""FieldOps Copilot: maintenance triage on NVIDIA's NeMo stack."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from core.pack import Pack
from core.paths import REPO

if TYPE_CHECKING:
    from fastapi import APIRouter


def audit_extra(final: dict[str, Any]) -> dict[str, Any]:
    wo = final.get("work_order") or {}
    return {"work_order_id": wo.get("wo_id"), "work_order_status": wo.get("status")}


def _router() -> APIRouter:
    from packs.fieldops.router import router

    return router


def load() -> Pack:
    """Build the pack. A function, so importing one FieldOps module does not load the agent and the tool server."""
    from packs.fieldops.agent import run_agent
    from packs.fieldops.guardrails_catalog import CATALOG
    from packs.fieldops.health import health, reset_cmms
    from packs.fieldops.rails import rails
    from packs.fieldops.tools import TOOLS

    return Pack(
        id="fieldops",
        title="FieldOps Copilot",
        roles=("technician", "planner"),
        default_role="technician",
        approver_roles=("planner",),
        tools=TOOLS,
        agents={"triage": run_agent},
        rails=rails,
        rail_catalog=CATALOG,
        router=_router,
        audit_extra=audit_extra,
        health=health,
        seed=reset_cmms,
        evals={"golden_set": REPO / "eval" / "helix_eval.py", "rails": REPO / "eval" / "rails_eval.py"},
        eval_results=REPO / "eval" / "results",
        demo_runs=REPO / "data" / "demo_runs",
    )
