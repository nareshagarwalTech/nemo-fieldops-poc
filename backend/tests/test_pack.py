"""A second domain loads, runs, streams and is stored through the pack interface, beside an unchanged FieldOps."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.app import create_app
from core.events import BY_TYPE
from core.pack import ToolSpec
from packs import fieldops
from tests.hello_pack import HELLO


@pytest.fixture()
def client(env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    return TestClient(create_app((fieldops.load(), HELLO), title="test", version="0"))


def _post(client: TestClient, path: str) -> list[dict[str, Any]]:
    with client.stream("POST", path) as r:
        assert r.status_code == 200
        text = "".join(r.iter_text())
    events = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]
    for ev in events:
        BY_TYPE[ev["type"]].model_validate(ev)
    return events


def test_domains_are_listed_and_fieldops_keeps_its_urls(client: TestClient) -> None:
    domains = client.get("/api/domains").json()
    assert [(d["id"], d["api_prefix"]) for d in domains] == [("fieldops", "/api"), ("hello", "/api/hello")]
    assert client.get("/api/alerts").status_code == 200 and client.get("/api/hello/alerts").status_code == 404


def test_hello_runs_streams_and_is_stored_apart_from_fieldops(client: TestClient) -> None:
    events = _post(client, "/api/hello/greet/G-1")
    assert [e["type"] for e in events] == [
        "run_started",
        "node_started",
        "node_finished",
        "rail_checked",
        "final_answer",
    ]
    assert events[-1]["text"] == "Hello, Ada" and events[-1]["citations"] == ["G-1"]
    assert all(e["trace_id"] for e in events) and len({e["run_id"] for e in events}) == 1
    run_id = events[0]["run_id"]
    stored = client.get(f"/api/hello/runs/{run_id}").json()
    assert (stored["domain"], stored["status"]) == ("hello", "succeeded")
    assert client.get("/api/runs").json() == [] and client.get(f"/api/runs/{run_id}").status_code == 404
    names = {s["name"] for s in client.get(f"/api/hello/runs/{run_id}/trace").json()["spans"]}
    assert {"agent.run", "api.stream"} <= names


def test_the_packs_evidence_check_blocks_an_unsupported_answer(client: TestClient) -> None:
    events = _post(client, "/api/hello/greet/G-404")
    assert events[-1]["type"] == "blocked" and events[-1]["rail"] == "name_check"


def test_a_run_can_stop_and_wait_for_a_person(client: TestClient) -> None:
    events = _post(client, "/api/hello/greet/G-1?ask_first=true")
    assert events[-1]["type"] == "awaiting_approval" and events[-1]["roles"] == ["greeter"]
    assert client.get(f"/api/hello/runs/{events[0]['run_id']}").json()["status"] == "awaiting_approval"


def test_a_pack_without_rails_or_evals_has_empty_pages(client: TestClient) -> None:
    assert client.get("/api/hello/guardrails").json()["controls"] == []
    assert client.get("/api/hello/eval").json() == {} and client.get("/api/hello/demo-runs").json() == []
    r = client.post("/api/hello/guardrails/recheck", json={"rail": "x", "text": "y"})
    assert r.status_code == 404


def test_no_tool_in_any_pack_approves_or_executes() -> None:
    for pack in (fieldops.load(), HELLO):
        for tool in pack.tools:
            assert tool.access in ("read", "draft")
            assert not any(word in tool.name for word in ("approve", "execute", "apply", "reject"))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"id": "Not OK"}, "lower-case identifier"),
        ({"default_role": "nobody"}, "is not one of"),
        ({"approver_roles": ("nobody",)}, "are not pack roles"),
        ({"approver_roles": ("guest",)}, "default role may not approve"),
        ({"tools": (ToolSpec("a", dict, "read"),) * 2}, "duplicate tool names"),
    ],
)
def test_a_bad_pack_is_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        dataclasses.replace(HELLO, **change)


def test_two_packs_with_one_id_are_refused() -> None:
    with pytest.raises(ValueError, match="unique ids"):
        create_app((HELLO, HELLO), title="t", version="0")
