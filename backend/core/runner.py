"""One run, for any domain: input rails, the agent, the pack's evidence checks, output rail, final event.

This module owns what every run shares: the event order, heartbeats, the time budget, bounded cleanup, rail events
and the `agent.run` span. A pack supplies an AgentSession (how its agent runs: Fabric for FieldOps, LangGraph for
the Exception Desk) and a RunPlan (its rails, evidence check and final fields).

Event order: run_started, skipped rails, input rails, the agent's own events, evidence check, output rail, then one
of final_answer, blocked or error. An agent that pauses for a person ends its stream with awaiting_approval instead.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import time
import uuid
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from opentelemetry import trace

from core.rails import APP_WRITTEN_REASON, Decision, Rails
from core.tracing import current_trace_id, inject_headers, run_id_var, set_attributes, span

HEARTBEAT_SECONDS = 10.0
# An agent call can stall with no error (seen twice when three Fabric runtimes cold-started at once; STACK_NOTES).
# A run that exceeds this ends with an `error` event instead of holding the stream open forever.
RUN_TIMEOUT_SECONDS = float(os.environ.get("FIELDOPS_RUN_TIMEOUT_S", "300"))
CLEANUP_TIMEOUT_SECONDS = 15.0

Event = dict[str, Any]


class RunTimeoutError(RuntimeError):
    """The agent run exceeded FIELDOPS_RUN_TIMEOUT_S."""


def new_run_id() -> str:
    return f"run-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:6]}"


def make_event(event_type: str, run_id: str, **data: Any) -> Event:
    return {"type": event_type, "run_id": run_id, "trace_id": current_trace_id(), "ts": time.time(), **data}


@dataclass
class AgentResult:
    text: str
    status: str = ""
    usage: dict[str, Any] | None = None


@dataclass
class RunState:
    """What one run has done so far. The session appends to it; the evidence check and final fields read it."""

    run_id: str
    question: str
    root: trace.Span
    root_ctx: Any
    trace_headers: dict[str, str]  # W3C context of agent.run, for calls to the tool server
    tools_called: list[str] = field(default_factory=list)
    tool_outputs: list[dict[str, Any]] = field(default_factory=list)


class AgentSession(Protocol):
    """One agent run in progress."""

    def events(self, state: RunState) -> AsyncIterator[Event]:
        """Start the agent and yield its step events until it stops."""

    async def result(self) -> AgentResult:
        """The agent's answer, once events() has finished."""

    async def aclose(self) -> None:
        """Release everything. Called once, whether or not the run succeeded."""


@dataclass(frozen=True)
class RunPlan:
    """What a pack decides about one run."""

    rails: Rails | None
    session: Callable[[], AgentSession]
    options: Mapping[str, Any]  # echoed in run_started
    guardrails: bool = True
    rails_off: frozenset[str] = frozenset()
    app_written: bool = False  # the server built the question from its own records
    # Checks the answer against what the tools returned; None when the pack has nothing to check on this run.
    evidence_check: Callable[[str, RunState], tuple[str, Decision] | None] = lambda text, state: None
    final_fields: Callable[[str, RunState], dict[str, Any]] = lambda text, state: {}
    span_attributes: Mapping[str, Any] = field(default_factory=dict)


