"""The ledger of the scale runtime: one row for each exception a worker takes from the event log.

A message can arrive more than once. The row says whether its case is finished, and the lock says whether another
worker is on it right now, so a repeated message never makes a second proposal. The Scale screen reads the same rows.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

from core import store
from packs.supplychain.tools import DOMAIN

Row = dict[str, Any]
FINISHED = ("proposed", "closed", "dead")
_ready: set[str] = set()


def _db() -> store.SqlStore:
    db = store.for_domain(DOMAIN)
    key = os.environ.get("STORE_URL_SUPPLYCHAIN") or str(store.runs_path())
    if key not in _ready:
        f = db.FLOAT
        make = (
            "CREATE TABLE IF NOT EXISTS work (work_id TEXT PRIMARY KEY, tenant TEXT NOT NULL, exception_id TEXT, "
            f"batch TEXT, queued_at {f} NOT NULL, started_at {f}, finished_at {f}, status TEXT NOT NULL, "
            "attempts INTEGER NOT NULL DEFAULT 0, resumes INTEGER NOT NULL DEFAULT 0, tokens INTEGER NOT NULL "
            "DEFAULT 0, worker TEXT, run_id TEXT, problem TEXT)"
        )
        # The lock makes replicas that start together create the table one by one, as the store does for its own.
        first = [("SELECT pg_advisory_xact_lock(712033)", ())] if isinstance(db, store.PostgresStore) else []
        db._run(*first, (make, ()), ("CREATE INDEX IF NOT EXISTS work_finished ON work (finished_at)", ()))
        _ready.add(key)
    return db


def get(work_id: str) -> Row | None:
    rows, _ = _db()._run(("SELECT * FROM work WHERE work_id=?", (work_id,)))
    return rows[0] if rows else None


def start(work_id: str, tenant: str, exception_id: str, batch: str, queued_at: float, worker: str) -> Row:
    """Note that this worker begins, or begins again."""
    _db()._run(
        (
            "INSERT INTO work (work_id, tenant, exception_id, batch, queued_at, started_at, status, attempts, worker, "
            "run_id) VALUES (?,?,?,?,?,?,'running',1,?,?) ON CONFLICT (work_id) DO UPDATE SET status='running', "
            "attempts = work.attempts + 1, worker = excluded.worker",
            (work_id, tenant, exception_id, batch, queued_at, time.time(), worker, f"run-{work_id}"),
        )
    )
    row = get(work_id)
    assert row is not None
    return row


def resumed(work_id: str) -> None:
    _db()._run(("UPDATE work SET resumes = resumes + 1 WHERE work_id=?", (work_id,)))


def finish(work_id: str, status: str, tokens: int = 0, problem: str | None = None) -> None:
    """The first finish counts; a repeated one changes nothing."""
    _db()._run(
        (
            "UPDATE work SET status=?, finished_at=?, tokens=?, problem=? WHERE work_id=? AND finished_at IS NULL",
            (status, time.time(), tokens, problem, work_id),
        )
    )


def unreadable(work_id: str, tenant: str, worker: str, problem: str) -> None:
    """A message that is no exception at all still gets a row, so the count of what was set aside is complete."""
    start(work_id, tenant, "", "", time.time(), worker)
    finish(work_id, "dead", 0, problem)


def tokens_since(tenant: str, since: float) -> int:
    rows, _ = _db()._run(("SELECT sum(tokens) AS n FROM work WHERE tenant=? AND finished_at > ?", (tenant, since)))
    return int(rows[0]["n"] or 0)


def rows(since: float = 0.0, batch: str | None = None) -> list[Row]:
    """Finished after `since`, or not finished; optionally of one load batch."""
    sql, args = "SELECT * FROM work WHERE (finished_at IS NULL OR finished_at > ?)", [since]
    found, _ = _db()._run((sql + (" AND batch=?" if batch else ""), [*args, *([batch] if batch else [])]))
    return found


def totals() -> Row:
    got, _ = _db()._run(("SELECT status, count(*) AS n, sum(resumes) AS resumes FROM work GROUP BY status", ()))
    return {"by_status": {r["status"]: int(r["n"]) for r in got}, "resumes": sum(int(r["resumes"] or 0) for r in got)}


class Locks:
    """At most one worker on a case. Postgres ties the lock to this process's connection, so it goes when that does."""

    _here: set[str] = set()
    _guard = threading.Lock()

    def __init__(self) -> None:
        self.url = os.environ.get("STORE_URL_SUPPLYCHAIN", "")
        self.con: Any = None

    def take(self, work_id: str) -> bool:
        with self._guard:
            if work_id in self._here:
                return False
            if self.url and not self._ask("SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", work_id):
                return False
            self._here.add(work_id)
            return True

    def release(self, work_id: str) -> None:
        with self._guard:
            if work_id in self._here:
                self._here.discard(work_id)
                if self.url:
                    self._ask("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", work_id)

    def _ask(self, sql: str, work_id: str) -> bool:
        import psycopg

        if self.con is None:
            self.con = psycopg.connect(self.url, autocommit=True)
        row = self.con.execute(sql, (work_id,)).fetchone()
        return bool(row and row[0])
