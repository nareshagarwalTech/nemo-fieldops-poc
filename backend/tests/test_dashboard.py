"""Role dashboards: each role gets its own KPIs, and they follow the CMMS as drafts are decided."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    from app import main

    return TestClient(main.app)


def _add_draft(db: Path, wo_id: str = "WO-90001") -> str:
    con = sqlite3.connect(db)
    con.execute(
        "INSERT INTO work_orders (wo_id, asset_id, title, status, opened, failure_mode, parts_used) "
        "VALUES (?, 'C-104', 'Replace NDE bearing', 'awaiting_approval', '2026-12-20T10:00:00Z', 'bearing_wear', ?)",
        (wo_id, '[{"part_no": "PT-CX-BRG-NDE", "quantity": 1}]'),
    )
    con.commit()
    return wo_id


def test_technician_sees_alerts_and_asset_health(client: TestClient) -> None:
    d = client.get("/api/dashboard", headers={"X-FieldOps-Role": "technician"}).json()
    assert d["role"] == "technician"
    assert d["kpis"]["open_alerts"] == len(d["alerts"]) > 0
    assert [a["severity"] for a in d["alerts"]][0] == "high"  # highest severity first
    assert {a["state"] for a in d["assets"]} <= {"ok", "alarm", "trip"}
    assert d["kpis"]["assets_in_alarm"] == sum(a["state"] != "ok" for a in d["assets"])


def test_planner_queue_follows_decisions(client: TestClient, env: Path) -> None:
    wo = _add_draft(env)
    planner = {"X-FieldOps-Role": "planner"}
    before = client.get("/api/dashboard", headers=planner).json()
    assert before["role"] == "planner"
    assert wo in [w["wo_id"] for w in before["awaiting"]]
    assert before["kpis"]["awaiting_approval"] == len(before["awaiting"])

    decided = client.post(f"/api/work-orders/{wo}/approve", json={"actor": "demo-planner"}, headers=planner)
    assert decided.status_code == 200
    after = client.get("/api/dashboard", headers=planner).json()
    assert wo not in [w["wo_id"] for w in after["awaiting"]]
    assert after["kpis"]["approved_7d"] == before["kpis"]["approved_7d"] + 1
    tech = client.get("/api/dashboard").json()
    assert wo in [w["wo_id"] for w in tech["ready"]]


def test_dashboard_is_read_only(client: TestClient, env: Path) -> None:
    snapshot = sqlite3.connect(env).execute("SELECT count(*), group_concat(status) FROM work_orders").fetchone()
    for role in ("technician", "planner"):
        client.get("/api/dashboard", headers={"X-FieldOps-Role": role})
    assert sqlite3.connect(env).execute("SELECT count(*), group_concat(status) FROM work_orders").fetchone() == snapshot


def test_unknown_role_refused(client: TestClient) -> None:
    assert client.get("/api/dashboard", headers={"X-FieldOps-Role": "admin"}).status_code == 400
