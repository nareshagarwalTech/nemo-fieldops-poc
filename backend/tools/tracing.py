"""Thin OpenTelemetry helpers. Exporters are configured in Phase 3; spans are created everywhere from day one."""

from __future__ import annotations

import contextvars
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace

tracer = trace.get_tracer("fieldops")
run_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("fieldops_run_id", default=None)


def current_trace_id() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[trace.Span]:
    with tracer.start_as_current_span(name) as s:
        run_id = run_id_var.get()
        if run_id:
            s.set_attribute("fieldops.run_id", run_id)
        for key, value in attributes.items():
            if value is not None:
                s.set_attribute(f"fieldops.{key}", value if isinstance(value, str | int | float | bool) else str(value))
        yield s
