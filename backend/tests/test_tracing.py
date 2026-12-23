"""Phase 3: one request -> one trace with API, agent, tool and retrieval spans; no secret in spans or logs;
GET /api/runs/{id} returns the steps the stream sent. Fabric is replaced by a fake runtime that replays ATOF records
and makes the MCP hop in-process with the headers the real runtime would send."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

FAKE_KEY = "nvapi-TESTKEY0123456789abcdefSECRET"


class _Req:
    def __init__(self, headers: dict[str, str]) -> None:
        self.headers = headers


class _ReqCtx:
    def __init__(self, headers: dict[str, str]) -> None:
        self.request = _Req(headers)


class FakeCtx:
    """Stands in for FastMCP's Context: only request headers are read."""

    def __init__(self, headers: dict[str, str]) -> None:
        self.request_context = _ReqCtx(headers)


def _rec(category: str, name: str, uid: str, phase: str, data: Any = None) -> dict[str, Any]:
    return {"kind": "scope", "category": category, "name": name, "uuid": uid, "scope_category": phase, "data": data}


class FakeStream:
    def __init__(self, headers: dict[str, str]) -> None:
        self.headers = headers

    def __aiter__(self) -> AsyncIterator[dict[str, Any]]:
        return self._gen()

    async def _gen(self) -> AsyncIterator[dict[str, Any]]:
        from packs.fieldops import tools as server

        yield _rec("llm", "nvidia/model", "l1", "start")
        usage = {"input_tokens": 120, "output_tokens": 30, "total_tokens": 150}
        yield _rec(
            "llm",
            "nvidia/model",
            "l1",
            "end",
            {
                "__nemo_relay_integrations_langchain_model_response": {
                    "messages": [{"data": {"content": "", "usage_metadata": usage}}]
                }
            },
        )
        args = {"query": "CX-400 bearing wear inspection"}
        yield _rec("tool", "search_manuals", "t1", "start", args)
        out = server.search_manuals(args["query"], ctx=FakeCtx(self.headers))  # the MCP hop
        yield _rec(
            "tool",
            "search_manuals",
            "t1",
            "end",
            {"content": [{"type": "text", "text": json.dumps(out)}], "is_error": False},
        )
        yield _rec("tool", "get_telemetry", "t2", "start", {"asset_id": "C-104"})
        tel = server.get_telemetry("C-104", ctx=FakeCtx(self.headers))
        yield _rec("tool", "get_telemetry", "t2", "end", {"content": [{"type": "text", "text": json.dumps(tel)}]})
        yield _rec("llm", "nvidia/model", "l2", "start")
        yield _rec(
            "llm",
            "nvidia/model",
            "l2",
            "end",
            {
                "__nemo_relay_integrations_langchain_model_response": {
                    "messages": [{"data": {"content": f"Bearing wear [MAN-CX400-BRG#s4]. key={FAKE_KEY}"}}]
                }
            },
        )

    async def result(self) -> Any:
        class R:
            def to_mapping(self) -> dict[str, Any]:
                return {
                    "status": "succeeded",
                    "usage": {"input_tokens": 120, "output_tokens": 30},
                    "output": {"messages": [{"role": "ai", "content": "Bearing wear [MAN-CX400-BRG#s4]."}]},
                }

        return R()

    async def aclose(self) -> None:
        return None


class FakeRuntime:
    runtime_id = "runtime-test"

    def __init__(self, config: Any) -> None:
        self.headers = dict(config.mcp.servers["fieldops"].custom_headers)

    def invoke_stream(self, request: Any) -> FakeStream:
        return FakeStream(self.headers)

    async def stop(self) -> None:
        return None


class FakeFabric:
    async def start_runtime(self, config: Any, **_: Any) -> FakeRuntime:
        return FakeRuntime(config)


@pytest.fixture()
def traced(env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, io.StringIO]:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    monkeypatch.setenv("NVIDIA_API_KEY", FAKE_KEY)
    from app import main
    from core.tracing import JsonFormatter, memory
    from packs.fieldops import agent as runner

    monkeypatch.setattr(runner, "Fabric", FakeFabric)
    memory.clear()
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(JsonFormatter("test"))
    logging.getLogger().addHandler(handler)
    yield TestClient(main.app), buf
    logging.getLogger().removeHandler(handler)


