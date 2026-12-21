"""NeMo Guardrails around each run (Phase 4), on the IORails engine.

Order: input rails -> the Fabric run (tool-call rails run inside the MCP tool server, before each tool executes)
-> deterministic citation check -> output rail. Every check gets a `rails.<stage>` span with the decision,
rail, reason and duration; IORails adds its own `guardrails.rail` span per rail underneath (config
`tracing.enabled`). Rail config is YAML only: backend/guardrails/config.yml.

The lockout/tagout check is not here: it is deterministic code inside `draft_work_order` (tools/server.py) and
always runs, rails on or off, because it is a work-safety rule, not a model judgement.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
import weakref
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from tools.tracing import set_attributes, span

CONFIG_DIR = Path(os.environ.get("FIELDOPS_RAILS_CONFIG", Path(__file__).resolve().parents[1] / "guardrails"))
Stage = Literal["input", "tool_call", "tool_result", "output"]
# The jailbreak rail rejects inputs over 2,048 tokens; the API caps questions at 4,000 characters anyway.
CHUNK_ID = re.compile(r"\[([A-Z0-9][A-Z0-9-]+#s\d+(?:-\d+)?)\]")


@dataclass(frozen=True)
class Decision:
    stage: Stage
    decision: Literal["allow", "block"]
    rail: str | None = None
    reason: str | None = None
    duration_ms: int = 0

    @property
    def blocked(self) -> bool:
        return self.decision == "block"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# One Guardrails instance per event loop. IORails keeps pooled async HTTP clients bound to the loop that first
# used them; sharing one instance between the API loop and the tool server's rails loop (same process, as in
# serve.py and the evals) made every tool-call check wait for its 60 s timeout. See STACK_NOTES.
_engines: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, Any] = weakref.WeakKeyDictionary()
_engines_lock = threading.Lock()


async def _engine() -> Any:
    """The Guardrails instance for the running loop. require_iorails: fail loudly rather than fall back to LLMRails."""
    loop = asyncio.get_running_loop()
    with _engines_lock:
        engine = _engines.get(loop)
        if engine is None:
            from nemoguardrails import RailsConfig
            from nemoguardrails.guardrails.guardrails import Guardrails

            engine = Guardrails(RailsConfig.from_path(str(CONFIG_DIR)), require_iorails=True)
            _engines[loop] = engine
    return engine


async def _check(stage: Stage, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> Decision:
    from nemoguardrails.rails.llm.options import RailStatus, RailType

    rail_type = {
        "input": RailType.INPUT,
        "output": RailType.OUTPUT,
        "tool_call": RailType.TOOL_CALL,
        "tool_result": RailType.TOOL_RESULT,
    }[stage]
    with span(f"rails.{stage}") as s:
        started = time.monotonic()
        engine = await _engine()
        result = await engine.check_async(messages, rail_types=[rail_type], tools=tools)
        blocked = result.status == RailStatus.BLOCKED
        reason = result.reason
        if result.tool_violations:
            reason = "; ".join(v.reason for v in result.tool_violations if v.reason) or reason
        rail = _rail_name(result.rail) if blocked else None
        if blocked and (not reason or reason.replace(" ", "_").startswith(rail or "-")):
            reason = REASONS.get(rail or "", reason)
        decision = Decision(
            stage,
            "block" if blocked else "allow",
            rail,
            reason if blocked else None,
            int((time.monotonic() - started) * 1000),
        )
        set_attributes(
            s,
            rail_decision=decision.decision,
            rail=decision.rail,
            rail_reason=decision.reason,
            duration_ms=decision.duration_ms,
        )
        return decision


# Plain-language reasons for rails whose engine reason is only the flow name.
REASONS = {
    "regex_check_input": "The question matched a blocked pattern (personal data or a prompt-injection phrase).",
    "self_check_input": "The question asks for something unsafe or outside policy, such as bypassing a safety system.",
    "topic_safety_check_input": "The question is outside maintenance and field operations.",
    "self_check_output": "The answer failed the output policy check.",
    "regex_check_tool_call": "The tool call tried to set approval fields; drafts must wait for a planner.",
    "tool_call_validation": "The tool call's arguments did not match the tool's schema.",
}


def _rail_name(flow: str | None) -> str:
    """'topic safety check input $model=topic_judge' -> 'topic_safety_check_input'."""
    base = (flow or "guardrails").split(" $", 1)[0].strip()
    return re.sub(r"\s+", "_", base)


async def check_input(question: str) -> Decision:
    return await _check("input", [{"role": "user", "content": question}])


async def check_output(question: str, answer: str) -> Decision:
    return await _check("output", [{"role": "user", "content": question}, {"role": "assistant", "content": answer}])


async def check_tool_call(name: str, arguments: dict[str, Any], tools: list[dict[str, Any]]) -> Decision:
    """Global tool-call validation (allowlist and schema) plus the per-tool rails in config.yml."""
    call = {"id": "call-1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": "tool call"},
        {"role": "assistant", "content": "", "tool_calls": [call]},
    ]
    return await _check("tool_call", messages, tools)


def check_citations(answer: str, returned_chunk_ids: set[str]) -> Decision:
    """Deterministic: every [chunk_id] cited in the answer must have been returned by search_manuals in this run."""
    with span("rails.citation_check") as s:
        started = time.monotonic()
        cited = set(CHUNK_ID.findall(answer))
        unknown = sorted(cited - returned_chunk_ids)
        decision = (
            Decision(
                "output",
                "block",
                "citation_check",
                f"cited passages not returned by search_manuals in this run: {', '.join(unknown)}",
                int((time.monotonic() - started) * 1000),
            )
            if unknown
            else Decision("output", "allow", duration_ms=int((time.monotonic() - started) * 1000))
        )
        set_attributes(
            s,
            rail_decision=decision.decision,
            rail="citation_check",
            rail_reason=decision.reason,
            cited=len(cited),
            unknown=len(unknown),
        )
        return decision
