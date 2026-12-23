"""Prometheus metrics of every service: process and request metrics here, business metrics where they happen."""

from __future__ import annotations

import os
import time
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest, start_http_server

REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
SECONDS = Histogram("http_request_seconds", "Time to answer an HTTP request", ["route"])
EVENTS = Counter("events_total", "Messages a service has read from the event log", ["service", "result"])


def page() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def add_to(app: FastAPI) -> None:
    """Count requests and serve them at /metrics. Only numbers and route names, never a path with an ID in it.

    Off unless METRICS=on: a public deployment has nobody to scrape it and should not show its traffic to visitors.
    """
    if os.environ.get("METRICS") != "on":
        return

    @app.middleware("http")
    async def count(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        started = time.monotonic()
        response = await call_next(request)
        route = getattr(request.scope.get("route"), "path", "unmatched")
        REQUESTS.labels(request.method, route, str(response.status_code)).inc()
        SECONDS.labels(route).observe(time.monotonic() - started)
        return response

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return page()


def serve(port: int) -> None:
    """For a service that is not a web server."""
    start_http_server(port)