async def run(question: str, plan: RunPlan, run_id: str | None = None) -> AsyncIterator[Event]:
    """Yield the events of one run. The last one is final_answer, blocked, error or awaiting_approval.

    Tool-call rails run in the tool server; their rejections (and the pack's always-on safety rules) stream as
    `blocked` events with `ends_run=false`, because the tool refused the action and the agent may correct its call.
    """
    run_id = run_id or new_run_id()
    run_id_var.set(run_id)
    rails, off = plan.rails, plan.rails_off
    with span("agent.run", question=question, **plan.span_attributes) as root:
        yield make_event("run_started", run_id, question=question, options=dict(plan.options))
        started = time.monotonic()
        state = RunState(run_id, question, root, trace.set_span_in_context(root), inject_headers())
        session: AgentSession | None = None
        try:
            # A pack may have an evidence check and no engine rails, so the two are asked separately.
            engine = rails if plan.guardrails else None
            if engine is not None:
                for name in sorted(off):
                    yield _skip_event(run_id, engine, name, "switched off for this run")
                if plan.app_written:
                    for name in sorted(engine.spec.app_written_skips - off):
                        yield _skip_event(run_id, engine, name, APP_WRITTEN_REASON)
                    off = off | engine.spec.app_written_skips
                if not engine.stage_all_off("input", off):
                    decision = await engine.check_input(question, off)
                    yield _rail_event(run_id, decision, "input_rails")
                    if decision.blocked:
                        yield _blocked(root, run_id, decision, started)
                        return
            session = plan.session()
            paused = False
            async for ev in _with_heartbeats(session.events(state), run_id, root, started):
                yield ev
                paused = ev["type"] == "awaiting_approval"
                rejection = _tool_rejection(ev)
                if rejection is not None:
                    rail, reason = rejection
                    yield make_event("blocked", run_id, rail=rail, reason=reason, stage="tool_call", ends_run=False)
                for w in _withheld(ev):
                    reason = f"{w['record']}: {w['reason']}"
                    yield make_event(
                        "blocked", run_id, rail=w["rail"], reason=reason, stage="tool_result", ends_run=False
                    )
            if paused:
                return
            result = await session.result()
            decision = Decision("output", "allow")
            if plan.guardrails and (checked := plan.evidence_check(result.text, state)) is not None:
                label, decision = checked
                yield _rail_event(run_id, decision, label)
            if engine is not None and not decision.blocked and not engine.stage_all_off("output", off):
                decision = await engine.check_output(question, result.text, off)
                yield _rail_event(run_id, decision, "output_rails")
            if decision.blocked:
                yield _blocked(root, run_id, decision, started)
                return
            usage = result.usage if isinstance(result.usage, dict) else None
            set_attributes(
                root,
                tools_called=",".join(state.tools_called),
                answer=result.text,
                input_tokens=(usage or {}).get("input_tokens"),
                output_tokens=(usage or {}).get("output_tokens"),
            )
            yield make_event(
                "final_answer",
                run_id,
                text=result.text,
                status=result.status,
                tools_called=state.tools_called,
                usage=usage,
                duration_ms=int((time.monotonic() - started) * 1000),
                **{"citations": [], "work_order": None, "work_order_ids": [], **plan.final_fields(result.text, state)},
            )
        except Exception as exc:  # surfaced to the client as an event, never swallowed
            root.record_exception(exc)
            yield make_event("error", run_id, message=f"{type(exc).__name__}: {exc}"[:500])
        finally:
            if session is not None:
                with contextlib.suppress(Exception):
                    await session.aclose()


async def _with_heartbeats(
    events: AsyncIterator[Event], run_id: str, root: trace.Span, started: float
) -> AsyncIterator[Event]:
    """Pass the agent's events through, add a heartbeat while it is quiet, and stop it when the budget is spent."""
    iterator = events.__aiter__()
    pending: asyncio.Future[Event] | None = None
    try:
        while True:
            pending = pending or asyncio.ensure_future(iterator.__anext__())
            done, _ = await asyncio.wait({pending}, timeout=HEARTBEAT_SECONDS)
            if not done:
                elapsed = time.monotonic() - started
                if elapsed > RUN_TIMEOUT_SECONDS:
                    root.set_attribute("fieldops.timed_out", True)
                    raise RunTimeoutError(f"no result after {int(elapsed)} s; the run was stopped")
                yield make_event("heartbeat", run_id, elapsed_ms=int(elapsed * 1000))
                continue
            try:
                ev = pending.result()
            except StopAsyncIteration:
                return
            pending = None
            yield ev
    finally:
        if pending is not None and not pending.done():
            pending.cancel()


def _skip_event(run_id: str, rails: Rails, name: str, reason: str) -> Event:
    """A rail that did not run, and why: shown in the trace so a skipped check is never silent."""
    stage = rails.spec.switchable[name][0]
    return make_event("rail_checked", run_id, stage=stage, rail=name, decision="skip", reason=reason, duration_ms=0)


def _rail_event(run_id: str, decision: Decision, label: str) -> Event:
    return make_event(
        "rail_checked",
        run_id,
        stage=decision.stage,
        rail=decision.rail or label,
        decision=decision.decision,
        reason=decision.reason,
        duration_ms=decision.duration_ms,
        evidence=list(decision.evidence) or None,
    )


def _blocked(root: trace.Span, run_id: str, decision: Decision, started: float) -> Event:
    root.set_attribute("fieldops.blocked_by", decision.rail or "")
    return make_event(
        "blocked",
        run_id,
        rail=decision.rail or "guardrails",
        reason=decision.reason or "",
        stage=decision.stage,
        ends_run=True,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


def _withheld(ev: Event) -> list[dict[str, Any]]:
    """What the tool-result rails kept from the model (core.toolserver.withhold)."""
    out = ev.get("output") if ev.get("type") == "step_finished" else None
    listed = out.get("withheld") if isinstance(out, dict) else None
    return [w for w in listed if isinstance(w, dict) and w.get("rail")] if isinstance(listed, list) else []


def _tool_rejection(ev: Event) -> tuple[str, str] | None:
    """A tool that refused an action returns {"status": "rejected", "rail": ..., "reason": ...}."""
    out = ev.get("output") if ev.get("type") == "step_finished" else None
    if isinstance(out, dict) and out.get("status") == "rejected" and out.get("rail"):
        return str(out["rail"]), str(out.get("reason", ""))
    return None
