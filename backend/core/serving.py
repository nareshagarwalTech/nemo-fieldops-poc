"""Streaming and rate limits for run endpoints, shared by every pack's routes."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import HTTPException, Request
from opentelemetry import context as otel_context
from opentelemetry import trace
from sse_starlette import EventSourceResponse, ServerSentEvent

from core import access, store
from core.tracing import log, set_attributes, tracer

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


_drills = access.Window(120, RATE_LIMIT_WINDOW_S)


def attack_limit(request: Request) -> None:
    """Attack drills call no model, so they have their own limit and leave the visitor's runs alone."""
    if not _drills.hit(access.client_ip(request)):
        raise HTTPException(429, "too many drills from this address; try again in a few minutes")


def stream_run(
    domain: str,
    kind: str,
    question: str,
    run: AsyncIterator[dict[str, Any]],
    audit_extra: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    tenant: str = store.DEFAULT_TENANT,
) -> EventSourceResponse:
    """Stream one run as SSE and store it. The `api.stream` span covers the stream's whole lifetime, under the
    request span."""
    request_ctx = otel_context.get_current()

    async def events() -> AsyncIterator[ServerSentEvent]:
        runs = store.for_domain(domain)
        last: dict[str, Any] = {}
        with tracer.start_as_current_span("api.stream", context=request_ctx) as s:
            set_attributes(s, domain=domain, kind=kind, question=question)
            started = time.monotonic()
            seq = 0
            try:
                async for ev in run:
                    runs.record(seq, ev, kind, domain, tenant, audit_extra=audit_extra)
                    last = ev
                    if ev["type"] == "run_started":
                        set_attributes(s, run_id=ev["run_id"])
                        log(logging.INFO, "run started", kind=kind, question=question)
                    yield ServerSentEvent(
                        data=json.dumps(ev, default=str), event=ev["type"], id=f"{ev['run_id']}:{seq}"
                    )
                    seq += 1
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
