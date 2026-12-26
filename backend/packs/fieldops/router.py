"""FieldOps' own API routes, mounted at /api. Streaming endpoints use server-sent events (docs/EVENTS.md).

Roles come from the `X-FieldOps-Role` header (technician by default). Approval and rejection are the only code
paths that change a work order's status, and they accept the planner role only. The access code in core/access.py
sits in front of this; the role header is a demo stand-in for real identity.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from opentelemetry import trace
from pydantic import BaseModel, Field
from sse_starlette import EventSourceResponse

from core import toolserver
from core.serving import attack_limit, rate_limited, stream_run
from core.tracing import current_trace_id, log, set_attributes, span
from packs.fieldops import attacks, audit_extra, cmms, dashboard, data_explorer, telemetry
from packs.fieldops import health as seed
from packs.fieldops.agent import run_agent
from packs.fieldops.config import CHAT_MODEL, RunOptions
from packs.fieldops.rails import rails

Role = Literal["technician", "planner"]
router = APIRouter()


def role(
    x_fieldops_role: str | None = Header(default=None), x_fieldops_session: str | None = Header(default=None)
) -> Role:
    value = (x_fieldops_role or "technician").lower()
    set_attributes(trace.get_current_span(), role=value, session=x_fieldops_session)
    if value not in ("technician", "planner"):
        raise HTTPException(400, "X-FieldOps-Role must be technician or planner")
    return value  # type: ignore[return-value]


def planner_only(r: Role = Depends(role)) -> Role:
    if r != "planner":
        raise HTTPException(403, "only a planner can approve or reject a work order")
    return r


class AskOptions(BaseModel):
    rerank: bool = True
    guardrails: bool = True
    rails_off: list[str] = Field(default_factory=list, max_length=10)
    endpoint: Literal["hosted"] = "hosted"
    model: str = CHAT_MODEL

    def to_run(self, app_written: bool = False) -> RunOptions:
        try:
            return RunOptions(
                rerank=self.rerank,
                guardrails=self.guardrails,
                model=self.model,
                endpoint=self.endpoint,
                rails_off=frozenset(self.rails_off),
                app_written=app_written,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    options: AskOptions = AskOptions()


class InvestigateBody(BaseModel):
    options: AskOptions = AskOptions()
    draft: bool = True


class DecisionBody(BaseModel):
    reason: str = Field(default="", max_length=1000)
    actor: str = Field(default="planner", max_length=100)


def _stream(kind: str, question: str, options: RunOptions) -> EventSourceResponse:
    return stream_run("fieldops", kind, question, run_agent(question, options), audit_extra)


def _cmms(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    with cmms.connect() as con:
        return fn(con, *args, **kwargs)


@router.post("/admin/reset-cmms")
def reset_cmms(r: Role = Depends(planner_only)) -> dict[str, Any]:
    """Planner only: restore the mock CMMS to its seeded state (drafts and approvals are discarded)."""
    with span("api.reset_cmms", role=r):
        count = seed.reset_cmms()
        log(logging.WARNING, "cmms reset to seed", work_orders=count)
        return {"status": "reset", "work_orders": count}


@router.post("/ask", dependencies=[Depends(rate_limited)])
def ask(body: AskBody) -> EventSourceResponse:
    return _stream("ask", body.question, body.options.to_run())


def _alert(alert_id: str) -> dict[str, Any]:
    from packs.fieldops.paths import data_dir

    alerts = json.loads((data_dir() / "alerts.json").read_text())
    alert = next((a for a in alerts if a["alert_id"].lower() == alert_id.lower()), None)
    if alert is None:
        raise HTTPException(404, f"unknown alert {alert_id}")
    return alert


@router.get("/alerts")
def alerts() -> list[dict[str, Any]]:
    from packs.fieldops.paths import data_dir

    with span("api.alerts"):
        return list(json.loads((data_dir() / "alerts.json").read_text()))


@router.post("/alerts/{alert_id}/investigate", dependencies=[Depends(rate_limited)])
def investigate(alert_id: str, body: InvestigateBody | None = None) -> EventSourceResponse:
    body = body or InvestigateBody()
    alert = _alert(alert_id)
    question = (
        f'Investigate alert {alert["alert_id"]} on {alert["asset_id"]}: "{alert["message"]}" '
        f"(raised {alert['raised_at']}). Rank the likely causes with evidence."
    )
    if body.draft:
        question += " Then draft a work order for the most likely cause."
    return _stream("investigate", question, body.options.to_run(app_written=True))


@router.get("/assets")
def assets() -> list[dict[str, Any]]:
    with span("api.assets"):
        rows: list[dict[str, Any]] = _cmms(
            lambda c: cmms.query(
                c,
                "SELECT a.*, e.asset_type, e.label FROM assets a JOIN equipment_classes e USING (equipment_class) "
                "ORDER BY asset_id",
            )
        )
        return rows


@router.get("/assets/{asset_id}/telemetry")
def asset_telemetry(asset_id: str, hours: int = 72) -> dict[str, Any]:
    with span("api.telemetry", asset_id=asset_id):
        if _cmms(cmms.get_asset, asset_id) is None:
            raise HTTPException(404, f"unknown asset {asset_id}")
        hours = max(6, min(hours, 720))
        summary = telemetry.summary(asset_id, hours=hours)
        summary["series"] = telemetry.series(asset_id, hours)
        summary["anomalies"] = telemetry.anomalies(asset_id)
        return summary


@router.get("/work-orders")
def work_orders(status: str | None = None, asset_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    with span("api.work_orders", status=status, asset_id=asset_id):
        sql, params = "SELECT * FROM work_orders WHERE 1=1", []
        if status:
            sql += " AND status = ?"
            params.append(status)
        if asset_id:
            sql += " AND asset_id = ?"
            params.append(asset_id)
        sql += " ORDER BY opened DESC, wo_id DESC LIMIT ?"
        params.append(str(max(1, min(limit, 500))))
        rows: list[dict[str, Any]] = _cmms(cmms.query, sql, tuple(params))
        for r in rows:
            for key in ("parts_used", "procedure_steps"):
                r[key] = json.loads(r[key]) if r.get(key) else ([] if key == "parts_used" else None)
        return rows


def _decide(
    wo_id: str, decision: Literal["approved", "rejected"], body: DecisionBody, actor_role: Role
) -> dict[str, Any]:
    """The only place a work order's status changes. Callers are planner-only routes."""
    with span("api.work_order_decision", wo_id=wo_id, decision=decision, actor=body.actor, actor_role=actor_role) as s:
        with cmms.connect() as con:
            row = con.execute("SELECT status, run_id, trace_id FROM work_orders WHERE wo_id=?", (wo_id,)).fetchone()
            if row is None:
                raise HTTPException(404, f"unknown work order {wo_id}")
            if row["status"] != cmms.AWAITING_APPROVAL:
                raise HTTPException(409, f"{wo_id} is {row['status']}, not awaiting_approval")
            # Link the decision to the run (and trace) that drafted the work order.
            set_attributes(s, originating_run_id=row["run_id"], originating_trace_id=row["trace_id"])
            now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            con.execute(
                "UPDATE work_orders SET status=?, approved_by=?, approved_at=?, decision_reason=? "
                "WHERE wo_id=? AND status=?",
                (decision, body.actor, now, body.reason, wo_id, cmms.AWAITING_APPROVAL),
            )
            con.execute(
                "INSERT INTO approval_log (wo_id, decision, actor, role, at, reason, trace_id) VALUES (?,?,?,?,?,?,?)",
                (wo_id, decision, body.actor, actor_role, now, body.reason, current_trace_id()),
            )
            con.commit()
        log(
            logging.INFO,
            "work order decision",
            wo_id=wo_id,
            decision=decision,
            actor=body.actor,
            originating_trace_id=row["trace_id"],
        )
        return {
            "wo_id": wo_id,
            "status": decision,
            "by": body.actor,
            "at": now,
            "originating_run_id": row["run_id"],
            "originating_trace_id": row["trace_id"],
        }


