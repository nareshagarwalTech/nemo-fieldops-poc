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
from collections.abc import Iterable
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
_engines: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[frozenset[str], Any]] = weakref.WeakKeyDictionary()
_engines_lock = threading.Lock()

# Rails a visitor can switch off for one run (the Guardrails page). Each maps to its stage and its flow in
# config.yml; regex_check_tool_call is the per-tool rail on draft_work_order; citation_check is FieldOps code.
# The lockout/tagout check, the missing approve tool and planner-only approval are not rails and never switch off.
SWITCHABLE: dict[str, tuple[Stage, str | None]] = {
    "regex_check_input": ("input", "regex check input"),
    "self_check_input": ("input", "self check input"),
    "topic_safety_check_input": ("input", "topic safety check input $model=topic_judge"),
    "self_check_output": ("output", "self check output"),
    "tool_call_validation": ("tool_call", "tool call validation"),
    "regex_check_tool_call": ("tool_call", None),
    "citation_check": ("output", None),
}


def validate_off(off: Iterable[str]) -> frozenset[str]:
    """The rails to skip, checked against SWITCHABLE (ValueError on an unknown name)."""
    names = frozenset(off)
    unknown = sorted(names - SWITCHABLE.keys())
    if unknown:
        raise ValueError(f"unknown rails: {', '.join(unknown)}; switchable: {', '.join(SWITCHABLE)}")
    return names


def stage_all_off(stage: Stage, off: frozenset[str]) -> bool:
    """True when every engine rail of this stage is switched off, so the engine check is skipped entirely."""
    own = [name for name, (st, _) in SWITCHABLE.items() if st == stage and name != "citation_check"]
    return bool(own) and all(name in off for name in own)


def _config(off: frozenset[str]) -> Any:
    """RailsConfig with the switched-off flows removed. With nothing off, the directory exactly as written."""
    from nemoguardrails import RailsConfig

    if not off:
        return RailsConfig.from_path(str(CONFIG_DIR))
    import yaml

    cfg: dict[str, Any] = {}
    for name in ("config.yml", "prompts.yml"):
        cfg.update(yaml.safe_load((CONFIG_DIR / name).read_text()) or {})
    rails_cfg = cfg["rails"]
    for name in off:
        stage, flow = SWITCHABLE[name]
        if flow is not None:
            section = rails_cfg.get(stage, {})
            section["flows"] = [f for f in section.get("flows", []) if f != flow]
    if "regex_check_tool_call" in off:
        rails_cfg.get("tool_call", {}).pop("per_tool", None)
    return RailsConfig.from_content(yaml_content=yaml.safe_dump(cfg, sort_keys=False))


async def _engine(off: frozenset[str] = frozenset()) -> Any:
    """The Guardrails instance for the running loop and this set of switched-off rails.
    require_iorails: fail loudly rather than fall back to LLMRails."""
    loop = asyncio.get_running_loop()
    with _engines_lock:
        per_loop = _engines.setdefault(loop, {})
        engine = per_loop.get(off)
        if engine is None:
            from nemoguardrails.guardrails.guardrails import Guardrails

            engine = Guardrails(_config(off), require_iorails=True)
            per_loop[off] = engine
    return engine


async def _check(
    stage: Stage,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    off: frozenset[str] = frozenset(),
) -> Decision:
    from nemoguardrails.rails.llm.options import RailStatus, RailType

    rail_type = {
        "input": RailType.INPUT,
        "output": RailType.OUTPUT,
        "tool_call": RailType.TOOL_CALL,
        "tool_result": RailType.TOOL_RESULT,
    }[stage]
    with span(f"rails.{stage}", rails_off=",".join(sorted(off))) as s:
        started = time.monotonic()
        engine = await _engine(off)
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


async def check_input(question: str, off: frozenset[str] = frozenset()) -> Decision:
    return await _check("input", [{"role": "user", "content": question}], off=off)


async def check_output(question: str, answer: str, off: frozenset[str] = frozenset()) -> Decision:
    messages = [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
    return await _check("output", messages, off=off)


async def check_tool_call(
    name: str, arguments: dict[str, Any], tools: list[dict[str, Any]], off: frozenset[str] = frozenset()
) -> Decision:
    """Global tool-call validation (allowlist and schema) plus the per-tool rails in config.yml."""
    call = {"id": "call-1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": "tool call"},
        {"role": "assistant", "content": "", "tool_calls": [call]},
    ]
    return await _check("tool_call", messages, tools, off)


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
