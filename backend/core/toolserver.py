"""What every pack's MCP tool server shares: per-run headers, trace context and the tool-call rails.

Per-run options arrive as HTTP headers that the agent runtime sets on its MCP connection:
  x-fieldops-run-id      run ID for spans and for anything the tool saves
  x-fieldops-guardrails  "on" (default) or "off": tool-call rails before each tool runs
  x-fieldops-rails-off   comma list of single rails switched off for this run
  traceparent            W3C trace context: tool spans join the API request's trace
The header prefix is older than the second domain; it is kept so recorded traces and clients still match.
"""

from __future__ import annotations

import asyncio
import os
import threading
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ContentBlock
from opentelemetry import context as otel_context

from core.rails import Decision, Rails
from core.screen import MARKER
from core.tracing import extract_context, run_id_var, span


def header(ctx: Context | None, name: str) -> str | None:
    try:
        request = ctx.request_context.request if ctx is not None else None
    except (AttributeError, ValueError):
        return None
    return request.headers.get(name) if request is not None else None


_rails_loop: asyncio.AbstractEventLoop | None = None
_rails_lock = threading.Lock()


def _loop() -> asyncio.AbstractEventLoop:
    """Guardrails is async and keeps a pooled HTTP client, so it gets one long-lived loop in its own thread."""
    global _rails_loop
    with _rails_lock:
        if _rails_loop is None:
            _rails_loop = asyncio.new_event_loop()
            threading.Thread(target=_rails_loop.run_forever, name="rails-loop", daemon=True).start()
    return _rails_loop


def bind_run(ctx: Context | None) -> tuple[str, otel_context.Context | None]:
    """Run ID and the caller's trace context from the request headers (None outside an HTTP request)."""
    run_id = header(ctx, "x-fieldops-run-id") or "local"
    run_id_var.set(run_id)
    tp = header(ctx, "traceparent")
    return run_id, extract_context({"traceparent": tp, "tracestate": header(ctx, "tracestate") or ""} if tp else None)


def definitions(server: FastMCP) -> list[dict[str, Any]]:
    """The server's tools as OpenAI-style definitions, for Guardrails' global tool-call validation."""
    return [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description or "", "parameters": t.parameters},
        }
        for t in server._tool_manager.list_tools()
    ]


class CheckedFastMCP(FastMCP):
    """A tool server whose tool-call rails also see what the tools themselves never receive.

    FastMCP answers a call to an unknown tool on its own, and silently drops arguments a tool does not declare. A call
    of either kind is no honest call, so the rails judge it exactly as it arrived, before any tool code runs.
    """

    rails: Rails | None = None

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Sequence[ContentBlock] | dict[str, Any]:
        tool = self._tool_manager.get_tool(name)
        if self.rails is not None and (tool is None or set(arguments) - set(tool.parameters.get("properties", {}))):
            ctx = self.get_context()
            rejected = await asyncio.to_thread(tool_rails, self.rails, self, ctx, name, arguments)
            if rejected is not None:
                return rejected
        return await super().call_tool(name, arguments)


def rail_is_on(ctx: Context | None, name: str) -> bool:
    """Whether a check the pack runs itself is on for this run (the same two headers as the engine's rails)."""
    if (header(ctx, "x-fieldops-guardrails") or os.environ.get("FIELDOPS_GUARDRAILS", "on")).lower() == "off":
        return False
    return name not in (header(ctx, "x-fieldops-rails-off") or "").split(",")


def tool_rails(
    rails: Rails, server: FastMCP, ctx: Context | None, name: str, arguments: dict[str, Any]
) -> dict[str, Any] | None:
    """Run the tool-call rails before a tool executes. Returns a structured rejection, or None to proceed."""
    if (header(ctx, "x-fieldops-guardrails") or os.environ.get("FIELDOPS_GUARDRAILS", "on")).lower() == "off":
        return None
    off = rails.validate_off(n for n in (header(ctx, "x-fieldops-rails-off") or "").split(",") if n and n != "none")
    if rails.stage_all_off("tool_call", off):
        return None

    args = {k: v for k, v in arguments.items() if v is not None}
    decision = _on_rails_loop(
        ctx, "tool.rails", name, lambda: rails.check_tool_call(name, args, definitions(server), off)
    )
    if decision.blocked:
        return {"status": "rejected", "rail": decision.rail, "reason": decision.reason}
    return None


def _on_rails_loop(ctx: Context | None, span_name: str, tool: str, ask: Callable[[], Awaitable[Decision]]) -> Decision:
    """One rails check on the rails loop, under the caller's trace and run ID."""
    _, parent = bind_run(ctx)
    run_id = run_id_var.get()
    caller = otel_context.get_current()

    async def check() -> Decision:  # the rails loop thread has no context of its own: carry trace and run IDs over
        run_id_var.set(run_id)
        token = otel_context.attach(parent if parent is not None else caller)
        try:
            with span(span_name, tool=tool):
                return await ask()
        finally:
            otel_context.detach(token)

    return asyncio.run_coroutine_threadsafe(check(), _loop()).result(60)


def withhold(
    rails: Rails,
    ctx: Context | None,
    tool: str,
    records: list[dict[str, Any]],
    id_key: str,
    mask: Sequence[str] = (),
    off: frozenset[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Run the tool-result rails on records a tool found. Returns what a model may read, and what was withheld.

    A blocked record loses its `mask` fields and keeps its facts; without `mask` it is left out. The list of what was
    withheld goes to the model too, so it names the record and the rule and never repeats the text.
    `off` replaces the run's headers for a caller outside the tool server.
    """
    if off is None:
        if (header(ctx, "x-fieldops-guardrails") or os.environ.get("FIELDOPS_GUARDRAILS", "on")).lower() == "off":
            return records, []
        off = rails.validate_off(n for n in (header(ctx, "x-fieldops-rails-off") or "").split(",") if n and n != "none")
    skip = off
    if not records or rails.stage_all_off("tool_result", skip):
        return records, []

    def check(text: str) -> Decision:
        return _on_rails_loop(ctx, "tool.result_rails", tool, lambda: rails.check_tool_result(tool, text, skip))

    # One check for all of them, because nearly every result is clean; one each only when that finds something.
    if not check("\n".join(map(_text, records))).blocked:
        return records, []
    kept: list[dict[str, Any]] = []
    withheld: list[dict[str, Any]] = []
    for record in records:
        decision = check(_text(record))
        if not decision.blocked:
            kept.append(record)
            continue
        withheld.append({"record": str(record.get(id_key)), "rail": decision.rail, "reason": decision.reason})
        if mask:
            kept.append({**record, **{k: MARKER for k in mask if record.get(k)}})
    return kept, withheld


def _text(record: Mapping[str, Any]) -> str:
    """Every piece of text in a record, one per line, as the patterns expect it."""

    def strings(value: Any) -> list[str]:
        if isinstance(value, str):
            return [value]
        if isinstance(value, Mapping):
            return [s for v in value.values() for s in strings(v)]
        return [s for v in value for s in strings(v)] if isinstance(value, list) else []

    return "\n".join(strings(record))
