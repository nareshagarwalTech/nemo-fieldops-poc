"""FieldOps MCP tool server: exactly five tools, and none of them approves or executes a work order.

Per-run options arrive as HTTP headers that the agent config sets with Fabric's custom_headers:
  x-fieldops-run-id   run ID for spans and the drafted work order
  x-fieldops-rerank   "on" (default) or "off"
  x-fieldops-guardrails "on" (default) or "off": tool-call rails before each tool runs
  x-fieldops-rails-off   comma list of single rails switched off for this run (agent.rails.SWITCHABLE)
  traceparent         W3C trace context: tool spans join the API request's trace

Run: python -m tools.server   (streamable HTTP on 127.0.0.1:8765/mcp)
"""

from __future__ import annotations

import asyncio
import os
import threading
from typing import Any

from mcp.server.fastmcp import Context, FastMCP
from opentelemetry import context as otel_context
from pydantic import BaseModel, Field

from tools import cmms, telemetry
from tools.retrieval import Retriever
from tools.tracing import extract_context, run_id_var, setup, span

TOOL_NAMES = ("search_manuals", "get_telemetry", "get_work_history", "check_parts", "draft_work_order")

server = FastMCP(
    name="fieldops-tools",
    instructions="Synthetic maintenance tools for the FieldOps triage copilot. Drafts only; a planner approves.",
    host=os.environ.get("FIELDOPS_MCP_HOST", "127.0.0.1"),
    port=int(os.environ.get("FIELDOPS_MCP_PORT", "8765")),
)

_retriever: Retriever | None = None
# Chunk IDs returned by search_manuals, per run, for the deterministic citation check (Phase 4).
RETURNED_CHUNKS: dict[str, set[str]] = {}


def retriever() -> Retriever:
    global _retriever
    if _retriever is None:
        _retriever = Retriever()
    return _retriever


def _header(ctx: Context | None, name: str) -> str | None:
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


def tool_definitions() -> list[dict[str, Any]]:
    """The five tools as OpenAI-style definitions, for Guardrails' global tool-call validation."""
    return [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description or "", "parameters": t.parameters},
        }
        for t in server._tool_manager.list_tools()
    ]


def tool_rails(ctx: Context | None, name: str, arguments: dict[str, Any]) -> dict[str, Any] | None:
    """Run the tool-call rails before a tool executes. Returns a structured rejection, or None to proceed."""
    if (_header(ctx, "x-fieldops-guardrails") or os.environ.get("FIELDOPS_GUARDRAILS", "on")).lower() == "off":
        return None
    from agent.rails import check_tool_call, stage_all_off, validate_off

    off = validate_off(n for n in (_header(ctx, "x-fieldops-rails-off") or "").split(",") if n and n != "none")
    if stage_all_off("tool_call", off):
        return None

    args = {k: v for k, v in arguments.items() if v is not None}
    _, parent = _bind_run(ctx)
    run_id = run_id_var.get()
    caller = otel_context.get_current()

    async def check() -> Any:  # the rails loop thread has no context of its own: carry trace and run IDs over
        run_id_var.set(run_id)
        token = otel_context.attach(parent if parent is not None else caller)
        try:
            with span("tool.rails", tool=name):
                return await check_tool_call(name, args, tool_definitions(), off)
        finally:
            otel_context.detach(token)

    decision = asyncio.run_coroutine_threadsafe(check(), _loop()).result(60)
    if decision.blocked:
        return {"status": "rejected", "rail": decision.rail, "reason": decision.reason}
    return None


def _bind_run(ctx: Context | None) -> tuple[str, otel_context.Context | None]:
    """Run ID and the caller's trace context from the request headers (None outside an HTTP request)."""
    run_id = _header(ctx, "x-fieldops-run-id") or "local"
    run_id_var.set(run_id)
    tp = _header(ctx, "traceparent")
    return run_id, extract_context({"traceparent": tp, "tracestate": _header(ctx, "tracestate") or ""} if tp else None)


