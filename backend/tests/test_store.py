"""The run, audit and approval store behaves the same on SQLite and Postgres.

The Postgres half runs when CORE_TEST_POSTGRES_URL points at a throwaway database (CI starts one)."""

from __future__ import annotations

import os
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from core.store import AlreadyDecidedError, PostgresStore, SqliteStore, SqlStore, for_domain

POSTGRES = os.environ.get("CORE_TEST_POSTGRES_URL", "")


@pytest.fixture(params=["sqlite", "postgres"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[SqlStore]:
    if request.param == "sqlite":
        yield SqliteStore(tmp_path / "runs.sqlite")
        return
    if not POSTGRES:
        pytest.skip("CORE_TEST_POSTGRES_URL is not set")
    pg = PostgresStore(POSTGRES)
    yield pg
    pg.close()


def _event(run_id: str, etype: str, ts: float = 1766448000.125, **extra: Any) -> dict[str, Any]:
    return {"run_id": run_id, "trace_id": "t" * 32, "ts": ts, "type": etype, **extra}


def _id() -> str:
    return uuid.uuid4().hex[:12]


def test_run_round_trip_with_audit(store: SqlStore) -> None:
    run, domain = _id(), f"d{_id()}"
    store.record(0, _event(run, "run_started", question="100% sure?", options={"a": 1}), "ask", domain, "acme")
    store.record(1, _event(run, "heartbeat"), "ask", domain)
    store.record(2, _event(run, "blocked", rail="r1", reason="no", stage="tool_call", ends_run=False), "ask", domain)
    assert store.get_run(run)["status"] == "running"  # type: ignore[index]
    store.record(
        3,
        _event(run, "final_answer", ts=1766448001.5, text="ok", citations=["c1"], duration_ms=5),
        "ask",
        domain,
        audit_extra=lambda final: {"note": final["text"]},
    )
    got = store.get_run(run)
    assert got is not None
    assert (got["status"], got["domain"], got["tenant"], got["options"]) == ("succeeded", domain, "acme", {"a": 1})
    assert got["started_at"] == 1766448000.125  # full precision on both backends
    assert [e["type"] for e in got["events"]] == ["run_started", "blocked", "final_answer"]
    assert got["audit"]["note"] == "ok" and got["audit"]["rail_decisions"][0]["rail"] == "r1"
    assert [r["run_id"] for r in store.list_runs(domain=domain)] == [run] and store.count_runs(domain) == 1
    assert store.list_runs(domain=domain, kind="other") == []
    found = store.events_like('%"type": "blocked"%', domain=domain)
    assert [(r["run_id"], e["rail"]) for r, e in found] == [(run, "r1")]
    assert store.get_run("nope") is None


def test_recording_the_same_event_twice_keeps_one(store: SqlStore) -> None:
    run = _id()
    for _ in range(2):
        store.record(0, _event(run, "run_started", question="q", options={}), "ask")
    assert len(store.events(run)) == 1


def _ask(store: SqlStore, domain: str = "hello") -> str:
    approval = _id()
    row = store.request_approval(approval, "run-1", "greet", {"name": "Ada"}, ["greeter"], domain)
    assert row["status"] == "pending" and row["payload"] == {"name": "Ada"}
    return approval


def test_approval_is_decided_once_by_an_allowed_role(store: SqlStore) -> None:
    approval = _ask(store)
    again = store.request_approval(approval, "run-1", "greet", {"name": "Someone else"}, ["anyone"], "hello")
    assert again["payload"] == {"name": "Ada"} and again["roles"] == ["greeter"]  # a retry changes nothing
    with pytest.raises(PermissionError):
        store.decide_approval(approval, "approved", "x", "technician")
    with pytest.raises(ValueError, match="approved or rejected"):
        store.decide_approval(approval, "maybe", "x", "greeter")
    done = store.decide_approval(approval, "approved", "sam", "greeter", "fine")
    assert (done["status"], done["actor"], done["reason"]) == ("approved", "sam", "fine")
    with pytest.raises(AlreadyDecidedError):
        store.decide_approval(approval, "rejected", "kim", "greeter")
    with pytest.raises(KeyError):
        store.decide_approval("nope", "approved", "x", "greeter")


def test_two_people_deciding_at_once_cannot_both_win(store: SqlStore) -> None:
    domain = f"d{_id()}"
    approval = _ask(store, domain)
    wins, start = [], threading.Barrier(6)

    def decide(i: int) -> None:
        start.wait()
        try:
            store.decide_approval(approval, "approved" if i % 2 else "rejected", f"p{i}", "greeter")
            wins.append(i)
        except AlreadyDecidedError:
            pass

    threads = [threading.Thread(target=decide, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(wins) == 1
    assert store.list_approvals(domain=domain)[0]["actor"] == f"p{wins[0]}"
    assert store.list_approvals(domain=domain, status="pending") == []


def test_a_database_from_before_domains_is_upgraded(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as con:
        con.execute(
            "CREATE TABLE runs (run_id TEXT PRIMARY KEY, kind TEXT, question TEXT, started_at REAL, finished_at REAL, "
            "status TEXT, trace_id TEXT, options TEXT, final TEXT)"
        )
        con.execute("INSERT INTO runs (run_id, kind, question, started_at, status) VALUES ('r','ask','q',1,'failed')")
    con.close()
    run = SqliteStore(path).get_run("r")
    assert run is not None and (run["domain"], run["tenant"], run["audit"]) == ("fieldops", "default", None)


def test_backend_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    assert isinstance(for_domain("fieldops"), SqliteStore)
    monkeypatch.setenv("STORE_URL_HELLO", "mysql://nope")
    with pytest.raises(ValueError, match="postgresql"):
        for_domain("hello")
