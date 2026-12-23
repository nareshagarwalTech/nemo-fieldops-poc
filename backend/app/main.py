"""FieldOps Copilot API. Streaming endpoints use server-sent events; the event schema is docs/EVENTS.md.

Roles come from the `X-FieldOps-Role` header (technician by default). Approval and rejection are the only code
paths that change a work order's status, and they accept the planner role only. Phase 7 puts an access code in
front of this; the role header is a demo stand-in for real identity.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from pydantic import BaseModel, Field
from sse_starlette import EventSourceResponse, ServerSentEvent

from app import dashboard, data_explorer
from core import access, store
from core.tracing import current_trace_id, log, memory, set_attributes, setup, span, tracer
from packs.fieldops import guardrails_catalog
from packs.fieldops.agent import run_agent
from packs.fieldops.config import CHAT_MODEL, RunOptions
from tools import cmms, telemetry

setup("fieldops-api")
Role = Literal["technician", "planner"]
app = FastAPI(title="FieldOps Copilot API", version="0.3.0")
FastAPIInstrumentor.instrument_app(app, exclude_spans=["send", "receive"])  # one span per request, not per SSE chunk
HTTPXClientInstrumentor().instrument()
app.add_middleware(access.AccessMiddleware)  # security headers; access-code token when required. No CORS: one origin.

RATE_LIMIT_RUNS = int(os.environ.get("FIELDOPS_RATE_LIMIT_RUNS", "30"))
RATE_LIMIT_WINDOW_S = 600.0
_rate: dict[str, deque[float]] = defaultdict(deque)
_rate_lock = threading.Lock()


def rate_limited(request: Request) -> None:
    """Agent runs cost model tokens: per session RATE_LIMIT_RUNS per 10 minutes, per IP, and a daily cap."""
    ip = access.client_ip(request)
    client = getattr(request.state, "session_id", None) or request.headers.get("x-fieldops-session") or ip
    if not access.runs_per_ip.hit(ip):
        log(logging.WARNING, "ip rate limit exceeded")
        raise HTTPException(429, "rate limit: too many runs from this address; try again in a few minutes")
    now = time.monotonic()
    with _rate_lock:
        window = _rate[client]
        while window and now - window[0] > RATE_LIMIT_WINDOW_S:
            window.popleft()
        allowed = len(window) < RATE_LIMIT_RUNS
        if allowed:
            window.append(now)
    set_attributes(trace.get_current_span(), rate_limit="allow" if allowed else "deny", rate_limit_used=len(window))
    if not allowed:
        log(logging.WARNING, "rate limit exceeded", client=client)
        raise HTTPException(429, f"rate limit: {RATE_LIMIT_RUNS} runs per 10 minutes")
    if not access.daily_cap.take():
        log(logging.WARNING, "daily cap reached")
        raise HTTPException(429, "Demo limit reached for today. Replay mode still works: switch on Replay.")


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


def _audit_extra(final: dict[str, Any]) -> dict[str, Any]:
    wo = final.get("work_order") or {}
    return {"work_order_id": wo.get("wo_id"), "work_order_status": wo.get("status")}


def _stream(kind: str, question: str, options: RunOptions) -> EventSourceResponse:
    """Stream one run as SSE. The `api.stream` span covers the stream's whole lifetime, under the request span."""
    request_ctx = otel_context.get_current()

    async def events() -> AsyncIterator[ServerSentEvent]:
        runs = store.for_domain("fieldops")
        last: dict[str, Any] = {}
        with tracer.start_as_current_span("api.stream", context=request_ctx) as s:
            set_attributes(s, kind=kind, question=question)
            started = time.monotonic()
            try:
                async for seq, ev in _enumerate(run_agent(question, options)):
                    runs.record(seq, ev, kind, audit_extra=_audit_extra)
                    last = ev
                    if ev["type"] == "run_started":
                        set_attributes(s, run_id=ev["run_id"])
                        log(logging.INFO, "run started", kind=kind, question=question)
                    yield ServerSentEvent(
                        data=json.dumps(ev, default=str), event=ev["type"], id=f"{ev['run_id']}:{seq}"
                    )
            finally:
                set_attributes(s, outcome=last.get("type"), stream_ms=int((time.monotonic() - started) * 1000))
                log(
                    logging.INFO,
                    "run finished",
                    kind=kind,
                    outcome=last.get("type"),
                    duration_ms=last.get("duration_ms"),
                )

    return EventSourceResponse(events())


async def _enumerate(gen: AsyncIterator[dict[str, Any]]) -> AsyncIterator[tuple[int, dict[str, Any]]]:
    i = 0
    async for item in gen:
        yield i, item
        i += 1


