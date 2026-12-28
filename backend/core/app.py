"""Builds the API from a list of packs.

The first pack keeps the original URLs (/api/...), so FieldOps and its recorded demos did not change when the second
domain arrived. Every other pack gets the same shared routes and its own under /api/<pack id>/. /api/domains lists
the packs for the UI's domain switcher.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from pydantic import BaseModel, Field

from core import access, decisions, metrics, rails_catalog, source, store
from core.pack import Pack
from core.serving import rate_limited
from core.tracing import current_trace_id, log, memory, setup, span


class SessionBody(BaseModel):
    code: str = Field(default="", max_length=200)


class RecheckBody(BaseModel):
    rail: str = Field(max_length=40)
    text: str = Field(min_length=1, max_length=4000)
    answer: str | None = Field(default=None, max_length=8000)
    times: int = Field(default=3, ge=1, le=5)


def create_app(packs: Sequence[Pack], title: str, version: str, service: str = "fieldops-api") -> FastAPI:
    ids = [p.id for p in packs]
    if not packs or len(set(ids)) != len(ids):
        raise ValueError(f"packs must be a non-empty list with unique ids, got {ids}")
    setup(service)
    app = FastAPI(title=title, version=version)
    # One span per request, not per SSE chunk.
    FastAPIInstrumentor.instrument_app(app, exclude_spans=["send", "receive"])
    if not HTTPXClientInstrumentor().is_instrumented_by_opentelemetry:
        HTTPXClientInstrumentor().instrument()
    # Security headers; an access-code token when required. No CORS: one origin.
    app.add_middleware(access.AccessMiddleware, default_role=packs[0].default_role)
    _platform_routes(app, packs)
    for i, pack in enumerate(packs):
        prefix = "/api" if i == 0 else f"/api/{pack.id}"
        guard = [Depends(access.refuse_changes(pack.id))]
        app.include_router(_pack_routes(pack), prefix=prefix, dependencies=guard)
        if pack.router is not None:
            app.include_router(pack.router(), prefix=prefix, dependencies=guard)
    metrics.add_to(app)
    _static_ui(app)
    return app


def _platform_routes(app: FastAPI, packs: Sequence[Pack]) -> None:
    roles = list(dict.fromkeys(r for p in packs for r in p.roles))

    @app.get("/api/session/status")
    def session_status() -> dict[str, Any]:
        """Whether this deployment needs an access code (the UI shows the code screen if so)."""
        return {"required": access.required()}

    @app.post("/api/session")
    def session(body: SessionBody, request: Request) -> dict[str, Any]:
        """Exchange the demo access code for a signed session token (8 hours)."""
        with span("api.session"):
            token = access.check_code(body.code, request, roles)
            log(logging.INFO, "session issued")
            return {"token": token, "expires_in": access.TOKEN_TTL_S, "roles": roles}

    @app.get("/api/domains")
    def domains() -> list[dict[str, Any]]:
        """The domains this deployment serves, in menu order, with the prefix of each one's routes."""
        return [
            {
                "id": p.id,
                "title": p.title,
                "roles": list(p.roles),
                "default_role": p.default_role,
                "approver_roles": list(p.approver_roles),
                "api_prefix": "/api" if i == 0 else f"/api/{p.id}",
            }
            for i, p in enumerate(packs)
        ]

    @app.get("/api/decisions")
    def decision_cards() -> list[dict[str, Any]]:
        """The Decision Lab: each question, its measured tables and what its record says."""
        with span("api.decisions"):
            return decisions.cards()

    @app.get("/api/source/{name}")
    def source_excerpt(name: str) -> dict[str, Any]:
        """A short piece of this app's own code, from a fixed list (core/source.py)."""
        with span("api.source", excerpt=name):
            try:
                return source.read(name)
            except LookupError as exc:  # an unknown name, or a file this image does not carry
                raise HTTPException(404, "no such excerpt") from exc

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        with span("api.health"):
            ok, checks = packs[0].health()
            for p in packs[1:]:
                pack_ok, checks[p.id] = p.health()
                ok = ok and pack_ok
            return {"status": "ok" if ok else "degraded", "checks": checks, "trace_id": current_trace_id()}


def _json_files(folder: Path | None) -> list[Path]:
    return sorted(folder.glob("*.json")) if folder else []


def _pack_routes(pack: Pack) -> APIRouter:
    """The routes every domain has: its runs, its rails, its eval results and its recorded runs."""
    api = APIRouter()

    @api.get("/runs")
    def runs(limit: int = 50) -> list[dict[str, Any]]:
        return store.for_domain(pack.id).list_runs(max(1, min(limit, 500)), pack.id)

    @api.get("/runs/{run_id}")
    def run_detail(run_id: str) -> dict[str, Any]:
        run = store.for_domain(pack.id).get_run(run_id)
        if run is None or run["domain"] != pack.id:
            raise HTTPException(404, f"unknown run {run_id}")
        return run

    @api.get("/runs/{run_id}/trace")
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

    @api.get("/guardrails")
    def guardrails_list() -> dict[str, Any]:
        """Every safety control, whether it can be switched off per run, and its block count. Read-only."""
        return rails_catalog.catalog(pack)

    @api.post("/guardrails/recheck", dependencies=[Depends(rate_limited)])
    async def guardrails_recheck(body: RecheckBody) -> dict[str, Any]:
        """Re-run one rail alone on the same text a few times and return each verdict with its evidence.

        Counts as one run against the rate limit. Changes nothing and stores nothing.
        """
        if pack.rails is None:
            raise HTTPException(404, f"{pack.title} has no rails")
        try:
            tries = await pack.rails.recheck(body.rail, body.text, body.answer, body.times)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        blocks = sum(t["decision"] == "block" for t in tries)
        return {"rail": body.rail, "tries": tries, "blocked": blocks, "allowed": len(tries) - blocks}

    @api.get("/eval")
    def eval_results() -> dict[str, Any]:
        """The committed eval output files, by name (the UI shows only these numbers)."""
        with span("api.eval"):
            return {p.stem: json.loads(p.read_text()) for p in _json_files(pack.eval_results)}

    @api.get("/demo-runs")
    def demo_runs() -> list[dict[str, Any]]:
        """Saved runs recorded from real runs, committed for replay if hosted NIM is slow or down."""
        with span("api.demo_runs"):
            out = []
            for p in _json_files(pack.demo_runs):
                d = json.loads(p.read_text())
                out.append(
                    {
                        k: d.get(k)
                        for k in ("run_id", "scene", "title", "kind", "question", "status", "trace_id", "recorded_at")
                    }
                    | {"exception_id": (d.get("options") or {}).get("exception_id")}
                )
            return sorted(out, key=lambda d: (d.get("scene") or 0, str(d.get("title"))))

    @api.get("/demo-runs/{run_id}")
    def demo_run(run_id: str) -> dict[str, Any]:
        path = next((p for p in _json_files(pack.demo_runs) if p.stem == run_id), None)
        if path is None:
            raise HTTPException(404, f"unknown demo run {run_id}")
        return dict(json.loads(path.read_text()))

    return api


def _static_ui(app: FastAPI) -> None:
    """In the image the API also serves the built React app (one origin, so no CORS). Unknown paths that are not
    /api fall back to index.html for client-side routes."""
    folder = os.environ.get("FIELDOPS_STATIC_DIR")
    if not folder or not Path(folder).is_dir():
        return
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    static = Path(folder).resolve()
    app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "not found")
        target = (static / path).resolve()
        if path and target.is_file() and target.is_relative_to(static):
            return FileResponse(target)
        return FileResponse(static / "index.html")
