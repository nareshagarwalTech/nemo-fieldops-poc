"""API: planner-only approval, no run path changes status, SSE stream shape (agent stubbed)."""

from __future__ import annotations

import ast
import json
import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from packs.fieldops import tools as server
from packs.fieldops.tools import ProcedureStep

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture()
def client(env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    from app import main

    return TestClient(main.app)


def _draft() -> str:
    steps = [
        ProcedureStep(step="Apply lockout/tagout and prove zero energy", chunk_id="MAN-CX400-OM#s5"),
        ProcedureStep(step="Replace the NDE journal bearing", chunk_id="MAN-CX400-BRG#s4"),
    ]
    out = server.draft_work_order(
        "C-104",
        "Replace NDE bearing",
        "VIB",
        1,
        steps,
        True,
        10.0,
        permit="general work permit",
        failure_mode="bearing_wear",
    )
    assert out["status"] == "awaiting_approval"
    return str(out["wo_id"])


@pytest.mark.parametrize("action", ["approve", "reject"])
@pytest.mark.parametrize("headers", [{}, {"X-FieldOps-Role": "technician"}])
def test_technician_cannot_decide(client: TestClient, action: str, headers: dict[str, str], env: Path) -> None:
    wo = _draft()
    r = client.post(f"/api/work-orders/{wo}/{action}", headers=headers)
    assert r.status_code == 403
    assert sqlite3.connect(env).execute("SELECT status FROM work_orders WHERE wo_id=?", (wo,)).fetchone()[0] == (
        "awaiting_approval"
    )


def test_planner_approves_once(client: TestClient, env: Path) -> None:
    wo = _draft()
    r = client.post(
        f"/api/work-orders/{wo}/approve",
        headers={"X-FieldOps-Role": "planner"},
        json={"actor": "planner-demo", "reason": "parts on order"},
    )
    assert r.status_code == 200 and r.json()["status"] == "approved"
    log = sqlite3.connect(env).execute("SELECT decision, role FROM approval_log WHERE wo_id=?", (wo,)).fetchall()
    assert log == [("approved", "planner")]
    again = client.post(f"/api/work-orders/{wo}/reject", headers={"X-FieldOps-Role": "planner"})
    assert again.status_code == 409


def test_unknown_role_rejected(client: TestClient) -> None:
    assert client.post("/api/work-orders/WO-1/approve", headers={"X-FieldOps-Role": "admin"}).status_code == 400


def _status_writers(path: Path) -> list[str]:
    """SQL string literals in a file that change work_orders.status or approval fields."""
    found = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            sql = " ".join(node.value.upper().split())
            if "UPDATE WORK_ORDERS" in sql or (
                "APPROVED_BY" in sql and "INSERT" in sql and "VALUES" in sql and "UPDATE" in sql
            ):
                found.append(node.value)
    return found


def test_no_run_code_path_changes_work_order_status() -> None:
    run_side = [
        *(p for p in sorted((BACKEND / "packs").rglob("*.py")) if p.name != "router.py"),
        *sorted((BACKEND / "core").rglob("*.py")),
    ]
    offenders = {str(p.relative_to(BACKEND)): _status_writers(p) for p in run_side}
    assert {k: v for k, v in offenders.items() if v} == {}
    # The API's only status writer is _decide, reached from the two planner-only routes.
    assert len(_status_writers(BACKEND / "packs" / "fieldops" / "router.py")) == 1
    # The tool server exposes nothing that approves or executes.
    assert not any(w in name for name in server.TOOL_NAMES for w in ("approve", "execute", "schedule"))


def test_insert_draft_ignores_requested_status(env: Path) -> None:
    from packs.fieldops import cmms

    with cmms.connect(env) as con:
        wo = cmms.insert_draft(
            con,
            {
                "asset_id": "C-104",
                "title": "x",
                "problem_code": "VIB",
                "priority": 2,
                "procedure_steps": [],
                "loto_required": True,
                "estimated_hours": 1.0,
                "status": "approved",
            },
        )
        assert con.execute("SELECT status FROM work_orders WHERE wo_id=?", (wo,)).fetchone()[0] == "awaiting_approval"


def test_read_routes(client: TestClient) -> None:
    assert client.get("/api/health").json()["checks"]["cmms"] >= 150
    assert any(a["asset_id"] == "C-104" for a in client.get("/api/alerts").json())
    assert len(client.get("/api/assets").json()) == 7
    tel = client.get("/api/assets/C-104/telemetry?hours=24").json()
    assert len(tel["series"]) == 24 and tel["signals"]["vibration"]["alarm"] == 7.1
    assert client.get("/api/assets/X-999/telemetry").status_code == 404
    wos = client.get("/api/work-orders?asset_id=P-207&limit=5").json()
    assert len(wos) == 5 and all(w["asset_id"] == "P-207" for w in wos)


def test_ask_streams_events_and_records_run(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from packs.fieldops import router

    async def fake_run(question: str, options: Any, run_id: str | None = None) -> AsyncIterator[dict[str, Any]]:
        base = {"run_id": "run-test", "trace_id": None, "ts": 1.0}
        yield {**base, "type": "run_started", "question": question, "options": {"rerank": options.rerank}}
        yield {**base, "type": "step_started", "step_id": "s1", "kind": "tool", "name": "get_telemetry", "input": {}}
        yield {**base, "type": "heartbeat", "elapsed_ms": 10}
        yield {**base, "type": "final_answer", "text": "ok", "citations": [], "tools_called": ["get_telemetry"]}

    monkeypatch.setattr(router, "run_agent", fake_run)
    with client.stream("POST", "/api/ask", json={"question": "hi", "options": {"rerank": False}}) as r:
        body = "".join(r.iter_text())
    events = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]
    assert [e["type"] for e in events] == ["run_started", "step_started", "heartbeat", "final_answer"]
    assert events[0]["options"] == {"rerank": False}
    run = client.get("/api/runs/run-test").json()
    assert run["status"] == "succeeded" and len(run["events"]) == 3  # heartbeats are not stored
    assert client.get("/api/runs").json()[0]["run_id"] == "run-test"


def test_bad_model_is_422(client: TestClient) -> None:
    r = client.post("/api/ask", json={"question": "hi", "options": {"model": "someone/else"}})
    assert r.status_code == 422


def test_ui_support_routes(client: TestClient, env: Path) -> None:
    chunk = client.get("/api/chunks/MAN-CX400-VIB%23s4").json()
    assert chunk["doc_id"] == "MAN-CX400-VIB" and chunk["section"] and chunk["text"]
    assert client.get("/api/chunks/MAN-NOPE%23s1").status_code == 404
    assert client.get("/api/chunks/MAN-CX400-VIB%23s99").status_code == 404
    tel = client.get("/api/assets/C-104/telemetry").json()
    assert any(a["signal"] == "vibration" for a in tel["anomalies"])
    assert all("true_failure_mode" not in a for a in tel["anomalies"])  # eval label stays out of the UI
    wo_id = _draft()
    wo = client.get(f"/api/work-orders/{wo_id}").json()
    assert wo["status"] == "awaiting_approval" and wo["approval_log"] == []
    assert isinstance(wo["procedure_steps"], list)
    assert client.get("/api/work-orders/WO-0").status_code == 404
    assert isinstance(client.get("/api/eval").json(), dict)
    assert isinstance(client.get("/api/demo-runs").json(), list)
    assert client.get("/api/demo-runs/..%2Fsecrets").status_code == 404