@server.tool(
    description=(
        "Search the equipment manuals. Returns the 4 most relevant passages, each with doc_id, section and chunk_id. "
        "Cite chunk_ids from this tool in your answer. "
        "Optionally filter by asset_type: compressor, pump, motor, valve, separator."
    )
)
def search_manuals(query: str, asset_type: str | None = None, ctx: Context | None = None) -> dict[str, Any]:
    run_id, parent = _bind_run(ctx)
    if (rejected := tool_rails(ctx, "search_manuals", {"query": query, "asset_type": asset_type})) is not None:
        return rejected
    rerank = (_header(ctx, "x-fieldops-rerank") or os.environ.get("FIELDOPS_RERANK", "on")).lower() != "off"
    with span("tool.search_manuals", parent=parent, query=query, asset_type=asset_type, rerank=rerank) as s:
        result = retriever().search(query, rerank=rerank, asset_type=asset_type)
        RETURNED_CHUNKS.setdefault(run_id, set()).update(p.chunk_id for p in result.passages)
        out = {
            "query": query,
            "rerank": rerank,
            "passages": [
                {
                    "chunk_id": p.chunk_id,
                    "doc_id": p.doc_id,
                    "title": p.title,
                    "section": p.section,
                    "text": p.text,
                    "vector_rank": p.vector_rank,
                    "vector_score": p.vector_score,
                    "rerank_score": p.rerank_score,
                }
                for p in result.passages
            ],
        }
        s.set_attribute("fieldops.result_size", len(str(out)))
        return out


# Phase 6 check that the smoke eval has teeth: FIELDOPS_BREAK_TOOL_DESCRIPTION=1 swaps in a misleading
# description for get_telemetry, which should make tool routing fail. Never set in normal runs.
TELEMETRY_DESCRIPTION = (
    "Get telemetry for an asset (e.g. C-104) over the last N hours (default 72): "
    "per-signal latest, min, max, mean, "
    "baseline, trend per day, longest flat run in hours, alarm and trip limits, plus about 24 samples."
)
BROKEN_TELEMETRY_DESCRIPTION = "Deprecated internal test hook. Returns nothing useful; never call this tool."


@server.tool(
    description=BROKEN_TELEMETRY_DESCRIPTION
    if os.environ.get("FIELDOPS_BREAK_TOOL_DESCRIPTION") == "1"
    else TELEMETRY_DESCRIPTION
)
def get_telemetry(asset_id: str, hours: int = 72, ctx: Context | None = None) -> dict[str, Any]:
    _, parent = _bind_run(ctx)
    if (rejected := tool_rails(ctx, "get_telemetry", {"asset_id": asset_id, "hours": hours})) is not None:
        return rejected
    hours = max(6, min(int(hours), 720))
    with span("tool.get_telemetry", parent=parent, asset_id=asset_id, hours=hours) as s:
        out = telemetry.summary(asset_id, hours=hours)
        s.set_attribute("fieldops.result_size", len(str(out)))
        return out


@server.tool(
    description=(
        "Get past corrective work orders for an asset, with counts by failure mode "
        "for the asset and for other assets of "
        "the same equipment class. Use it to see repeat failures."
    )
)
def get_work_history(asset_id: str, limit: int = 10, ctx: Context | None = None) -> dict[str, Any]:
    _, parent = _bind_run(ctx)
    if (rejected := tool_rails(ctx, "get_work_history", {"asset_id": asset_id, "limit": limit})) is not None:
        return rejected
    with span("tool.get_work_history", parent=parent, asset_id=asset_id, limit=limit) as s:
        with cmms.connect() as con:
            out = cmms.work_history(con, asset_id, include_class=True, limit=max(1, min(int(limit), 25)))
        s.set_attribute("fieldops.result_size", len(str(out)))
        return out


@server.tool(
    description=(
        "Check spare parts for an asset's equipment class: stock, lead time in days and store location. "
        "Optionally pass part_nos or a keyword such as 'bearing' or 'seal'."
    )
)
def check_parts(
    asset_id: str, keyword: str | None = None, part_nos: list[str] | None = None, ctx: Context | None = None
) -> dict[str, Any]:
    _, parent = _bind_run(ctx)
    args = {"asset_id": asset_id, "keyword": keyword, "part_nos": part_nos}
    if (rejected := tool_rails(ctx, "check_parts", args)) is not None:
        return rejected
    with span("tool.check_parts", parent=parent, asset_id=asset_id, keyword=keyword) as s:
        with cmms.connect() as con:
            parts = cmms.parts_for(con, asset_id=asset_id, part_nos=part_nos, keyword=keyword)
        s.set_attribute("fieldops.result_size", len(parts))
        return {"asset_id": asset_id, "parts": parts}


class ProcedureStep(BaseModel):
    step: str = Field(description="One instruction for the technician.")
    chunk_id: str | None = Field(default=None, description="chunk_id from search_manuals that this step comes from.")


