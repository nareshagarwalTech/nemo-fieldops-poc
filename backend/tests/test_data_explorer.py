"""Data tab: every dataset is listed, SELECT works across files and the CMMS, and nothing can write."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from packs.fieldops import data_explorer


@pytest.fixture()
def client(env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    monkeypatch.setattr(data_explorer, "EXPLORER_PATH", tmp_path / "explorer.sqlite")
    from app import main

    return TestClient(main.app)


def test_lists_every_dataset_with_rows(client: TestClient) -> None:
    tables = {t["name"]: t for t in client.get("/api/data/tables").json()}
    assert set(tables) == set(data_explorer.DESCRIPTIONS)
    assert all(t["rows"] > 0 for n, t in tables.items() if n != "approval_log")
    assert tables["manuals"]["rows"] == 20
    assert "vibration" in tables["telemetry"]["columns"]


def test_select_joins_files_and_cmms(client: TestClient) -> None:
    sql = (
        "SELECT a.alert_id, s.name FROM alerts a JOIN assets s USING (asset_id) "
        "JOIN anomaly_labels l USING (asset_id) ORDER BY a.alert_id"
    )
    r = client.post("/api/data/query", json={"sql": sql}).json()
    assert r["columns"] == ["alert_id", "name"]
    assert r["rows"] and not r["truncated"]


def test_results_are_capped(client: TestClient) -> None:
    r = client.post("/api/data/query", json={"sql": "SELECT * FROM telemetry"}).json()
    assert len(r["rows"]) == data_explorer.MAX_ROWS and r["truncated"]


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM work_orders",
        "UPDATE cmms.work_orders SET status = 'approved'",
        "INSERT INTO telemetry (asset_id) VALUES ('X')",
        "DROP TABLE alerts",
        "PRAGMA writable_schema = 1",
        "ATTACH DATABASE 'x.db' AS x",
        "SELECT 1; DELETE FROM work_orders",
    ],
)
def test_writes_are_refused(client: TestClient, env: Path, sql: str) -> None:
    before = sqlite3.connect(env).execute("SELECT count(*), group_concat(status) FROM work_orders").fetchone()
    r = client.post("/api/data/query", json={"sql": sql})
    assert r.status_code == 400
    after = sqlite3.connect(env).execute("SELECT count(*), group_concat(status) FROM work_orders").fetchone()
    assert before == after


def test_runaway_query_is_stopped(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(data_explorer, "TIME_BUDGET_S", 0.2)
    sql = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT count(*) FROM c"
    r = client.post("/api/data/query", json={"sql": sql})
    assert r.status_code == 400 and "Stopped" in r.json()["detail"]
