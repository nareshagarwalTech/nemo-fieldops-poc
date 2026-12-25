"""Shared fixtures: a fresh synthetic dataset and a fake (offline) embedder per test session."""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import re
import socket
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "data"))

from tests.desk import Desk, make_desk  # noqa: E402


class FakeEmbedder:
    """Deterministic hashed bag-of-words vectors: good enough to exercise retrieval without NIM."""

    model = "fake-embed"
    dim = 256

    def __init__(self) -> None:
        self.calls: list[tuple[int, str]] = []

    def embed(self, texts, input_type):  # type: ignore[no-untyped-def]
        self.calls.append((len(texts), input_type))
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1.0  # noqa: S324 - not security
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class FakeReranker:
    model = "fake-rerank"

    def rerank(self, query, passages):  # type: ignore[no-untyped-def]
        q = set(re.findall(r"[a-z0-9]+", query.lower()))
        return [float(len(q & set(re.findall(r"[a-z0-9]+", p.lower())))) for p in passages]


@pytest.fixture(scope="session")
def dataset(tmp_path_factory: pytest.TempPathFactory) -> Path:
    import generate

    out = tmp_path_factory.mktemp("generated")
    generate.generate(generate.DEFAULT_SEED, out)
    return out


@pytest.fixture(scope="session")
def index(dataset: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    from packs.fieldops.index import build_index

    out = tmp_path_factory.mktemp("index")
    build_index(dataset / "manuals", out, embedder=FakeEmbedder())  # type: ignore[arg-type]
    return out


@pytest.fixture()
def env(dataset: Path, index: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the tools at a private copy of the CMMS so writes do not leak between tests."""
    import shutil

    db = tmp_path / "cmms.sqlite"
    shutil.copy(dataset / "cmms.sqlite", db)
    monkeypatch.setenv("FIELDOPS_DATA_DIR", str(dataset))
    monkeypatch.setenv("FIELDOPS_INDEX_DIR", str(index))
    monkeypatch.setenv("FIELDOPS_CMMS_PATH", str(db))
    from packs.fieldops import tools as server
    from packs.fieldops.retrieval import Retriever

    monkeypatch.setattr(server, "_retriever", Retriever(FakeEmbedder(), FakeReranker(), index))  # type: ignore[arg-type]
    return db


@pytest.fixture(autouse=True)
def fresh_rate_limit() -> None:
    """The API's 30-runs-per-10-minutes window is per process; without this, late tests would be refused."""
    from core import serving

    serving._rate.clear()


class FakeGuardrails:
    """Offline stand-in for nemoguardrails.Guardrails.check_async: blocks on marker words, records calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[dict]]] = []
        self.offs: list[frozenset[str]] = []  # the switched-off rails each check was built with

    async def check_async(self, messages: list[dict], rail_types: list | None = None, *, tools: list | None = None):
        from nemoguardrails.rails.llm.options import RailsResult, RailStatus

        stage = rail_types[0].value if rail_types else "input"
        self.calls.append((stage, messages))
        text = json.dumps(messages)
        self._emit_spans(stage, messages, text)
        if stage == "input" and "BLOCKME" in text:
            return RailsResult(status=RailStatus.BLOCKED, content="", rail="self check input", reason="test block")
        if stage == "input" and "OFFTOPIC" in text and "topic_safety_check_input" not in self.current_off:
            return RailsResult(status=RailStatus.BLOCKED, content="", rail="topic safety check input", reason="off")
        if stage == "output" and "UNSAFE" in text:
            return RailsResult(status=RailStatus.BLOCKED, content="", rail="self check output", reason="unsafe")
        if stage == "tool_call" and "FORBIDDEN" in text:
            return RailsResult(status=RailStatus.BLOCKED, content="", rail="regex check tool call", reason="pattern")
        return RailsResult(status=RailStatus.PASSED, content="")

    # What IORails records with tracing.enable_content_capture: a guardrails.rail span per rail and, for a model
    # rail, the judge's chat span with one event per message and a gen_ai.choice event for its reply.
    JUDGES = {
        "input": ("self check input", "topic safety check input $model=topic_judge"),
        "output": ("self check output",),
    }

    def _emit_spans(self, stage: str, messages: list[dict], text: str) -> None:
        from core.tracing import tracer as t

        user = next((m["content"] for m in messages if m["role"] == "user"), "")
        bot = next((m["content"] for m in messages if m["role"] == "assistant"), None)
        rails = (("regex check input",) if stage == "input" else ()) + self.JUDGES.get(stage, ())
        with t.start_as_current_span("guardrails.request"):
            for flow in rails:
                if self.current_off and flow.split(" $")[0].replace(" ", "_") in self.current_off:
                    continue
                with t.start_as_current_span("guardrails.rail") as rs:
                    rs.set_attribute("rail.name", flow)
                    rs.set_attribute("guardrails.rail.input", json.dumps({"messages": messages, "bot_response": bot}))
                    if flow.startswith("regex"):
                        continue
                    with t.start_as_current_span("guardrails.action"), t.start_as_current_span("chat judge") as cs:
                        cs.set_attribute("gen_ai.request.model", "fake/judge")
                        if flow.startswith("topic"):
                            cs.add_event(
                                "gen_ai.system.message", {"role": "system", "content": "Allowed topics: maintenance."}
                            )
                            reply = "off-topic" if "OFFTOPIC" in text else "on-topic"
                        else:
                            reply = "Yes" if ("BLOCKME" in text or "UNSAFE" in text) else "No"
                        cs.add_event(
                            "gen_ai.user.message", {"role": "user", "content": f"Should this be blocked? {user}"}
                        )
                        cs.add_event("gen_ai.choice", {"index": 0, "message.content": reply})

    current_off: frozenset[str] = frozenset()


@pytest.fixture(autouse=True)
def fake_rails(monkeypatch: pytest.MonkeyPatch) -> FakeGuardrails:
    """Every test runs the rail wiring against FakeGuardrails; live rails are in the `live` tests."""
    from packs.fieldops.rails import rails

    fake = FakeGuardrails()

    async def engine(off: frozenset[str] = frozenset()) -> FakeGuardrails:
        fake.offs.append(off)
        fake.current_off = off
        return fake

    monkeypatch.setattr(rails, "_engine", engine)
    return fake


@pytest.fixture(scope="session")
def desk(tmp_path_factory: pytest.TempPathFactory) -> Desk:
    return make_desk(tmp_path_factory.mktemp("desk"))


@pytest.fixture(scope="session")
def desk_tools_url() -> Iterator[str]:
    """Exception Desk's real tool server. One for the whole session: its session manager can only be started once."""
    import uvicorn

    from packs.supplychain import tools

    with contextlib.closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = tools.server.streamable_http_app()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    while not srv.started:
        assert thread.is_alive(), "the tool server did not start"
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}/mcp"
    srv.should_exit = True
    thread.join(5)
