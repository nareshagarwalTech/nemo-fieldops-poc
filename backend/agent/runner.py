"""Run the supervisor through Fabric and turn Relay ATOF records into the FieldOps event stream (docs/EVENTS.md).

The Deep Agents adapter does not stream model tokens, so `token` events carry each model turn's text when that
turn ends. Step events come from ATOF scope start/end records for tool and llm scopes.

Tracing (Phase 3): the run is one `agent.run` span under the API request. Each model call and tool call becomes a
child span (`agent.llm`, `agent.tool`) with model ID, tokens and duration, and the W3C `traceparent` of
`agent.run` goes to the MCP server in the runtime's custom headers, so the server's `tool.*` spans (and their
retrieval and SQLite children) land in the same trace. The Relay ATIF trajectory is copied to
artifacts/trajectories/<run_id>.json.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import os
import re
import shutil
import sys
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from nemo_fabric import Fabric, RunRequest
from opentelemetry import trace

from agent import rails
from agent.config import RunOptions, build_config
from core.paths import ARTIFACTS
from core.tracing import current_trace_id, inject_headers, redact, run_id_var, set_attributes, span, tracer

TRAJECTORIES = ARTIFACTS / "trajectories"

HEARTBEAT_SECONDS = 10.0
# A Fabric invocation can stall with no error (seen twice when three runtimes cold-started at once; STACK_NOTES).
# A run that exceeds this ends with an `error` event instead of holding the stream open forever.
RUN_TIMEOUT_SECONDS = float(os.environ.get("FIELDOPS_RUN_TIMEOUT_S", "300"))
CLEANUP_TIMEOUT_SECONDS = 15.0


class RunTimeoutError(RuntimeError):
    """The agent run exceeded FIELDOPS_RUN_TIMEOUT_S."""


CITATION = re.compile(r"\[([A-Z0-9][A-Z0-9-]+#s\d+(?:-\d+)?)\]")
WO_ID = re.compile(r"\bWO-\d{5}\b")

Event = dict[str, Any]


def new_run_id() -> str:
    return f"run-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:6]}"


def _event(event_type: str, run_id: str, **data: Any) -> Event:
    return {"type": event_type, "run_id": run_id, "trace_id": current_trace_id(), "ts": time.time(), **data}


def _llm_text(data: Any) -> str:
    """Pull assistant text out of an llm scope-end payload (LangChain response, as recorded by Relay)."""
    if not isinstance(data, dict):
        return ""
    resp = data.get("__nemo_relay_integrations_langchain_model_response") or data
    texts: list[str] = []
    for msg in resp.get("messages", []) if isinstance(resp, dict) else []:
        content = (msg.get("data") or msg).get("content") if isinstance(msg, dict) else None
        if isinstance(content, str):
            texts.append(content)
        elif isinstance(content, list):
            texts.extend(c.get("text", "") for c in content if isinstance(c, dict))
    return "".join(texts)


def _llm_usage(data: Any) -> dict[str, int] | None:
    """Token counts of one model call, from the LangChain response Relay recorded."""
    if not isinstance(data, dict):
        return None
    resp = data.get("__nemo_relay_integrations_langchain_model_response") or data
    for msg in resp.get("messages", []) if isinstance(resp, dict) else []:
        body = (msg.get("data") or msg) if isinstance(msg, dict) else {}
        usage = body.get("usage_metadata") or (body.get("response_metadata") or {}).get("token_usage")
        if isinstance(usage, dict):
            inp = usage.get("input_tokens", usage.get("prompt_tokens"))
            out = usage.get("output_tokens", usage.get("completion_tokens"))
            if isinstance(inp, int) and isinstance(out, int):
                return {"input_tokens": inp, "output_tokens": out, "total_tokens": inp + out}
    return None


def store_trajectory(runtime_id: str, run_id: str) -> Path | None:
    """Copy the Relay ATIF trajectory for one runtime to artifacts/trajectories/<run_id>.json."""
    files = sorted((ARTIFACTS / "relay" / runtime_id).glob("nemo-relay-atif-*.json"))
    if not files:
        return None
    TRAJECTORIES.mkdir(parents=True, exist_ok=True)
    dest = TRAJECTORIES / f"{run_id}.json"
    shutil.copyfile(files[-1], dest)
    return dest


MAX_TEXT = 6000  # characters per message shown in the UI; the full request stays in the Relay trajectory


def _clean(value: Any) -> Any:
    """Redact secrets from any JSON-able value before it leaves the process as an event."""
    try:
        return json.loads(redact(json.dumps(value, default=str)))
    except (TypeError, ValueError):
        return redact(str(value))


def _messages(data: Any) -> list[dict[str, Any]]:
    """The message list of a LangChain request or response as Relay records it (shape seen in the ATIF)."""
    if not isinstance(data, dict):
        return []
    if isinstance(data.get("messages"), list):
        return [m for m in data["messages"] if isinstance(m, dict)]
    for v in data.values():
        if isinstance(v, dict) and isinstance(v.get("messages"), list):
            return [m for m in v["messages"] if isinstance(m, dict)]
    return []


def _msg_view(msg: dict[str, Any]) -> dict[str, Any]:
    data = msg.get("data")
    body: dict[str, Any] = data if isinstance(data, dict) else msg
    content = body.get("content")
    if isinstance(content, list):
        content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
    text = content if isinstance(content, str) else json.dumps(content, default=str)
    view: dict[str, Any] = {"role": body.get("type") or msg.get("type") or body.get("role") or "message"}
    if body.get("name") and view["role"] == "tool":
        view["tool"] = body["name"]
    view["content"] = text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + f"… [{len(text) - MAX_TEXT} more characters]"
    calls = [
        {"name": c.get("name"), "args": c.get("args")} for c in body.get("tool_calls") or [] if isinstance(c, dict)
    ]
    if calls:
        view["tool_calls"] = calls
    return view


def _llm_input(data: Any, seen: list[int]) -> dict[str, Any] | None:
    """What this model call was sent: the messages added since the previous call, plus the tools it may call."""
    msgs = _messages(data)
    if not msgs:
        return None
    new = msgs[seen[0] :] if seen[0] < len(msgs) else msgs[-1:]
    seen[0] = len(msgs)
    tools = data.get("tools") if isinstance(data, dict) else None
    names = [(t.get("function") or t).get("name") for t in tools or [] if isinstance(t, dict)]
    view: dict[str, Any] = {"message_count": len(msgs), "new_messages": [_msg_view(m) for m in new]}
    if any(names):
        view["tools_offered"] = [n for n in names if n]
    return _clean(view)


def _llm_output(data: Any) -> dict[str, Any] | None:
    msgs = _messages(data)
    if not msgs:
        return None
    view = _msg_view(msgs[-1])
    return _clean({"text": view.get("content", ""), "tool_calls": view.get("tool_calls", [])})


def _tool_output(data: Any) -> Any:
    if isinstance(data, dict) and isinstance(data.get("content"), list):
        text = "".join(c.get("text", "") for c in data["content"] if isinstance(c, dict))
        try:
            return json.loads(text)
        except ValueError:
            return text
    return data


def _final_text(data: dict[str, Any]) -> str:
    """Last non-empty AI message in RunResult.to_mapping()["output"]["messages"] (shape confirmed in the spike)."""
    output = data.get("output") or {}
    messages = output.get("messages", []) if isinstance(output, dict) else []
    content = next((m.get("content") for m in reversed(messages) if m.get("role") == "ai" and m.get("content")), "")
    if isinstance(content, list):
        return "".join(c.get("text", "") for c in content if isinstance(c, dict))
    return str(content or "")


async def run_agent(question: str, options: RunOptions, run_id: str | None = None) -> AsyncIterator[Event]:
    """Yield FieldOps events for one run. The final event is `final_answer`, `blocked` or `error`.

    With options.guardrails: input rails before the run, the citation check and output rail after it. Tool-call
    rails run in the tool server; their rejections (and the always-on loto_check) stream as `blocked` events
    with `ends_run=false`, because the tool refused the action and the agent may correct its call.
    """
    run_id = run_id or new_run_id()
    run_id_var.set(run_id)
    os.environ.setdefault("VIRTUAL_ENV", sys.prefix)  # the adapter host needs the project venv (STACK_NOTES)
    with span("agent.run", question=question, rerank=options.rerank, model=options.model) as root:
        yield _event(
            "run_started",
            run_id,
            question=question,
            options={
                "rerank": options.rerank,
                "guardrails": options.guardrails,
                "rails_off": sorted(options.rails_off),
                "model": options.model,
                "endpoint": options.endpoint,
            },
        )
        started = time.monotonic()
        steps: dict[str, dict[str, Any]] = {}
        tools_called: list[str] = []
        tool_outputs: list[dict[str, Any]] = []
        llm_seen = [0]
        runtime = None
        stream = None
        root_ctx = trace.set_span_in_context(root)
        traced = dataclasses.replace(options, extra_headers={**options.extra_headers, **inject_headers()})
        try:
            off = options.rails_off
            if options.guardrails:
                for name in sorted(off):
                    yield _skip_event(run_id, name)
                if options.app_written:
                    for name in sorted(rails.APP_WRITTEN_SKIPS - off):
                        yield _skip_event(run_id, name, rails.APP_WRITTEN_REASON)
                    off = off | rails.APP_WRITTEN_SKIPS
            if options.guardrails and not rails.stage_all_off("input", off):
                decision = await rails.check_input(question, off)
                yield _rail_event(run_id, decision, "input_rails")
                if decision.blocked:
                    root.set_attribute("fieldops.blocked_by", decision.rail or "")
                    yield _blocked(run_id, decision, started)
                    return
            with span("fabric.start_runtime"):
                runtime = await Fabric().start_runtime(build_config(run_id, traced), base_dir=ARTIFACTS, streaming=True)
            root.set_attribute("fieldops.runtime_id", runtime.runtime_id)
            stream = runtime.invoke_stream(request=RunRequest(input=question, context={"run_id": run_id}))
            iterator = stream.__aiter__()
            pending: asyncio.Task[dict[str, Any]] | None = None
            while True:
                pending = pending or asyncio.ensure_future(iterator.__anext__())
                done, _ = await asyncio.wait({pending}, timeout=HEARTBEAT_SECONDS)
                if not done:
                    elapsed = time.monotonic() - started
                    if elapsed > RUN_TIMEOUT_SECONDS:
                        pending.cancel()
                        root.set_attribute("fieldops.timed_out", True)
                        raise RunTimeoutError(f"no result after {int(elapsed)} s; the run was stopped")
                    yield _event("heartbeat", run_id, elapsed_ms=int(elapsed * 1000))
                    continue
                try:
                    rec = pending.result()
                except StopAsyncIteration:
                    break
                pending = None
                for ev in _map_record(rec, run_id, steps, tools_called, tool_outputs, root_ctx, llm_seen):
                    yield ev
                    rejection = _tool_rejection(ev)
                    if rejection is not None:
                        yield _event(
                            "blocked", run_id, rail=rejection[0], reason=rejection[1], stage="tool_call", ends_run=False
                        )
            result = (await stream.result()).to_mapping()
            text = _final_text(result)
            if options.guardrails:
                returned = {
                    p["chunk_id"]
                    for o in tool_outputs
                    if o.get("tool") == "search_manuals" and isinstance(o.get("output"), dict)
                    for p in o["output"].get("passages", [])
                }
                decision = rails.Decision("output", "allow")
                if "citation_check" not in off:
                    decision = rails.check_citations(text, returned)
                    yield _rail_event(run_id, decision, "citation_check")
                if not decision.blocked and not rails.stage_all_off("output", off):
                    decision = await rails.check_output(question, text, off)
                    yield _rail_event(run_id, decision, "output_rails")
                if decision.blocked:
                    root.set_attribute("fieldops.blocked_by", decision.rail or "")
                    yield _blocked(run_id, decision, started)
                    return
            usage = result.get("usage")
            drafted = [o for o in tool_outputs if o.get("tool") == "draft_work_order"]
            last_draft = drafted[-1]["output"] if drafted else None
            set_attributes(
                root,
                tools_called=",".join(tools_called),
                answer=text,
                input_tokens=(usage or {}).get("input_tokens"),
                output_tokens=(usage or {}).get("output_tokens"),
            )
            yield _event(
                "final_answer",
                run_id,
                text=text,
                status=str(result.get("status", "")),
                citations=sorted(set(CITATION.findall(text))),
                tools_called=tools_called,
                work_order=last_draft if isinstance(last_draft, dict) else None,
                work_order_ids=sorted(set(WO_ID.findall(text))),
                usage=usage if isinstance(usage, dict) else None,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:  # surfaced to the client as an event, never swallowed
            root.record_exception(exc)
            yield _event("error", run_id, message=f"{type(exc).__name__}: {exc}"[:500])
        finally:
            for open_step in steps.values():  # a failed run can leave steps open
                open_step["span"].end()
            # A stalled invocation can also stall its cleanup: bound it so the caller always gets control back.
            if stream is not None:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(stream.aclose(), CLEANUP_TIMEOUT_SECONDS)
            if runtime is not None:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(runtime.stop(), CLEANUP_TIMEOUT_SECONDS)
                store_trajectory(runtime.runtime_id, run_id)


def _skip_event(run_id: str, name: str, reason: str = "switched off for this run") -> Event:
    """A rail that did not run, and why: shown in the trace so a skipped check is never silent."""
    stage = rails.SWITCHABLE[name][0]
    return _event(
        "rail_checked",
        run_id,
        stage=stage,
        rail=name,
        decision="skip",
        reason=reason,
        duration_ms=0,
    )


def _rail_event(run_id: str, decision: rails.Decision, label: str) -> Event:
    return _event(
        "rail_checked",
        run_id,
        stage=decision.stage,
        rail=decision.rail or label,
        decision=decision.decision,
        reason=decision.reason,
        duration_ms=decision.duration_ms,
        evidence=list(decision.evidence) or None,
    )


def _blocked(run_id: str, decision: rails.Decision, started: float) -> Event:
    return _event(
        "blocked",
        run_id,
        rail=decision.rail or "guardrails",
        reason=decision.reason or "",
        stage=decision.stage,
        ends_run=True,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


def _tool_rejection(ev: Event) -> tuple[str, str] | None:
    """A tool that refused an action returns {"status": "rejected", "rail": ..., "reason": ...}."""
    out = ev.get("output") if ev.get("type") == "step_finished" else None
    if isinstance(out, dict) and out.get("status") == "rejected" and out.get("rail"):
        return str(out["rail"]), str(out.get("reason", ""))
    return None


def _map_record(
    rec: dict[str, Any],
    run_id: str,
    steps: dict[str, dict[str, Any]],
    tools_called: list[str],
    tool_outputs: list[dict[str, Any]],
    parent: Any = None,
    llm_seen: list[int] | None = None,
) -> list[Event]:
    if rec.get("kind") != "scope" or rec.get("category") not in ("tool", "llm"):
        return []
    kind, name, uid = rec["category"], rec.get("name", ""), rec.get("uuid", "")
    if rec.get("scope_category") == "start":
        new_span = tracer.start_span(f"agent.{kind}", context=parent)
        set_attributes(
            new_span,
            run_id=run_id,
            step_kind=kind,
            name=name,
            model=name if kind == "llm" else None,
            input=rec.get("data") if kind == "tool" else None,
        )
        steps[uid] = {"t": time.monotonic(), "name": name, "kind": kind, "span": new_span}
        tool_input = (
            rec.get("data")
            if kind == "tool"
            else _llm_input(rec.get("data"), llm_seen if llm_seen is not None else [0])
        )
        return [
            _event(
                "step_started", run_id, step_id=uid, kind=kind, name=name, input=tool_input, span_id=_span_id(new_span)
            )
        ]
    started = steps.pop(uid, None) or next(
        (steps.pop(k) for k, v in list(steps.items()) if v["name"] == name and v["kind"] == kind), None
    )
    duration = int((time.monotonic() - started["t"]) * 1000) if started else None
    step_span = started["span"] if started else None
    events: list[Event] = []
    if kind == "tool":
        output = _tool_output(rec.get("data"))
        tools_called.append(name)
        tool_outputs.append({"tool": name, "output": output})
        is_error = bool(isinstance(rec.get("data"), dict) and rec["data"].get("is_error"))
        if step_span is not None:
            set_attributes(
                step_span, is_error=is_error, result_size=len(json.dumps(output, default=str)), output=output
            )
        events.append(
            _event(
                "step_finished",
                run_id,
                step_id=uid,
                kind=kind,
                name=name,
                output=output,
                duration_ms=duration,
                is_error=is_error,
                span_id=_span_id(step_span),
            )
        )
    else:
        text = _llm_text(rec.get("data"))
        usage = _llm_usage(rec.get("data"))
        if step_span is not None:
            set_attributes(step_span, output=text, **(usage or {}))
        events.append(
            _event(
                "step_finished",
                run_id,
                step_id=uid,
                kind=kind,
                name=name,
                duration_ms=duration,
                is_error=False,
                output=_llm_output(rec.get("data")),
                tokens=usage,
                span_id=_span_id(step_span),
            )
        )
        if text:
            events.append(_event("token", run_id, text=text))
    if step_span is not None:
        step_span.end()
    return events


def _span_id(s: Any) -> str | None:
    if s is None:
        return None
    ctx = s.get_span_context()
    return format(ctx.span_id, "016x") if ctx.is_valid else None
