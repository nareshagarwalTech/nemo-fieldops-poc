"""Tracing and logging for every FieldOps process (API, MCP tool server, scripts).

- `setup(service)` installs an OpenTelemetry tracer provider. Spans go to OTLP/HTTP when
  OTEL_EXPORTER_OTLP_ENDPOINT is set (docker-compose runs a collector on :4318), and are always kept in a
  small in-process buffer so tests and the API can read them back.
- W3C trace context crosses process boundaries in the `traceparent` header: API -> agent runtime config
  (Fabric `custom_headers`) -> MCP tool server.
- Logs are JSON lines on stderr, each with trace_id and run_id. Secrets are redacted from log lines and span
  attributes. FIELDOPS_CAPTURE_PAYLOADS=0 drops prompts, answers and tool payloads from spans and logs
  (default on: all data is synthetic).
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import sys
import threading
from collections import deque
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

from opentelemetry import context as otel_context
from opentelemetry import propagate, trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter, SpanExportResult

tracer = trace.get_tracer("fieldops")
run_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("fieldops_run_id", default=None)

# Values that must never leave the process: NVIDIA and Databricks keys, bearer tokens, the demo access code, and the
# password inside a database address.
SECRET_PATTERNS = [
    re.compile(r"nvapi-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\bdapi[0-9a-f]{20,}(?:-\d+)?"),
    re.compile(r"(://[^:/@\s]+:)[^@\s]+(?=@)"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{8,}"),
    re.compile(r"(?i)(\"?(?:api[_-]?key|authorization|x-access-code|password|secret)\"?\s*[:=]\s*\"?)[^\s\",}]+"),
]
PAYLOAD_KEYS = ("question", "query", "text", "input", "output", "answer", "prompt")
_provider_lock = threading.Lock()
_configured: set[str] = set()


def capture_payloads() -> bool:
    return os.environ.get("FIELDOPS_CAPTURE_PAYLOADS", "1").lower() not in ("0", "false", "off", "no")


def redact(text: str) -> str:
    for pattern in SECRET_PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) if m.groups() else "") + "[REDACTED]", text)
    for name in ("NVIDIA_API_KEY", "FIELDOPS_SESSION_KEY"):
        value = os.environ.get(name)
        if value and len(value) >= 8:
            text = text.replace(value, "[REDACTED]")
    return text


class MemoryExporter(SpanExporter):
    """Keeps the most recent spans in memory (tests, and the API's trace view)."""

    def __init__(self, maxlen: int = 5000) -> None:
        self.spans: deque[ReadableSpan] = deque(maxlen=maxlen)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        self.spans.extend(spans)
        return SpanExportResult.SUCCESS

    def by_trace(self, trace_id: str) -> list[ReadableSpan]:
        return [s for s in self.spans if s.context is not None and format(s.context.trace_id, "032x") == trace_id]

    def clear(self) -> None:
        self.spans.clear()


memory = MemoryExporter()


def setup(service: str) -> None:
    """Idempotent: install the tracer provider and JSON logging for this process."""
    with _provider_lock:
        if _configured:
            return
        provider = TracerProvider(resource=Resource.create({"service.name": service, "service.namespace": "fieldops"}))
        provider.add_span_processor(SimpleSpanProcessor(memory))
        if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"):
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(provider)
        _configure_logging(service)
        _configured.add(service)


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        ctx = trace.get_current_span().get_span_context()
        line: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname.lower(),
            "service": self.service,
            "logger": record.name,
            "msg": record.getMessage(),
            "trace_id": format(ctx.trace_id, "032x") if ctx.is_valid else None,
            "run_id": run_id_var.get(),
        }
        extra = getattr(record, "fields", None)
        if isinstance(extra, Mapping):
            line.update({k: v for k, v in extra.items() if capture_payloads() or k not in PAYLOAD_KEYS})
        if record.exc_info:
            line["exc"] = self.formatException(record.exc_info)
        return redact(json.dumps(line, default=str))


def _configure_logging(service: str) -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(os.environ.get("FIELDOPS_LOG_LEVEL", "INFO"))
    for noisy in ("uvicorn.access", "uvicorn.error", "uvicorn", "httpx", "mcp", "lancedb"):
        logging.getLogger(noisy).handlers[:] = []
        logging.getLogger(noisy).propagate = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # Guardrails logs every rail prompt at INFO; rail decisions are on spans, so keep its log to warnings.
    logging.getLogger("nemoguardrails").setLevel(os.environ.get("FIELDOPS_RAILS_LOG_LEVEL", "WARNING"))


def log(level: int, msg: str, **fields: Any) -> None:
    logging.getLogger("fieldops").log(level, msg, extra={"fields": fields})


def current_trace_id() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


def inject_headers() -> dict[str, str]:
    """W3C trace context of the current span, for an outbound hop (traceparent, tracestate)."""
    carrier: dict[str, str] = {}
    propagate.inject(carrier)
    return carrier


def extract_context(headers: Mapping[str, str] | None) -> otel_context.Context | None:
    if not headers or not headers.get("traceparent"):
        return None
    return propagate.extract(dict(headers))


def _attr(value: Any) -> str | int | float | bool:
    if isinstance(value, bool | int | float):
        return value
    return redact(value if isinstance(value, str) else json.dumps(value, default=str))[:4000]


@contextmanager
def span(name: str, parent: otel_context.Context | None = None, **attributes: Any) -> Iterator[trace.Span]:
    with tracer.start_as_current_span(name, context=parent) as s:
        run_id = run_id_var.get()
        if run_id:
            s.set_attribute("fieldops.run_id", run_id)
        set_attributes(s, **attributes)
        yield s


def set_attributes(s: trace.Span, **attributes: Any) -> None:
    for key, value in attributes.items():
        if value is None or (key in PAYLOAD_KEYS and not capture_payloads()):
            continue
        s.set_attribute(f"fieldops.{key}", _attr(value))