def _run(client: TestClient) -> list[dict[str, Any]]:
    with client.stream("POST", "/api/ask", json={"question": "Why is C-104 vibration rising?"}) as r:
        body = "".join(r.iter_text())
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


def test_one_request_one_trace(traced: tuple[TestClient, io.StringIO]) -> None:
    from core.tracing import memory

    client, _ = traced
    events = _run(client)
    assert events[-1]["type"] == "final_answer"
    trace_ids = {e["trace_id"] for e in events}
    assert len(trace_ids) == 1 and None not in trace_ids
    (trace_id,) = trace_ids
    names = {s.name for s in memory.by_trace(trace_id)}
    expected = {
        "POST /api/ask",
        "api.stream",
        "agent.run",
        "fabric.start_runtime",
        "agent.llm",
        "agent.tool",
        "tool.search_manuals",
        "retrieval.search",
        "retrieval.embed",
        "retrieval.vector_search",
        "retrieval.rerank",
        "tool.get_telemetry",
        "telemetry.summary",
    }
    assert expected <= names, expected - names
    # Tool spans are children of agent.run through the traceparent header, not just the same trace ID.
    spans = {s.name: s for s in memory.by_trace(trace_id)}
    assert spans["tool.search_manuals"].parent.span_id == spans["agent.run"].context.span_id
    llm = [s for s in memory.by_trace(trace_id) if s.name == "agent.llm"][0]
    assert llm.attributes["fieldops.model"] == "nvidia/model" and llm.attributes["fieldops.input_tokens"] == 120


def test_no_secret_in_spans_or_logs(traced: tuple[TestClient, io.StringIO]) -> None:
    from core.tracing import memory

    client, logs = traced
    events = _run(client)
    spans_text = json.dumps([dict(s.attributes or {}) for s in memory.spans], default=str)
    assert FAKE_KEY not in spans_text and "nvapi-" not in spans_text
    assert FAKE_KEY not in logs.getvalue()
    lines = [json.loads(line) for line in logs.getvalue().splitlines() if line.strip()]
    assert any(line["msg"] == "run finished" for line in lines)
    assert all("trace_id" in line and "run_id" in line for line in lines)
    assert any(line["run_id"] == events[0]["run_id"] and line["trace_id"] for line in lines)


def test_payload_capture_can_be_turned_off(
    traced: tuple[TestClient, io.StringIO], monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.tracing import memory

    monkeypatch.setenv("FIELDOPS_CAPTURE_PAYLOADS", "0")
    client, logs = traced
    _run(client)
    attrs = [dict(s.attributes or {}) for s in memory.spans]
    assert not any("fieldops.question" in a or "fieldops.output" in a or "fieldops.answer" in a for a in attrs)
    assert "C-104 vibration" not in logs.getvalue()


def test_run_record_matches_stream(traced: tuple[TestClient, io.StringIO]) -> None:
    client, _ = traced
    events = _run(client)
    run = client.get(f"/api/runs/{events[0]['run_id']}").json()
    stored = [e for e in run["events"]]
    sent = [e for e in events if e["type"] != "heartbeat"]
    assert stored == sent
    audit = run["audit"]
    assert audit["tools_called"] == ["search_manuals", "get_telemetry"]
    assert audit["citations"] == ["MAN-CX400-BRG#s4"] and audit["trace_id"] == events[0]["trace_id"]
    trace = client.get(f"/api/runs/{events[0]['run_id']}/trace").json()
    assert {"agent.run", "tool.search_manuals"} <= {s["name"] for s in trace["spans"]}


def test_redact_patterns() -> None:
    from core.tracing import redact

    assert "[REDACTED]" in redact("Authorization: Bearer abcdefghijklmnop")
    assert "nvapi-" not in redact("key nvapi-AAAAAAAAAAAAAAAA")
    assert redact('{"api_key": "hunter2hunter2"}') == '{"api_key": "[REDACTED]"}'
