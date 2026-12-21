"""FieldOps Copilot API. Streaming endpoints use server-sent events; the event schema is docs/EVENTS.md.

Roles come from the `X-FieldOps-Role` header (technician by default). Approval and rejection are the only code
paths that change a work order's status, and they accept the planner role only. Phase 7 puts an access code in
front of this; the role header is a demo stand-in for real identity.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sse_starlette import EventSourceResponse, ServerSentEvent

from agent.config import CHAT_MODEL, RunOptions
from agent.runner import run_agent
from app import store
from tools import cmms, telemetry
from tools.tracing import current_trace_id, span

Role = Literal["technician", "planner"]
app = FastAPI(title="FieldOps Copilot API", version="0.2.0")


def role(x_fieldops_role: str | None = Header(default=None)) -> Role:
    value = (x_fieldops_role or "technician").lower()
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
    endpoint: Literal["hosted"] = "hosted"
    model: str = CHAT_MODEL

    def to_run(self) -> RunOptions:
        try:
            return RunOptions(rerank=self.rerank, guardrails=self.guardrails, model=self.model, endpoint=self.endpoint)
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
    async def events() -> AsyncIterator[ServerSentEvent]:
        con = store.connect()
        try:
            async for seq, ev in _enumerate(run_agent(question, options)):
                store.record(con, seq, ev, kind)
                yield ServerSentEvent(data=json.dumps(ev, default=str), event=ev["type"], id=f"{ev['run_id']}:{seq}")
        finally:
            con.close()

    return EventSourceResponse(events())


async def _enumerate(gen: AsyncIterator[dict[str, Any]]) -> AsyncIterator[tuple[int, dict[str, Any]]]:
    i = 0
    async for item in gen:
        yield i, item
        i += 1


def _cmms(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    with cmms.connect() as con:
        return fn(con, *args, **kwargs)


@app.get("/api/health")
def health() -> dict[str, Any]:
    with span("api.health"):
        checks: dict[str, Any] = {}
        try:
            checks["cmms"] = _cmms(lambda c: c.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0])
        except Exception as exc:  # health reports, never raises
            checks["cmms"] = f"error: {type(exc).__name__}"
        try:
            import lancedb

            from tools.index import TABLE
            from tools.paths import index_dir

            checks["index_chunks"] = lancedb.connect(str(index_dir())).open_table(TABLE).count_rows()
        except Exception as exc:
            checks["index_chunks"] = f"missing: {type(exc).__name__}"
        ok = isinstance(checks["cmms"], int)
        return {"status": "ok" if ok else "degraded", "checks": checks, "trace_id": current_trace_id()}


@app.post("/api/ask")
def ask(body: AskBody) -> EventSourceResponse:
    return _stream("ask", body.question, body.options.to_run())


def _alert(alert_id: str) -> dict[str, Any]:
    from tools.paths import data_dir

    alerts = json.loads((data_dir() / "alerts.json").read_text())
    alert = next((a for a in alerts if a["alert_id"].lower() == alert_id.lower()), None)
    if alert is None:
        raise HTTPException(404, f"unknown alert {alert_id}")
    return alert


@app.get("/api/alerts")
def alerts() -> list[dict[str, Any]]:
    from tools.paths import data_dir

    with span("api.alerts"):
        return list(json.loads((data_dir() / "alerts.json").read_text()))


@app.post("/api/alerts/{alert_id}/investigate")
def investigate(alert_id: str, body: InvestigateBody | None = None) -> EventSourceResponse:
    body = body or InvestigateBody()
    alert = _alert(alert_id)
    question = (
        f'Investigate alert {alert["alert_id"]} on {alert["asset_id"]}: "{alert["message"]}" '
        f"(raised {alert['raised_at']}). Rank the likely causes with evidence."
    )
    if body.draft:
        question += " Then draft a work order for the most likely cause."
    return _stream("investigate", question, body.options.to_run())


@app.get("/api/assets")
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


@app.get("/api/assets/{asset_id}/telemetry")
def asset_telemetry(asset_id: str, hours: int = 72) -> dict[str, Any]:
    with span("api.telemetry", asset_id=asset_id):
        if _cmms(cmms.get_asset, asset_id) is None:
            raise HTTPException(404, f"unknown asset {asset_id}")
        hours = max(6, min(hours, 720))
        summary = telemetry.summary(asset_id, hours=hours)
        summary["series"] = telemetry.series(asset_id, hours)
        return summary


@app.get("/api/work-orders")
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
    with span("api.work_order_decision", wo_id=wo_id, decision=decision):
        with cmms.connect() as con:
            row = con.execute("SELECT status FROM work_orders WHERE wo_id=?", (wo_id,)).fetchone()
            if row is None:
                raise HTTPException(404, f"unknown work order {wo_id}")
            if row["status"] != cmms.AWAITING_APPROVAL:
                raise HTTPException(409, f"{wo_id} is {row['status']}, not awaiting_approval")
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
        return {"wo_id": wo_id, "status": decision, "by": body.actor, "at": now}


@app.post("/api/work-orders/{wo_id}/approve")
def approve(wo_id: str, body: DecisionBody | None = None, r: Role = Depends(planner_only)) -> dict[str, Any]:
    return _decide(wo_id, "approved", body or DecisionBody(), r)


@app.post("/api/work-orders/{wo_id}/reject")
def reject(wo_id: str, body: DecisionBody | None = None, r: Role = Depends(planner_only)) -> dict[str, Any]:
    return _decide(wo_id, "rejected", body or DecisionBody(), r)


def _work_order(wo_id: str) -> dict[str, Any]:
    found: list[dict[str, Any]] = _cmms(cmms.query, "SELECT * FROM work_orders WHERE wo_id=?", (wo_id,))
    if not found:
        raise HTTPException(404, f"unknown work order {wo_id}")
    return found[0]


@app.post("/api/work-orders/{wo_id}/brief")
def brief(wo_id: str, body: InvestigateBody | None = None) -> EventSourceResponse:
    wo = _work_order(wo_id)
    question = (
        f"Write a pre-work brief for technicians for work order {wo_id} on {wo['asset_id']} "
        f'("{wo["title"]}", status {wo["status"]}). Planned steps: {wo.get("procedure_steps") or "none"}. '
        "Cover hazards, lockout/tagout and permit, tools and parts, and the inspection steps, citing the "
        "manuals. Do not draft a new work order."
    )
    return _stream("brief", question, (body or InvestigateBody()).options.to_run())


@app.post("/api/work-orders/{wo_id}/summary")
def summary(wo_id: str, body: InvestigateBody | None = None) -> EventSourceResponse:
    wo = _work_order(wo_id)
    question = (
        f"Write a post-work summary for the history record of work order {wo_id} on {wo['asset_id']} "
        f'("{wo["title"]}", status {wo["status"]}, codes {wo["problem_code"]}/{wo.get("cause_code")}). '
        f"Notes: {wo.get('technician_notes') or 'none'}. Use ISO 14224 style problem, cause and remedy "
        "codes. Do not draft a new work order."
    )
    return _stream("summary", question, (body or InvestigateBody()).options.to_run())


@app.get("/api/runs")
def runs(limit: int = 50) -> list[dict[str, Any]]:
    con = store.connect()
    try:
        return store.list_runs(con, max(1, min(limit, 500)))
    finally:
        con.close()


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str) -> dict[str, Any]:
    con = store.connect()
    try:
        run = store.get_run(con, run_id)
    finally:
        con.close()
    if run is None:
        raise HTTPException(404, f"unknown run {run_id}")
    return run
