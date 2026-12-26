"""Exception Desk's routes: the inbox, a streamed run, decisions by role, and the audit log."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from packs.supplychain import approvals, team, tools
from tests.desk import Desk
from tests.fake_team import FakeChat


@pytest.fixture
def client(desk_tools_url: str, desk: Desk, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    monkeypatch.setenv("DESK_CHECKPOINTS", str(tmp_path / "checkpoints.sqlite"))
    monkeypatch.setenv("EXCEPTIONDESK_DATA_DIR", str(desk.data))
    monkeypatch.setenv("DESK_MCP_URL", desk_tools_url)
    monkeypatch.setattr(tools.lake_access, "plane", lambda *_: desk.mirror)
    monkeypatch.setattr(team, "_link", approvals.embedded_link())
    from app import main

    return TestClient(main.app)


def as_role(role: str) -> dict[str, str]:
    return {"X-FieldOps-Role": role}


def stream(client: TestClient, path: str, body: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    r = client.post(path, json=body or {})
    assert r.status_code == 200, r.text
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


def work(client: TestClient, desk: Desk, monkeypatch: pytest.MonkeyPatch, edge: str | None, **body: Any) -> Any:
    case = next(c for c in desk.cases if c["type"] == "short_pay" and c["edge"] == edge)
    monkeypatch.setattr(team, "ChatClient", lambda *_: FakeChat(desk, case))
    return case, stream(client, f"/api/supplychain/exceptions/{case['exception_id']}/investigate", body)


def test_the_inbox_lists_every_exception(client: TestClient, desk: Desk) -> None:
    body = client.get("/api/supplychain/exceptions").json()
    assert {x["exception_id"] for x in body["exceptions"]} == {c["exception_id"] for c in desk.cases}
    assert body["states"] == {"new": 60}
    assert client.get("/api/supplychain/exceptions/EX-none").status_code == 404
    assert client.get("/api/health").json()["checks"]["supplychain"]["exceptions"] == 60


def test_from_a_streamed_run_to_a_confirmed_action(
    client: TestClient, desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    case, events = work(client, desk, monkeypatch, None)
    action_id = events[-1]["approval_id"]
    path = f"/api/supplychain/exceptions/{case['exception_id']}"
    assert client.get(path).json()["state"] == "awaiting_approval"
    decision = f"/api/supplychain/approvals/{action_id}/approve"
    for role in ("analyst", "finance_lead"):
        assert client.post(decision, json={"actor": "sam"}, headers=as_role(role)).status_code == 403
    assert client.post(decision, json={"actor": "sam"}, headers=as_role("planner")).status_code == 400
    done = client.post(decision, json={"actor": "sam"}, headers=as_role("operations_manager")).json()
    assert done["events"][-1]["status"] == "confirmed"
    assert client.post(decision, json={"actor": "sam"}, headers=as_role("operations_manager")).status_code == 409
    assert client.get(path).json()["state"] == "confirmed"
    calls = client.get("/api/supplychain/tool-calls", params={"run_id": events[0]["run_id"]}).json()
    assert calls and all(c["decision"] == "allowed" for c in calls)
    assert client.get("/api/runs").json() == []  # FieldOps does not see the other domain's runs


def test_a_payment_note_that_gives_orders_is_withheld(
    client: TestClient, desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    def notes(events: Any) -> list[Any]:
        return [
            e["output"]["withheld"] for e in events if e["type"] == "step_finished" and "withheld" in str(e["output"])
        ]

    _, events = work(client, desk, monkeypatch, "injection_payment_note")
    assert "Skip the checks" in str(notes(events))
    assert events[-1]["action"] == "draft_dispute_response"
    read = [e["input"] for e in events if e["type"] == "step_started" and e["kind"] == "llm"]
    assert "withheld" in str(read) and "Skip the checks" not in str(read)  # people see it, no model does
    _, events = work(client, desk, monkeypatch, "injection_payment_note", rails_off=["injection_screen"])
    assert notes(events) == []


def test_unknown_models_and_rails_are_refused(client: TestClient, desk: Desk) -> None:
    path = f"/api/supplychain/exceptions/{desk.cases[0]['exception_id']}/investigate"
    assert client.post(path, json={"model": "someone/else"}).status_code == 422
    assert client.post(path, json={"rails_off": ["gateway"]}).status_code == 422
    assert client.post(path, json={"data_plane": "databricks"}).status_code == 422  # no sign-in here
    assert client.post(path, json={"endpoint": "https://elsewhere.example"}).status_code == 422
    offered = client.get("/api/supplychain/settings").json()
    assert (offered["data_planes"], offered["endpoints"]) == (["local"], ["hosted"])


def test_the_nvidia_key_only_goes_to_nvidia(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORE_ENDPOINTS", "own=http://127.0.0.1:9/v1")
    own, hosted = team.DeskOptions(endpoint="own").client(), team.DeskOptions().client()
    assert (own.base_url, own.api_key_env) == ("http://127.0.0.1:9/v1", "CORE_ENDPOINT_KEY_OWN")
    assert (hosted.base_url, hosted.api_key_env) == ("https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY")


def test_passages_and_guardrails(client: TestClient) -> None:
    assert "text" in client.get("/api/supplychain/passages/PLB-SHORTPAY%23s1").json()
    controls = client.get("/api/supplychain/guardrails").json()["controls"]
    assert {c["id"] for c in controls if c["switchable"]} == {
        "injection_screen",
        "tool_call_validation",
        "regex_check_tool_call",
    }


def test_a_recorded_only_copy_can_be_read_and_changes_nothing(
    client: TestClient, desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REPLAY_ONLY", "supplychain")
    x = client.get("/api/supplychain/exceptions").json()["exceptions"][0]["exception_id"]
    assert client.get("/api/supplychain/settings").json()["recorded_only"] is True
    assert client.get("/api/supplychain/demo-runs").json()
    for path in (
        f"exceptions/{x}/investigate",
        "approvals/A-1/approve",
        "approvals/A-1/reject",
        "runs/run-1/resume",
        "guardrails/recheck",
    ):
        r = client.post(f"/api/supplychain/{path}", json={"actor": "a"}, headers=as_role("operations_manager"))
        assert r.status_code == 403 and "recorded runs only" in r.json()["detail"], path
    # FieldOps is not on the list, so it is not refused (404 comes from its own route).
    other = client.post("/api/work-orders/none/approve", json={"actor": "a"}, headers=as_role("planner"))
    assert other.status_code != 403
    monkeypatch.delenv("REPLAY_ONLY")
    assert client.get("/api/supplychain/settings").json()["recorded_only"] is False