def _cmms(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    with cmms.connect() as con:
        return fn(con, *args, **kwargs)


class SessionBody(BaseModel):
    code: str = Field(default="", max_length=200)


@app.get("/api/session/status")
def session_status() -> dict[str, Any]:
    """Whether this deployment needs an access code (the UI shows the code screen if so)."""
    return {"required": access.required()}


@app.post("/api/session")
def session(body: SessionBody, request: Request) -> dict[str, Any]:
    """Exchange the demo access code for a signed session token (8 hours)."""
    with span("api.session"):
        token = access.check_code(body.code, request)
        log(logging.INFO, "session issued")
        return {"token": token, "expires_in": access.TOKEN_TTL_S, "roles": ["technician", "planner"]}


@app.post("/api/admin/reset-cmms")
def reset_cmms(r: Role = Depends(planner_only)) -> dict[str, Any]:
    """Planner only: restore the mock CMMS to its seeded state (drafts and approvals are discarded)."""
    import shutil

    from core.paths import cmms_path, data_dir

    with span("api.reset_cmms", role=r):
        path = cmms_path()
        shutil.copyfile(data_dir() / "cmms.sqlite", path)
        count = _cmms(lambda c: c.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0])
        log(logging.WARNING, "cmms reset to seed", work_orders=count)
        return {"status": "reset", "work_orders": count}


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

            from core.paths import index_dir
            from tools.index import TABLE

            checks["index_chunks"] = lancedb.connect(str(index_dir())).open_table(TABLE).count_rows()
        except Exception as exc:
            checks["index_chunks"] = f"missing: {type(exc).__name__}"
        ok = isinstance(checks["cmms"], int)
        return {"status": "ok" if ok else "degraded", "checks": checks, "trace_id": current_trace_id()}


@app.post("/api/ask", dependencies=[Depends(rate_limited)])
def ask(body: AskBody) -> EventSourceResponse:
    return _stream("ask", body.question, body.options.to_run())


def _alert(alert_id: str) -> dict[str, Any]:
    from core.paths import data_dir

    alerts = json.loads((data_dir() / "alerts.json").read_text())
    alert = next((a for a in alerts if a["alert_id"].lower() == alert_id.lower()), None)
    if alert is None:
        raise HTTPException(404, f"unknown alert {alert_id}")
    return alert


@app.get("/api/alerts")
def alerts() -> list[dict[str, Any]]:
    from core.paths import data_dir

    with span("api.alerts"):
        return list(json.loads((data_dir() / "alerts.json").read_text()))


@app.post("/api/alerts/{alert_id}/investigate", dependencies=[Depends(rate_limited)])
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
        summary["anomalies"] = telemetry.anomalies(asset_id)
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


@app.get("/api/work-orders/{wo_id}")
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


@app.post("/api/work-orders/{wo_id}/brief", dependencies=[Depends(rate_limited)])
def brief(wo_id: str, body: InvestigateBody | None = None) -> EventSourceResponse:
    wo = _work_order(wo_id)
    question = (
        f"Write a pre-work brief for technicians for work order {wo_id} on {wo['asset_id']} "
        f'("{wo["title"]}", status {wo["status"]}). Planned steps: {wo.get("procedure_steps") or "none"}. '
        "Cover hazards, lockout/tagout and permit, tools and parts, and the inspection steps, citing the "
        "manuals. Do not draft a new work order."
    )
    return _stream("brief", question, (body or InvestigateBody()).options.to_run(app_written=True))


@app.post("/api/work-orders/{wo_id}/summary", dependencies=[Depends(rate_limited)])
def summary(wo_id: str, body: InvestigateBody | None = None) -> EventSourceResponse:
    wo = _work_order(wo_id)
    question = (
        f"Write a post-work summary for the history record of work order {wo_id} on {wo['asset_id']} "
        f'("{wo["title"]}", status {wo["status"]}, codes {wo["problem_code"]}/{wo.get("cause_code")}). '
        f"Notes: {wo.get('technician_notes') or 'none'}. Use ISO 14224 style problem, cause and remedy "
        "codes. Do not draft a new work order."
    )
    return _stream("summary", question, (body or InvestigateBody()).options.to_run(app_written=True))


@app.get("/api/runs")
def runs(limit: int = 50) -> list[dict[str, Any]]:
    return store.for_domain("fieldops").list_runs(max(1, min(limit, 500)))


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str) -> dict[str, Any]:
    run = store.for_domain("fieldops").get_run(run_id)
    if run is None:
        raise HTTPException(404, f"unknown run {run_id}")
    return run


