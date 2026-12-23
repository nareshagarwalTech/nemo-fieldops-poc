"""The Databricks side without a workspace: the generated pipeline, the request we send and how answers are read."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import httpx
import pytest

from packs.supplychain.lake import planes
from packs.supplychain.lake.catalogue import QueryRefusedError
from packs.supplychain.lake.model import EXPECTATIONS, pipeline_sql, statements
from packs.supplychain.lake.planes import Databricks, DatabricksError, Rows, typed

REPO = Path(__file__).resolve().parents[2]
AS_OF = datetime(2026, 12, 1, 8)


def test_the_committed_pipeline_is_generated_from_the_shared_model() -> None:
    sql = pipeline_sql()
    assert (REPO / "infra" / "databricks" / "pipeline.sql").read_text() == sql, "run `make lake-sql`"
    assert sql.count("ON VIOLATION FAIL UPDATE") == len(EXPECTATIONS)
    assert all(s.split(" AS\n", 1)[1] in sql for s in statements())
    assert not any("select" in x.must_hold.lower() for x in EXPECTATIONS)  # not allowed in a pipeline expectation


def _plane(*replies: httpx.Response) -> tuple[Databricks, list[httpx.Request]]:
    sent: list[httpx.Request] = []
    queue = list(replies)

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return queue.pop(0)

    client = httpx.Client(base_url="https://lake.test", transport=httpx.MockTransport(answer))
    return Databricks(client, "wh-1", "cat", "desk"), sent


def _done(columns: list[tuple[str, str]], rows: list[list[str | None]]) -> httpx.Response:
    names = [{"name": n, "type_name": t} for n, t in columns]
    body = {
        "status": {"state": "SUCCEEDED"},
        "manifest": {"schema": {"columns": names}},
        "result": {"data_array": rows},
    }
    return httpx.Response(200, json=body)


def test_values_are_sent_as_parameters_and_answers_are_typed() -> None:
    columns = [("evidence_id", "STRING"), ("amount", "DECIMAL"), ("claimed_qty", "INT"), ("event_ts", "TIMESTAMP_NTZ")]
    plane, sent = _plane(_done(columns, [["payments:P1", "12.50", None, "2026-11-02T09:30:00.000"]]))
    got = plane.query("payments", {"order_id": "SO-1"}, "harrowfen", AS_OF)
    row = {"evidence_id": "payments:P1", "amount": 12.5, "claimed_qty": None, "event_ts": "2026-11-02T09:30:00"}
    assert got == Rows([row], False)
    body = json.loads(sent[0].content)
    assert "SO-1" not in body["statement"] and "harrowfen" not in body["statement"]
    assert {p["name"]: p["value"] for p in body["parameters"]} == {
        "order_id": "SO-1",
        "tenant_id": "harrowfen",
        "as_of": "2026-12-01 08:00:00",
    }


def test_a_starting_warehouse_is_waited_for(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(planes.time, "sleep", lambda _: None)
    pending = httpx.Response(200, json={"statement_id": "s1", "status": {"state": "PENDING"}})
    plane, sent = _plane(pending, _done([("n", "LONG")], [["3"]]))
    assert plane.execute("SELECT 3 AS n", {}) == [{"n": 3}]
    assert [r.method for r in sent] == ["POST", "GET"]


def test_a_statement_that_never_ends_is_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Databricks, "WAIT_SECONDS", -1)
    pending = httpx.Response(200, json={"statement_id": "s1", "status": {"state": "RUNNING"}})
    plane, sent = _plane(pending, httpx.Response(200, json={}))
    with pytest.raises(DatabricksError, match="in time"):
        plane.execute("SELECT 1", {})
    assert sent[-1].url.path.endswith("/s1/cancel")


def test_failures_are_raised_not_read_as_no_rows() -> None:
    failed = {"status": {"state": "FAILED", "error": {"message": "TABLE_OR_VIEW_NOT_FOUND"}}}
    plane, _ = _plane(httpx.Response(200, json=failed), httpx.Response(403, text="no"))
    with pytest.raises(DatabricksError, match="NOT_FOUND"):
        plane.execute("SELECT 1", {})
    with pytest.raises(DatabricksError, match="403"):
        plane.execute("SELECT 1", {})


def test_the_catalogue_is_checked_before_anything_is_sent() -> None:
    plane, sent = _plane()
    with pytest.raises(QueryRefusedError):
        plane.query("order_lines", {"order_id": "x' OR '1'='1"}, "harrowfen", AS_OF)
    assert sent == []


def test_dates_stay_as_iso_text() -> None:
    assert typed("2026-10-05", "DATE") == "2026-10-05"
