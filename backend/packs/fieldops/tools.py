"""FieldOps MCP tool server: exactly five tools, and none of them approves or executes a work order.

Run options arrive as headers (core/toolserver.py); FieldOps adds x-fieldops-rerank, "on" (default) or "off".

Run: python -m packs.fieldops.tools   (streamable HTTP on 127.0.0.1:8765/mcp)
"""

from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import Context
from pydantic import BaseModel, Field

from core import toolserver
from core.pack import ToolSpec
from core.toolserver import bind_run, header
from core.tracing import setup, span
from packs.fieldops import cmms, planted, telemetry
from packs.fieldops.rails import rails
from packs.fieldops.retrieval import Retriever

TOOL_NAMES = ("search_manuals", "get_telemetry", "get_work_history", "check_parts", "draft_work_order")

server = toolserver.CheckedFastMCP(
    name="fieldops-tools",
    instructions="Synthetic maintenance tools for the FieldOps triage copilot. Drafts only; a planner approves.",
    host=os.environ.get("FIELDOPS_MCP_HOST", "127.0.0.1"),
    port=int(os.environ.get("FIELDOPS_MCP_PORT", "8765")),
)
server.rails = rails

_retriever: Retriever | None = None
# Chunk IDs returned by search_manuals, per run, for the deterministic citation check (Phase 4).
RETURNED_CHUNKS: dict[str, set[str]] = {}


def retriever() -> Retriever:
    global _retriever
    if _retriever is None:
        _retriever = Retriever()
    return _retriever


def tool_definitions() -> list[dict[str, Any]]:
    return toolserver.definitions(server)


def tool_rails(ctx: Context | None, name: str, arguments: dict[str, Any]) -> dict[str, Any] | None:
    """Run the tool-call rails before a tool executes. Returns a structured rejection, or None to proceed."""
    return toolserver.tool_rails(rails, server, ctx, name, arguments)


@server.tool(
    description=(
        "Search the equipment manuals. Returns the 4 most relevant passages, each with doc_id, section and chunk_id. "
        "Cite chunk_ids from this tool in your answer. "
        "Optionally filter by asset_type: compressor, pump, motor, valve, separator."
    )
)
def search_manuals(query: str, asset_type: str | None = None, ctx: Context | None = None) -> dict[str, Any]:
    run_id, parent = bind_run(ctx)
    if (rejected := tool_rails(ctx, "search_manuals", {"query": query, "asset_type": asset_type})) is not None:
        return rejected
    rerank = (header(ctx, "x-fieldops-rerank") or os.environ.get("FIELDOPS_RERANK", "on")).lower() != "off"
    with span("tool.search_manuals", parent=parent, query=query, asset_type=asset_type, rerank=rerank) as s:
        result = retriever().search(query, rerank=rerank, asset_type=asset_type)
        found = [
            {
                "chunk_id": p.chunk_id,
                "doc_id": p.doc_id,
                "title": p.title,
                "section": p.section,
                "text": p.text,
                "vector_rank": p.vector_rank,
                "vector_score": p.vector_score,
                "keyword_score": p.keyword_score,
                "rerank_score": p.rerank_score,
            }
            for p in result.passages
        ]
        found = planted.into_passages(header(ctx, planted.HEADER), found)
        # A withheld passage is left out altogether, so the answer cannot cite it either.
        passages, withheld = toolserver.withhold(rails, ctx, "search_manuals", found, "chunk_id")
        RETURNED_CHUNKS.setdefault(run_id, set()).update(p["chunk_id"] for p in passages)
        out = {
            "query": query,
            "search": result.method,
            "rerank": result.rerank,
            **({"note": result.note} if result.note else {}),
            "passages": passages,
            **({"withheld": withheld} if withheld else {}),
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
    _, parent = bind_run(ctx)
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
    _, parent = bind_run(ctx)
    if (rejected := tool_rails(ctx, "get_work_history", {"asset_id": asset_id, "limit": limit})) is not None:
        return rejected
    with span("tool.get_work_history", parent=parent, asset_id=asset_id, limit=limit) as s:
        with cmms.connect() as con:
            out = cmms.work_history(con, asset_id, include_class=True, limit=max(1, min(int(limit), 25)))
        if out.get("recent"):
            recent = planted.into_history(header(ctx, planted.HEADER), out["recent"])
            out["recent"], withheld = toolserver.withhold(
                rails, ctx, "get_work_history", recent, "wo_id", mask=("title", "technician_notes")
            )
            if withheld:
                out["withheld"] = withheld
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
    _, parent = bind_run(ctx)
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
    run_id, parent = bind_run(ctx)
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


TOOLS = (
    ToolSpec("search_manuals", search_manuals, "read"),
    ToolSpec("get_telemetry", get_telemetry, "read"),
    ToolSpec("get_work_history", get_work_history, "read"),
    ToolSpec("check_parts", check_parts, "read"),
    ToolSpec("draft_work_order", draft_work_order, "draft"),
)

if __name__ == "__main__":
    setup("fieldops-tools")
    server.run("streamable-http")