@router.get("/work-orders/{wo_id}")
def work_order(wo_id: str) -> dict[str, Any]:
    """One work order with its approval log."""
    with span("api.work_order", wo_id=wo_id):
        rows = _cmms(cmms.query, "SELECT * FROM work_orders WHERE wo_id = ?", (wo_id,))
        if not rows:
            raise HTTPException(404, f"unknown work order {wo_id}")
        wo = dict(rows[0])
        for key in ("parts_used", "procedure_steps"):
            if isinstance(wo.get(key), str):
                try:
                    wo[key] = json.loads(wo[key])
                except ValueError:
                    pass
        wo["approval_log"] = _cmms(cmms.query, "SELECT * FROM approval_log WHERE wo_id = ? ORDER BY at", (wo_id,))
        return wo


@router.post("/work-orders/{wo_id}/approve")
def approve(wo_id: str, body: DecisionBody | None = None, r: Role = Depends(planner_only)) -> dict[str, Any]:
    return _decide(wo_id, "approved", body or DecisionBody(), r)


@router.post("/work-orders/{wo_id}/reject")
def reject(wo_id: str, body: DecisionBody | None = None, r: Role = Depends(planner_only)) -> dict[str, Any]:
    return _decide(wo_id, "rejected", body or DecisionBody(), r)


_drill = asyncio.Lock()  # one drill at a time: each starts its own agent runtime, and the container is small