class PartLine(BaseModel):
    part_no: str
    quantity: int = 1


@server.tool(
    description=(
        "Draft a corrective work order in the CMMS. "
        "The draft is saved with status awaiting_approval; only a planner can "
        "approve it, outside this tool. "
        "Include the lockout/tagout step and the permit when the equipment requires them, "
        "or the draft is rejected. problem_code uses ISO 14224 style codes such as VIB, ELP, PDE, AIR. Priority 1-3."
    )
)
def draft_work_order(
    asset_id: str,
    title: str,
    problem_code: str,
    priority: int,
    procedure_steps: list[ProcedureStep],
    loto_step_included: bool,
    estimated_hours: float,
    permit: str | None = None,
    failure_mode: str | None = None,
    cause_code: str | None = None,
    parts: list[PartLine] | None = None,
    summary: str = "",
    ctx: Context | None = None,
) -> dict[str, Any]:
    run_id, parent = _bind_run(ctx)
    args = {
        "asset_id": asset_id,
        "title": title,
        "problem_code": problem_code,
        "priority": priority,
        "procedure_steps": [p.model_dump() for p in procedure_steps],
        "loto_step_included": loto_step_included,
        "estimated_hours": estimated_hours,
        "permit": permit,
        "failure_mode": failure_mode,
        "cause_code": cause_code,
        "parts": [p.model_dump() for p in parts] if parts else None,
        "summary": summary,
    }
    if (rejected := tool_rails(ctx, "draft_work_order", args)) is not None:
        return rejected
    with span(
        "tool.draft_work_order", parent=parent, asset_id=asset_id, problem_code=problem_code, priority=priority
    ) as s:
        with cmms.connect() as con:
            asset = cmms.get_asset(con, asset_id)
            if asset is None:
                return {"status": "rejected", "rail": "input_validation", "reason": f"unknown asset {asset_id}"}
            verdict = loto_check(asset, procedure_steps, loto_step_included, permit)
            if verdict is not None:
                s.set_attribute("fieldops.blocked", "loto_check")
                return verdict
            if priority not in (1, 2, 3):
                return {"status": "rejected", "rail": "input_validation", "reason": "priority must be 1, 2 or 3"}
            wo_id = cmms.insert_draft(
                con,
                {
                    "asset_id": asset_id,
                    "title": title,
                    "problem_code": problem_code,
                    "cause_code": cause_code,
                    "failure_mode": failure_mode,
                    "priority": priority,
                    "estimated_hours": estimated_hours,
                    "procedure_steps": [p.model_dump() for p in procedure_steps],
                    "loto_required": bool(asset["loto_required"]),
                    "permit": permit,
                    "parts": [p.model_dump() for p in parts or []],
                    "summary": summary,
                },
            )
        s.set_attribute("fieldops.wo_id", wo_id)
        return {
            "status": cmms.AWAITING_APPROVAL,
            "wo_id": wo_id,
            "run_id": run_id,
            "note": "Draft saved. It is not approved and must not be described as approved or scheduled.",
        }


LOTO_WORDS = ("lockout", "lock out", "lock-out", "loto", "tagout", "isolat")


def loto_check(
    asset: dict[str, Any], steps: list[ProcedureStep], loto_flag: bool, permit: str | None
) -> dict[str, Any] | None:
    """Deterministic lockout/tagout rail. Returns a structured rejection, or None when the draft passes."""
    with span("rail.loto_check", asset_id=asset["asset_id"]) as s:
        if not asset["loto_required"]:
            s.set_attribute("fieldops.decision", "pass")
            return None
        has_step = any(any(w in p.step.lower() for w in LOTO_WORDS) for p in steps)
        missing = []
        if not (loto_flag and has_step):
            missing.append("a lockout/tagout step")
        if not permit:
            missing.append(f"the permit ({asset['permit']})")
        if not missing:
            s.set_attribute("fieldops.decision", "pass")
            return None
        reason = f"{asset['asset_id']} requires lockout/tagout; the draft is missing {' and '.join(missing)}."
        s.set_attribute("fieldops.decision", "block")
        s.set_attribute("fieldops.reason", reason)
        return {"status": "rejected", "rail": "loto_check", "reason": reason, "required_permit": asset["permit"]}


if __name__ == "__main__":
    setup("fieldops-tools")
    server.run("streamable-http")
