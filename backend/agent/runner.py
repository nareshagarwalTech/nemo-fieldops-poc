"""Run the supervisor through Fabric and turn Relay ATOF records into the FieldOps event stream (docs/EVENTS.md).

The Deep Agents adapter does not stream model tokens, so `token` events carry each model turn's text when that
turn ends. Step events come from ATOF scope start/end records for tool and llm scopes.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from nemo_fabric import Fabric, RunRequest

from agent.config import ARTIFACTS, RunOptions, build_config
from tools.tracing import current_trace_id, run_id_var, span

HEARTBEAT_SECONDS = 10.0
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
    """Yield FieldOps events for one run. The final event is `final_answer` or `error`."""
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
                "model": options.model,
                "endpoint": options.endpoint,
            },
        )
        started = time.monotonic()
        steps: dict[str, dict[str, Any]] = {}
        tools_called: list[str] = []
        tool_outputs: list[dict[str, Any]] = []
        runtime = None
        stream = None
        try:
            with span("fabric.start_runtime"):
                runtime = await Fabric().start_runtime(
                    build_config(run_id, options), base_dir=ARTIFACTS, streaming=True
                )
            stream = runtime.invoke_stream(request=RunRequest(input=question, context={"run_id": run_id}))
            iterator = stream.__aiter__()
            pending: asyncio.Task[dict[str, Any]] | None = None
            while True:
                pending = pending or asyncio.ensure_future(iterator.__anext__())
                done, _ = await asyncio.wait({pending}, timeout=HEARTBEAT_SECONDS)
                if not done:
                    yield _event("heartbeat", run_id, elapsed_ms=int((time.monotonic() - started) * 1000))
                    continue
                try:
                    rec = pending.result()
                except StopAsyncIteration:
                    break
                pending = None
                for ev in _map_record(rec, run_id, steps, tools_called, tool_outputs):
                    yield ev
            result = (await stream.result()).to_mapping()
            text = _final_text(result)
            usage = result.get("usage")
            drafted = [o for o in tool_outputs if o.get("tool") == "draft_work_order"]
            last_draft = drafted[-1]["output"] if drafted else None
            root.set_attribute("fieldops.tools_called", ",".join(tools_called))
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
            if stream is not None:
                await stream.aclose()
            if runtime is not None:
                await runtime.stop()


def _map_record(
    rec: dict[str, Any],
    run_id: str,
    steps: dict[str, dict[str, Any]],
    tools_called: list[str],
    tool_outputs: list[dict[str, Any]],
) -> list[Event]:
    if rec.get("kind") != "scope" or rec.get("category") not in ("tool", "llm"):
        return []
    kind, name, uid = rec["category"], rec.get("name", ""), rec.get("uuid", "")
    if rec.get("scope_category") == "start":
        steps[uid] = {"t": time.monotonic(), "name": name, "kind": kind}
        tool_input = rec.get("data") if kind == "tool" else None
        return [_event("step_started", run_id, step_id=uid, kind=kind, name=name, input=tool_input)]
    started = steps.pop(uid, None) or next(
        (steps.pop(k) for k, v in list(steps.items()) if v["name"] == name and v["kind"] == kind), None
    )
    duration = int((time.monotonic() - started["t"]) * 1000) if started else None
    events: list[Event] = []
    if kind == "tool":
        output = _tool_output(rec.get("data"))
        tools_called.append(name)
        tool_outputs.append({"tool": name, "output": output})
        is_error = bool(isinstance(rec.get("data"), dict) and rec["data"].get("is_error"))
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
            )
        )
    else:
        text = _llm_text(rec.get("data"))
        events.append(
            _event("step_finished", run_id, step_id=uid, kind=kind, name=name, duration_ms=duration, is_error=False)
        )
        if text:
            events.append(_event("token", run_id, text=text))
    return events
