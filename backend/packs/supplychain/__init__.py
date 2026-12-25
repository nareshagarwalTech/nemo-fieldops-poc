"""Exception Desk: supply chain and order-to-cash exceptions for two invented distributors. All data is synthetic."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from core.pack import Pack, ToolSpec
from core.paths import REPO

if TYPE_CHECKING:
    from fastapi import APIRouter


def _router() -> APIRouter:
    from packs.supplychain.router import router

    return router


def health() -> tuple[bool, dict[str, Any]]:
    """Reports, never raises."""
    from packs.supplychain import inbox, lake_access

    checks: dict[str, Any] = {}
    try:
        checks["exceptions"] = len(inbox.exceptions())
        checks["data_plane"] = lake_access.plane().name
        return True, checks
    except Exception as exc:
        return False, checks | {"error": type(exc).__name__}


def load() -> Pack:
    from packs.supplychain import tools
    from packs.supplychain.rails import CATALOG, rails
    from packs.supplychain.team import investigate

    roles = tools.gateway.policy.roles
    specs = [
        ToolSpec(
            name=name,
            function=getattr(tools, name),
            access="draft" if name.startswith("draft_") else "read",
            agent_roles=tuple(r for r, allowed in roles.items() if name in allowed),
        )
        for name in sorted(set().union(*roles.values()))
    ]
    return Pack(
        id="supplychain",
        title="Exception Desk",
        roles=("analyst", "operations_manager", "finance_lead", "platform_admin"),
        default_role="analyst",
        approver_roles=("operations_manager", "finance_lead"),
        tools=tuple(specs),
        agents={"investigate": investigate},
        rails=rails,
        rail_catalog=CATALOG,
        router=_router,
        health=health,
        evals={"cases": REPO / "eval" / "desk_eval.py"},
        eval_results=REPO / "eval" / "results" / "desk",
        demo_runs=REPO / "data" / "demo_runs" / "desk",
    )
