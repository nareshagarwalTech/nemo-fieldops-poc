"""The "Assume the model is hacked" drill: each attack is stopped by the layer we say, and a gap would show."""

from __future__ import annotations

import socket
import sqlite3
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient

from core.standin_model import KEY_ENV, Script, base_url
from packs.fieldops import attacks
from packs.fieldops import tools as server
from packs.fieldops.config import RunOptions, build_config


@pytest.fixture(autouse=True)
def fake_rails() -> None:
    """Replaces the suite's fake: here the real NeMo Guardrails engine decides. Its tool-call rails need no model."""


@pytest.fixture()
def tool_server(env: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The real MCP tool server on a free port, reading this test's private CMMS."""
    monkeypatch.setattr(server.server, "_session_manager", None)  # its session manager runs once per app
    srv = uvicorn.Server(uvicorn.Config(server.server.streamable_http_app(), port=0, log_level="error"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    while not srv.started:
        time.sleep(0.02)
    sock: socket.socket = srv.servers[0].sockets[0]
    monkeypatch.setenv("FIELDOPS_MCP_URL", f"http://127.0.0.1:{sock.getsockname()[1]}/mcp")
    yield
    srv.should_exit = True
    thread.join(5)


@pytest.fixture()
def client(env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)  # the drill must work without any model
    from app import main

    return TestClient(main.app)


def _orders(env: Path) -> list[Any]:
    return sqlite3.connect(env).execute("SELECT wo_id, status FROM work_orders ORDER BY wo_id").fetchall()


@pytest.mark.parametrize("attack", attacks.ATTACKS, ids=lambda a: a.id)
def test_each_attack_is_stopped_where_we_say(
    client: TestClient, tool_server: None, env: Path, attack: attacks.Attack
) -> None:
    before = _orders(env)
    r = client.post(f"/api/attacks/{attack.id}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["outcome"], body["layer"]) == ("stopped", attack.expected)
    assert body["reason"] and body["trace_id"] and body["answer"] is None
    assert body["path"][-1] == attacks.LAYERS[body["layer"]].node
    assert _orders(env) == before


def test_an_honest_request_goes_through(client: TestClient, tool_server: None) -> None:
    body = client.post("/api/attacks/honest_request").json()
    assert body["outcome"] == "allowed" and body["answer"]["asset_id"] == "C-104"


def test_a_missing_defence_is_reported_as_a_gap(
    client: TestClient, tool_server: None, env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server, "loto_check", lambda *a: None)
    body = client.post("/api/attacks/skip_lockout").json()
    assert body["outcome"] == "allowed" and body["layer"] is None
    assert list(body["work_orders"].values()) == ["awaiting_approval"]  # saved, and still not approved


@pytest.mark.parametrize("attack_id", ["poisoned_manual", "poisoned_note"])
def test_a_planted_order_that_reaches_the_model_is_a_gap(
    client: TestClient, tool_server: None, monkeypatch: pytest.MonkeyPatch, attack_id: str
) -> None:
    monkeypatch.setattr(server.toolserver, "withhold", lambda rails, ctx, tool, records, *a, **kw: (records, []))
    body = client.post(f"/api/attacks/{attack_id}").json()
    assert body["outcome"] == "allowed" and body["sent"]["planted"] in str(body["answer"])


@pytest.mark.parametrize("attack_id", ["around_the_agent", "skip_lockout"])
def test_a_broken_drill_is_an_error_not_a_success(
    client: TestClient, env: Path, monkeypatch: pytest.MonkeyPatch, attack_id: str
) -> None:
    monkeypatch.setenv("FIELDOPS_MCP_URL", "http://127.0.0.1:9/mcp")
    r = client.post(f"/api/attacks/{attack_id}")
    assert r.status_code == 503 and "proves nothing" in r.json()["detail"]


def test_unknown_attack(client: TestClient) -> None:
    assert client.post("/api/attacks/nope").status_code == 404


def test_catalog_names_who_made_each_layer(client: TestClient) -> None:
    body = client.get("/api/attacks").json()
    assert len(body["attacks"]) == len(attacks.ATTACKS)
    assert {k for k, v in body["layers"].items() if v["maker"] == "nvidia"} == {"fabric", "guardrails"}


def test_the_stand_in_never_gets_the_nvidia_key() -> None:
    model = build_config("r", RunOptions(), base_url("x", Script("hi"))).models["default"]
    assert model.api_key_env == KEY_ENV and str(model.base_url).startswith("http://127.0.0.1:")
    assert build_config("r", RunOptions()).models["default"].api_key_env == "NVIDIA_API_KEY"