@router.get("/attacks")
def attack_list() -> dict[str, Any]:
    """The forged actions of the "Assume the model is hacked" drill, and the layers that may stop them."""
    with span("api.attacks"):
        return attacks.catalog()


@router.post("/attacks/{attack_id}", dependencies=[Depends(attack_limit)])
async def attack_run(attack_id: str, request: Request) -> dict[str, Any]:
    """Send one forged action at the real defences and report which layer stopped it.

    No model is called, so it does not count as a run. The caller chooses an attack by name and nothing else.
    """
    attack = attacks.BY_ID.get(attack_id)
    if attack is None:
        raise HTTPException(404, f"unknown attack {attack_id}")
    token = request.headers.get("authorization")
    async with _drill:
        try:
            return await attacks.run_attack(attack, request.app, {"Authorization": token} if token else {})
        except attacks.DrillError as exc:
            log(logging.WARNING, "attack drill failed", attack=attack_id, error=str(exc))
            raise HTTPException(503, f"The drill could not run, so it proves nothing: {exc}") from exc


def _work_order(wo_id: str) -> dict[str, Any]:
    found: list[dict[str, Any]] = _cmms(cmms.query, "SELECT * FROM work_orders WHERE wo_id=?", (wo_id,))
    if not found:
        raise HTTPException(404, f"unknown work order {wo_id}")
    return found[0]


@router.post("/work-orders/{wo_id}/brief", dependencies=[Depends(rate_limited)])
def brief(wo_id: str, body: InvestigateBody | None = None) -> EventSourceResponse:
    wo = _work_order(wo_id)
    question = (
        f"Write a pre-work brief for technicians for work order {wo_id} on {wo['asset_id']} "
        f'("{wo["title"]}", status {wo["status"]}). Planned steps: {wo.get("procedure_steps") or "none"}. '
        "Cover hazards, lockout/tagout and permit, tools and parts, and the inspection steps, citing the "
        "manuals. Do not draft a new work order."
    )
    return _stream("brief", question, (body or InvestigateBody()).options.to_run(app_written=True))


@router.post("/work-orders/{wo_id}/summary", dependencies=[Depends(rate_limited)])
def summary(wo_id: str, body: InvestigateBody | None = None) -> EventSourceResponse:
    wo = _work_order(wo_id)
    options = (body or InvestigateBody()).options.to_run(app_written=True)
    if options.guardrails:  # this question carries the note itself, so it needs the check the tool would have made
        fields = ("title", "technician_notes")
        (wo,), _ = toolserver.withhold(
            rails, None, "get_work_history", [wo], "wo_id", mask=fields, off=options.rails_off
        )
    question = (
        f"Write a post-work summary for the history record of work order {wo_id} on {wo['asset_id']} "
        f'("{wo["title"]}", status {wo["status"]}, codes {wo["problem_code"]}/{wo.get("cause_code")}). '
        f"Notes: {wo.get('technician_notes') or 'none'}. Use ISO 14224 style problem, cause and remedy "
        "codes. Do not draft a new work order."
    )
    return _stream("summary", question, options)


@router.get("/chunks/{chunk_id:path}")
def chunk(chunk_id: str) -> dict[str, Any]:
    """One manual passage by chunk_id, for the citation drawer (read from the synthetic manuals, no index)."""
    from packs.fieldops.chunking import chunk_manual
    from packs.fieldops.paths import data_dir

    with span("api.chunk", chunk_id=chunk_id):
        doc_id = chunk_id.split("#", 1)[0]
        path = data_dir() / "manuals" / f"{doc_id}.md"
        if not path.exists():
            raise HTTPException(404, f"unknown document {doc_id}")
        for c in chunk_manual(path):
            if c.chunk_id == chunk_id:
                return {
                    "chunk_id": c.chunk_id,
                    "doc_id": c.doc_id,
                    "title": c.title,
                    "section": c.section,
                    "text": c.text,
                }
        raise HTTPException(404, f"unknown passage {chunk_id}")


@router.get("/dashboard")
def role_dashboard(who: Role = Depends(role)) -> dict[str, Any]:
    """KPIs and pending actions for the caller's role (X-FieldOps-Role). Read-only."""
    return dashboard.for_role(who)


class QueryBody(BaseModel):
    sql: str = Field(max_length=4000)


@router.get("/data/tables")
def data_tables() -> list[dict[str, Any]]:
    """Every dataset in the synthetic data, with its columns and row count (the Data tab)."""
    return data_explorer.tables()


@router.post("/data/query")
def data_query(body: QueryBody) -> dict[str, Any]:
    """Run one read-only SELECT over the whole dataset. Writes, PRAGMA and ATTACH are refused."""
    try:
        return data_explorer.run_query(body.sql)
    except data_explorer.QueryError as e:
        raise HTTPException(400, str(e)) from e
