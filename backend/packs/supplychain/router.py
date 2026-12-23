"""Exception Desk's own routes, mounted at /api/supplychain. Only the decision routes change anything."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from opentelemetry import trace
from pydantic import BaseModel, Field
from sse_starlette import EventSourceResponse

from core import store
from core.models import CHAT_MODEL, CHAT_MODEL_FAST, endpoints
from core.serving import rate_limited, stream_run
from core.tracing import set_attributes, span
from packs.supplychain import approvals, documents, inbox, lake_access, team
from packs.supplychain.paths import desk_dir
from packs.supplychain.tools import DOMAIN

Role = Literal["analyst", "operations_manager", "finance_lead"]
router = APIRouter()


def role(x_fieldops_role: str | None = Header(default=None)) -> Role:
    value = (x_fieldops_role or "analyst").lower()
    set_attributes(trace.get_current_span(), role=value)
    if value not in ("analyst", "operations_manager", "finance_lead"):
        raise HTTPException(400, "X-FieldOps-Role must be analyst, operations_manager or finance_lead")
    return value  # type: ignore[return-value]


class RunBody(BaseModel):
    guardrails: bool = True
    rails_off: list[str] = Field(default_factory=list, max_length=10)
    model: str = CHAT_MODEL
    router: bool = True  # the small model does triage; off sends every step to the large model
    memory: bool = True
    data_plane: str = ""
    endpoint: str = "hosted"

    def options(self) -> team.DeskOptions:
        try:
            return team.DeskOptions(
                small=CHAT_MODEL_FAST if self.router else self.model,
                large=self.model,
                memory=self.memory,
                guardrails=self.guardrails,
                rails_off=tuple(self.rails_off),
                data_plane=self.data_plane,
                endpoint=self.endpoint,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


class DeskDecision(BaseModel):
    actor: str = Field(min_length=1, max_length=100)
    reason: str = Field(default="", max_length=1000)


def _exception(exception_id: str) -> dict[str, Any]:
    found = inbox.exception(exception_id)
    if found is None:
        raise HTTPException(404, f"unknown exception {exception_id}")
    return found


def _state(run: dict[str, Any] | None) -> str:
    """What the inbox shows: new, running, awaiting_approval, a run's outcome, or failed."""
    if run is None:
        return "new"
    if run["status"] == "succeeded":
        return str((run["final"] or {}).get("status", "closed"))
    return str(run["status"])


@router.get("/settings")
def settings() -> dict[str, Any]:
    """What the switch bar can offer here. URLs and keys are not shown."""
    return {
        "models": sorted(team.ALLOWED_MODELS),
        "data_planes": lake_access.offered(),
        "default_data_plane": lake_access.default_plane(),
        "endpoints": list(endpoints()),
    }


@router.get("/exceptions")
def exceptions(kind: str | None = None, tenant: str | None = None) -> dict[str, Any]:
    with span("api.exceptions"):
        latest = store.for_domain(DOMAIN).latest_by_option(DOMAIN, "exception_id")
        rows = [
            x
            | {
                "state": _state(latest.get(x["exception_id"])),
                "run_id": (latest.get(x["exception_id"]) or {}).get("run_id"),
            }
            for x in inbox.exceptions()
            if kind in (None, x["kind"]) and tenant in (None, x["tenant_id"])
        ]
        return {"exceptions": rows, "states": Counter(r["state"] for r in rows), "data_plane": lake_access.plane().name}


@router.get("/exceptions/{exception_id}")
def exception(exception_id: str) -> dict[str, Any]:
    x = _exception(exception_id)
    latest = store.for_domain(DOMAIN).latest_by_option(DOMAIN, "exception_id").get(exception_id)
    return x | {"state": _state(latest), "run_id": latest["run_id"] if latest else None}


@router.post("/exceptions/{exception_id}/investigate", dependencies=[Depends(rate_limited)])
def investigate(exception_id: str, body: RunBody | None = None) -> EventSourceResponse:
    x = team.prepare(_exception(exception_id))
    run = team.investigate(x, (body or RunBody()).options())
    return stream_run(DOMAIN, "investigate", team.question(x), run, tenant=x["tenant_id"])


@router.get("/approvals")
def list_approvals() -> list[dict[str, Any]]:
    with span("api.approvals"):
        rows = store.for_domain(DOMAIN).list_approvals(DOMAIN)
        return [a for r in rows if not r["approval_id"].endswith("-2") and (a := approvals.standing(r["approval_id"]))]


@router.get("/approvals/{action_id}")
def approval(action_id: str) -> dict[str, Any]:
    found = approvals.standing(action_id)
    if found is None:
        raise HTTPException(404, f"unknown action {action_id}")
    return found


async def _decide(action_id: str, decision: str, body: DeskDecision, who: Role) -> dict[str, Any]:
    with span("api.decision", action_id=action_id, decision=decision, role=who):
        try:
            row = approvals.decide(action_id, decision, body.actor, who, body.reason)
        except KeyError as exc:
            raise HTTPException(404, f"unknown action {action_id}") from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except store.AlreadyDecidedError as exc:
            raise HTTPException(409, f"{action_id} is already decided") from exc
        # The rest is plain code: apply, wait for the ERP's confirmation, close. Nothing here calls a model.
        events = await team.carry_on(row["run_id"]) if row["status"] in ("approved", "rejected") else []
        return {"approval": row, "events": events}


@router.post("/approvals/{action_id}/approve")
async def approve(action_id: str, body: DeskDecision, who: Role = Depends(role)) -> dict[str, Any]:
    return await _decide(action_id, "approved", body, who)


@router.post("/approvals/{action_id}/reject")
async def reject(action_id: str, body: DeskDecision, who: Role = Depends(role)) -> dict[str, Any]:
    return await _decide(action_id, "rejected", body, who)


@router.post("/runs/{run_id}/resume", dependencies=[Depends(rate_limited)])
async def resume(run_id: str) -> dict[str, Any]:
    """Continue a run whose process stopped. A run that waits for a person, or has ended, is left as it is."""
    try:
        return {"events": await team.carry_on(run_id)}
    except KeyError as exc:
        raise HTTPException(404, f"no saved state for run {run_id}") from exc


@router.get("/tool-calls")
def tool_calls(run_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    """The gateway's audit log: who called what, and what was decided. Arguments are stored as a hash only."""
    rows = store.for_domain(DOMAIN).list_tool_calls(run_id, DOMAIN, max(1, min(limit, 500)))
    return [r | {"evidence": json.loads(r["evidence"] or "[]")} for r in rows]


@router.get("/passages/{chunk_id:path}")
def passage(chunk_id: str) -> dict[str, Any]:
    """One section of a contract, playbook or policy, for the evidence panel."""
    for p in documents.passages(desk_dir() / "documents"):
        if p.chunk_id == chunk_id:
            return {"chunk_id": p.chunk_id, "title": p.title, "section": p.section, "text": p.text}
    raise HTTPException(404, f"unknown passage {chunk_id}")