@app.get("/api/runs/{run_id}/trace")
def run_trace(run_id: str) -> dict[str, Any]:
    """Spans this API process recorded for a run's trace (tool-server spans are in the trace viewer)."""
    run = run_detail(run_id)
    trace_id = run.get("trace_id")
    if not trace_id:
        raise HTTPException(404, f"run {run_id} has no trace")
    spans = [
        {
            "name": sp.name,
            "span_id": format(sp.context.span_id, "016x") if sp.context else None,
            "parent_id": format(sp.parent.span_id, "016x") if sp.parent else None,
            "start_ns": sp.start_time,
            "end_ns": sp.end_time,
            "attributes": dict(sp.attributes or {}),
        }
        for sp in sorted(memory.by_trace(trace_id), key=lambda x: x.start_time or 0)
    ]
    return {"run_id": run_id, "trace_id": trace_id, "spans": spans}


@app.get("/api/chunks/{chunk_id:path}")
def chunk(chunk_id: str) -> dict[str, Any]:
    """One manual passage by chunk_id, for the citation drawer (read from the synthetic manuals, no index)."""
    from core.paths import data_dir
    from tools.chunking import chunk_manual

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


@app.get("/api/dashboard")
def role_dashboard(who: Role = Depends(role)) -> dict[str, Any]:
    """KPIs and pending actions for the caller's role (X-FieldOps-Role). Read-only."""
    return dashboard.for_role(who)


@app.get("/api/guardrails")
def guardrails_list() -> dict[str, Any]:
    """Every safety control, whether it can be switched off per run, and its block count. Read-only."""
    return guardrails_catalog.catalog()


class RecheckBody(BaseModel):
    rail: str = Field(max_length=40)
    text: str = Field(min_length=1, max_length=4000)
    answer: str | None = Field(default=None, max_length=8000)
    times: int = Field(default=3, ge=1, le=5)


@app.post("/api/guardrails/recheck", dependencies=[Depends(rate_limited)])
async def guardrails_recheck(body: RecheckBody) -> dict[str, Any]:
    """Re-run one rail alone on the same text a few times and return each verdict with its evidence.

    Counts as one run against the rate limit. Changes nothing and stores nothing.
    """
    from packs.fieldops.rails import rails

    try:
        tries = await rails.recheck(body.rail, body.text, body.answer, body.times)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    blocks = sum(t["decision"] == "block" for t in tries)
    return {"rail": body.rail, "tries": tries, "blocked": blocks, "allowed": len(tries) - blocks}


class QueryBody(BaseModel):
    sql: str = Field(max_length=4000)


@app.get("/api/data/tables")
def data_tables() -> list[dict[str, Any]]:
    """Every dataset in the synthetic data, with its columns and row count (the Data tab)."""
    return data_explorer.tables()


@app.post("/api/data/query")
def data_query(body: QueryBody) -> dict[str, Any]:
    """Run one read-only SELECT over the whole dataset. Writes, PRAGMA and ATTACH are refused."""
    try:
        return data_explorer.run_query(body.sql)
    except data_explorer.QueryError as e:
        raise HTTPException(400, str(e)) from e


EVAL_RESULTS = Path(__file__).resolve().parents[2] / "eval" / "results"
DEMO_RUNS = Path(__file__).resolve().parents[2] / "data" / "demo_runs"


@app.get("/api/eval")
def eval_results() -> dict[str, Any]:
    """The committed eval output files, by name (the UI shows only these numbers)."""
    with span("api.eval"):
        return {p.stem: json.loads(p.read_text()) for p in sorted(EVAL_RESULTS.glob("*.json"))}


@app.get("/api/demo-runs")
def demo_runs() -> list[dict[str, Any]]:
    """Saved runs recorded from real runs, committed for replay if hosted NIM is slow or down."""
    with span("api.demo_runs"):
        out = []
        for p in sorted(DEMO_RUNS.glob("*.json")):
            d = json.loads(p.read_text())
            out.append(
                {
                    k: d.get(k)
                    for k in ("run_id", "scene", "title", "kind", "question", "status", "trace_id", "recorded_at")
                }
            )
        return sorted(out, key=lambda d: (d.get("scene") or 0, str(d.get("title"))))


@app.get("/api/demo-runs/{run_id}")
def demo_run(run_id: str) -> dict[str, Any]:
    path = DEMO_RUNS / f"{run_id}.json"
    if not path.is_file() or path.parent != DEMO_RUNS:
        raise HTTPException(404, f"unknown demo run {run_id}")
    return dict(json.loads(path.read_text()))


# In the image the API also serves the built React app (one origin, so no CORS). Unknown paths that are
# not /api fall back to index.html for client-side routes.
STATIC_DIR = os.environ.get("FIELDOPS_STATIC_DIR")
if STATIC_DIR and Path(STATIC_DIR).is_dir():
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    _static = Path(STATIC_DIR).resolve()
    app.mount("/assets", StaticFiles(directory=_static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "not found")
        target = (_static / path).resolve()
        if path and target.is_file() and target.is_relative_to(_static):
            return FileResponse(target)
        return FileResponse(_static / "index.html")
