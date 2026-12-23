"""The FieldOps agent: a Fabric (Deep Agents) runtime whose Relay ATOF records become the run's step events.

core.runner owns the run around it. The Deep Agents adapter does not stream model tokens, so `token` events carry
each model turn's text when that turn ends. Step events come from ATOF scope start/end records for tool and llm
scopes.

Each model call and tool call becomes a child span of `agent.run` (`agent.llm`, `agent.tool`) with model ID, tokens
and duration, and the W3C `traceparent` of `agent.run` goes to the MCP server in the runtime's custom headers, so the
server's `tool.*` spans (and their retrieval and SQLite children) land in the same trace. The Relay ATIF trajectory is
copied to artifacts/trajectories/<run_id>.json.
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
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from nemo_fabric import Fabric, RunRequest

from core import runner
from core.paths import ARTIFACTS
from core.rails import Decision
from core.runner import AgentResult, Event, RunPlan, RunState, make_event
from core.tracing import redact, set_attributes, span, tracer
from packs.fieldops.config import RunOptions, build_config
from packs.fieldops.rails import check_citations, rails

TRAJECTORIES = ARTIFACTS / "trajectories"

CITATION = re.compile(r"\[([A-Z0-9][A-Z0-9-]+#s\d+(?:-\d+)?)\]")
WO_ID = re.compile(r"\bWO-\d{5}\b")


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
            make_event(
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
            make_event(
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
            make_event(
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
            events.append(make_event("token", run_id, text=text))
    if step_span is not None:
        step_span.end()
    return events


def _span_id(s: Any) -> str | None:
    if s is None:
        return None
    ctx = s.get_span_context()
    return format(ctx.span_id, "016x") if ctx.is_valid else None


class FabricSession:
    """One Fabric runtime for one run: a runtime per run lets the per-run MCP headers reach the tool server."""

    def __init__(self, options: RunOptions) -> None:
        self.options = options
        self.run_id = ""
        self.runtime: Any = None
        self.stream: Any = None
        self.steps: dict[str, dict[str, Any]] = {}

    async def events(self, state: RunState) -> AsyncIterator[Event]:
        self.run_id = state.run_id
        os.environ.setdefault("VIRTUAL_ENV", sys.prefix)  # the adapter host needs the project venv (STACK_NOTES)
        headers = {**self.options.extra_headers, **state.trace_headers}
        config = build_config(state.run_id, dataclasses.replace(self.options, extra_headers=headers))
        with span("fabric.start_runtime"):
            self.runtime = await Fabric().start_runtime(config, base_dir=ARTIFACTS, streaming=True)
        state.root.set_attribute("fieldops.runtime_id", self.runtime.runtime_id)
        self.stream = self.runtime.invoke_stream(
            request=RunRequest(input=state.question, context={"run_id": state.run_id})
        )
        llm_seen = [0]
        async for rec in self.stream:
            for ev in _map_record(
                rec, state.run_id, self.steps, state.tools_called, state.tool_outputs, state.root_ctx, llm_seen
            ):
                yield ev

    async def result(self) -> AgentResult:
        data = (await self.stream.result()).to_mapping()
        return AgentResult(_final_text(data), str(data.get("status", "")), data.get("usage"))

    async def aclose(self) -> None:
        for open_step in self.steps.values():  # a failed run can leave steps open
            open_step["span"].end()
        # A stalled invocation can also stall its cleanup: bound it so the caller always gets control back.
        if self.stream is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.stream.aclose(), runner.CLEANUP_TIMEOUT_SECONDS)
        if self.runtime is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.runtime.stop(), runner.CLEANUP_TIMEOUT_SECONDS)
            store_trajectory(self.runtime.runtime_id, self.run_id)


def _final_fields(text: str, state: RunState) -> dict[str, Any]:
    drafted = [o for o in state.tool_outputs if o.get("tool") == "draft_work_order"]
    last_draft = drafted[-1]["output"] if drafted else None
    return {
        "citations": sorted(set(CITATION.findall(text))),
        "work_order": last_draft if isinstance(last_draft, dict) else None,
        "work_order_ids": sorted(set(WO_ID.findall(text))),
    }


def _citations(text: str, state: RunState) -> tuple[str, Decision]:
    returned = {
        p["chunk_id"]
        for o in state.tool_outputs
        if o.get("tool") == "search_manuals" and isinstance(o.get("output"), dict)
        for p in o["output"].get("passages", [])
    }
    return "citation_check", check_citations(text, returned)


def run_agent(question: str, options: RunOptions, run_id: str | None = None) -> AsyncIterator[Event]:
    """The events of one FieldOps run (docs/EVENTS.md)."""
    plan = RunPlan(
        rails=rails,
        session=lambda: FabricSession(options),
        options={
            "rerank": options.rerank,
            "guardrails": options.guardrails,
            "rails_off": sorted(options.rails_off),
            "model": options.model,
            "endpoint": options.endpoint,
        },
        guardrails=options.guardrails,
        rails_off=options.rails_off,
        app_written=options.app_written,
        evidence_check=(lambda text, state: None) if "citation_check" in options.rails_off else _citations,
        final_fields=_final_fields,
        span_attributes={"rerank": options.rerank, "model": options.model},
    )
    return runner.run(question, plan, run_id)
