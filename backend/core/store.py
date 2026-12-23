"""Run history, audit records and approvals, for every domain, on SQLite or Postgres.

`for_domain("fieldops")` picks the backend: `STORE_URL_<DOMAIN>` set to a postgresql:// URL uses Postgres; without
it the domain uses the SQLite file at runs_path(). FieldOps stays on SQLite. Both backends run the same SQL from
SqlStore; only the connection, the placeholder style and the float type differ.

An approval is decided once: decide_approval changes a row only while it is still pending, in one UPDATE, so two
people (or two API replicas) deciding at the same moment cannot both win.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from core.paths import ARTIFACTS
from core.tracing import current_trace_id, span

DEFAULT_DOMAIN = "fieldops"  # rows written before domains existed belong to it
DEFAULT_TENANT = "default"
Row = dict[str, Any]
AuditExtra = Callable[[dict[str, Any]], dict[str, Any]]

RUN_COLUMNS = (
    "run_id, kind, question, started_at, finished_at, status, trace_id, options, final, audit, domain, tenant".split(
        ", "
    )
)
# How an event changes the run's status. awaiting_approval pauses a run; the others end it.
STATUS = {
    "final_answer": "succeeded",
    "error": "failed",
    "blocked": "blocked",
    "awaiting_approval": "awaiting_approval",
}


def runs_path() -> Path:
    return Path(os.environ.get("FIELDOPS_RUNS_PATH", ARTIFACTS / "runs.sqlite"))


class AlreadyDecidedError(RuntimeError):
    """The approval was decided before this call."""


class SqlStore:
    """The store's whole behaviour in SQL that SQLite and Postgres both accept. Subclasses supply _run."""

    FLOAT = "REAL"

    def _run(self, *statements: tuple[str, Sequence[Any]]) -> tuple[list[Row], int]:
        """Run the statements in one transaction; rows and affected-row count of the last one."""
        raise NotImplementedError

    def _schema(self) -> list[str]:
        f = self.FLOAT
        return [
            f"CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, kind TEXT, question TEXT, started_at {f}, "
            f"finished_at {f}, status TEXT, trace_id TEXT, options TEXT, final TEXT, audit TEXT, "
            f"domain TEXT NOT NULL DEFAULT '{DEFAULT_DOMAIN}', tenant TEXT NOT NULL DEFAULT '{DEFAULT_TENANT}')",
            "CREATE TABLE IF NOT EXISTS run_events (run_id TEXT, seq INTEGER, event TEXT, PRIMARY KEY (run_id, seq))",
            "CREATE TABLE IF NOT EXISTS approvals (approval_id TEXT PRIMARY KEY, domain TEXT NOT NULL, "
            "tenant TEXT NOT NULL, run_id TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL, "
            f"roles TEXT NOT NULL, status TEXT NOT NULL, requested_at {f} NOT NULL, decided_at {f}, actor TEXT, "
            "role TEXT, reason TEXT, request_trace_id TEXT, decision_trace_id TEXT)",
            f"CREATE TABLE IF NOT EXISTS tool_calls (call_id TEXT PRIMARY KEY, at {f} NOT NULL, domain TEXT NOT NULL, "
            "tenant TEXT, run_id TEXT, agent_role TEXT, tool TEXT NOT NULL, args_hash TEXT NOT NULL, "
            f"decision TEXT NOT NULL, rule TEXT, reason TEXT, duration_ms {f}, trace_id TEXT, policy_version TEXT, "
            "evidence TEXT)",
            "CREATE TABLE IF NOT EXISTS cases (case_id TEXT PRIMARY KEY, domain TEXT NOT NULL, tenant TEXT NOT NULL, "
            "kind TEXT NOT NULL, as_of TEXT NOT NULL, body TEXT NOT NULL)",
        ]

    # ---- runs ----

    def record(
        self,
        seq: int,
        event: dict[str, Any],
        kind: str,
        domain: str = DEFAULT_DOMAIN,
        tenant: str = DEFAULT_TENANT,
        audit_extra: AuditExtra | None = None,
    ) -> None:
        """Save one event and keep the run's row in step with it. Heartbeats are not stored."""
        run_id, etype = event["run_id"], event["type"]
        if etype == "heartbeat":
            return
        body = json.dumps(event, default=str)
        with span("db.query", statement="INSERT", table="run_events"):
            save: tuple[str, Sequence[Any]] = (
                "INSERT INTO run_events (run_id, seq, event) VALUES (?,?,?) "
                "ON CONFLICT (run_id, seq) DO UPDATE SET event = excluded.event",
                (run_id, seq, body),
            )
            if etype == "run_started":
                values = (
                    run_id,
                    kind,
                    event.get("question"),
                    event["ts"],
                    "running",
                    event.get("trace_id"),
                    json.dumps(event.get("options")),
                    domain,
                    tenant,
                )
                self._run(
                    save,
                    (
                        "INSERT INTO runs (run_id, kind, question, started_at, status, trace_id, options, domain, "
                        "tenant) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT (run_id) DO UPDATE SET "
                        "started_at = excluded.started_at, status = excluded.status, trace_id = excluded.trace_id",
                        values,
                    ),
                )
            elif etype in STATUS and event.get("ends_run", True):
                self._run(save)
                record = audit(self.events(run_id), run_id, event, STATUS[etype], audit_extra)
                self._run(
                    (
                        "UPDATE runs SET finished_at=?, status=?, final=?, audit=? WHERE run_id=?",
                        (event["ts"], STATUS[etype], body, json.dumps(record), run_id),
                    )
                )
            else:
                self._run(save)

    def events(self, run_id: str) -> list[dict[str, Any]]:
        rows, _ = self._run(("SELECT event FROM run_events WHERE run_id=? ORDER BY seq", (run_id,)))
        return [json.loads(r["event"]) for r in rows]

    def next_seq(self, run_id: str) -> int:
        """Where a continued run writes its next event. Not the number of stored events: heartbeats take a number
        and are not stored, so counting would overwrite the last ones."""
        rows, _ = self._run(("SELECT max(seq) AS n FROM run_events WHERE run_id=?", (run_id,)))
        return 0 if rows[0]["n"] is None else int(rows[0]["n"]) + 1

    def list_runs(self, limit: int = 50, domain: str | None = None, kind: str | None = None) -> list[Row]:
        where, args = _where(domain=domain, kind=kind)
        rows, _ = self._run(
            (
                "SELECT run_id, kind, question, started_at, finished_at, status, trace_id FROM runs"  # noqa: S608 - fixed columns
                f"{where} ORDER BY started_at DESC LIMIT ?",
                (*args, limit),
            )
        )
        return rows

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        rows, _ = self._run((f"SELECT {', '.join(RUN_COLUMNS)} FROM runs WHERE run_id=?", (run_id,)))  # noqa: S608
        if not rows:
            return None
        out = dict(rows[0])
        for key in ("options", "final", "audit"):
            out[key] = json.loads(out[key] or "null")
        out["events"] = self.events(run_id)
        return out

    def latest_by_option(self, domain: str, option: str) -> dict[str, Row]:
        """The newest run for each value of one run option, such as an exception ID, with its final event."""
        rows, _ = self._run(
            (
                "SELECT run_id, status, started_at, options, final FROM runs WHERE domain=? ORDER BY started_at",
                (domain,),
            )
        )
        out: dict[str, Row] = {}
        for r in rows:
            value = (json.loads(r.pop("options") or "null") or {}).get(option)
            if value:
                out[str(value)] = r | {"final": json.loads(r["final"] or "null")}
        return out

    def count_runs(self, domain: str | None = None) -> int:
        where, args = _where(domain=domain)
        rows, _ = self._run((f"SELECT count(*) AS n FROM runs{where}", args))  # noqa: S608 - fixed columns
        return int(rows[0]["n"])

    def events_like(
        self, *patterns: str, domain: str | None = None, limit: int = 1_000_000
    ) -> list[tuple[Row, dict[str, Any]]]:
        """(run, event) pairs whose stored JSON matches every LIKE pattern, newest run first."""
        clauses = ["e.event LIKE ?"] * len(patterns) + (["r.domain = ?"] if domain else [])
        rows, _ = self._run(
            (
                "SELECT r.run_id, r.kind, r.question, r.started_at, e.event FROM run_events e "  # noqa: S608
                f"JOIN runs r ON r.run_id = e.run_id WHERE {' AND '.join(clauses)} "
                "ORDER BY r.started_at DESC, e.seq LIMIT ?",
                (*patterns, *([domain] if domain else []), limit),
            )
        )
        return [({k: v for k, v in r.items() if k != "event"}, json.loads(r["event"])) for r in rows]

    # ---- tool calls seen by a gateway ----

    def record_tool_call(self, row: Row) -> None:
        """One audit row per call. Arguments are kept as a hash, so the audit never holds business data."""
        names = list(row)
        self._run(
            (
                f"INSERT INTO tool_calls ({', '.join(names)}) VALUES ({','.join('?' * len(names))})",  # noqa: S608
                list(row.values()),
            )
        )

    def list_tool_calls(self, run_id: str | None = None, domain: str | None = None, limit: int = 200) -> list[Row]:
        where, args = _where(run_id=run_id, domain=domain)
        rows, _ = self._run((f"SELECT * FROM tool_calls{where} ORDER BY at DESC LIMIT ?", (*args, limit)))  # noqa: S608
        return rows

    def evidence(self, run_id: str) -> set[str]:
        """Every row and passage ID that allowed tool calls returned in this run. Proposals may cite only these."""
        rows, _ = self._run(
            (
                "SELECT evidence FROM tool_calls WHERE run_id=? AND decision='allowed' AND evidence IS NOT NULL",
                (run_id,),
            )
        )
        return {e for r in rows for e in json.loads(r["evidence"])}

    # ---- resolved cases: an agent's long-term memory ----

    def remember_case(self, case_id: str, domain: str, tenant: str, kind: str, as_of: str, body: Row) -> None:
        values = (case_id, domain, tenant, kind, as_of, json.dumps(body, default=str))
        self._run(
            (
                "INSERT INTO cases (case_id, domain, tenant, kind, as_of, body) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT (case_id) DO UPDATE SET as_of = excluded.as_of, body = excluded.body",
                values,
            )
        )

    def past_cases(self, domain: str, tenant: str, kind: str, before: str, limit: int = 50) -> list[Row]:
        """Resolved cases of one tenant and kind, newest first, none later than `before`."""
        rows, _ = self._run(
            (
                "SELECT case_id, body FROM cases WHERE domain=? AND tenant=? AND kind=? AND as_of < ? "
                "ORDER BY as_of DESC LIMIT ?",
                (domain, tenant, kind, before, limit),
            )
        )
        return [{"case_id": r["case_id"], **json.loads(r["body"])} for r in rows]

    # ---- approvals ----

    def request_approval(
        self,
        approval_id: str,
        run_id: str,
        action: str,
        payload: dict[str, Any],
        roles: Sequence[str],
        domain: str,
        tenant: str = DEFAULT_TENANT,
    ) -> Row:
        """Park an action for a person. Asking again with the same ID (a retry) returns the first request."""
        with span("db.query", statement="INSERT", table="approvals", run_id=run_id):
            self._run(
                (
                    "INSERT INTO approvals (approval_id, domain, tenant, run_id, action, payload, roles, status, "
                    "requested_at, request_trace_id) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT (approval_id) DO NOTHING",
                    (
                        approval_id,
                        domain,
                        tenant,
                        run_id,
                        action,
                        json.dumps(payload, default=str),
                        json.dumps(list(roles)),
                        "pending",
                        time.time(),
                        current_trace_id(),
                    ),
                )
            )
        row = self.get_approval(approval_id)
        assert row is not None
        return row

    def get_approval(self, approval_id: str) -> Row | None:
        rows, _ = self._run(("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)))
        return _approval(rows[0]) if rows else None

    def list_approvals(self, domain: str | None = None, status: str | None = None, limit: int = 100) -> list[Row]:
        where, args = _where(domain=domain, status=status)
        rows, _ = self._run(
            (f"SELECT * FROM approvals{where} ORDER BY requested_at DESC LIMIT ?", (*args, limit))  # noqa: S608
        )
        return [_approval(r) for r in rows]

    def decide_approval(self, approval_id: str, decision: str, actor: str, role: str, reason: str = "") -> Row:
        """Record a person's decision once. Called by approval endpoints only, never by an agent or a tool."""
        if decision not in ("approved", "rejected"):
            raise ValueError("decision must be approved or rejected")
        row = self.get_approval(approval_id)
        if row is None:
            raise KeyError(approval_id)
        if role not in row["roles"]:
            raise PermissionError(f"role {role} may not decide this approval")
        with span("db.query", statement="UPDATE", table="approvals", decision=decision, role=role):
            _, changed = self._run(
                (
                    "UPDATE approvals SET status=?, decided_at=?, actor=?, role=?, reason=?, decision_trace_id=? "
                    "WHERE approval_id=? AND status='pending'",
                    (decision, time.time(), actor, role, reason, current_trace_id(), approval_id),
                )
            )
        if changed != 1:
            raise AlreadyDecidedError(approval_id)
        decided = self.get_approval(approval_id)
        assert decided is not None
        return decided


class SqliteStore(SqlStore):
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        try:
            for statement in self._schema():
                con.execute(statement)
            have = {r[1] for r in con.execute("PRAGMA table_info(runs)")}
            for column, kind in (
                ("audit", "TEXT"),  # databases from FieldOps Phase 2
                ("domain", f"TEXT NOT NULL DEFAULT '{DEFAULT_DOMAIN}'"),  # databases from before domain packs
                ("tenant", f"TEXT NOT NULL DEFAULT '{DEFAULT_TENANT}'"),
            ):
                if column not in have:
                    con.execute(f"ALTER TABLE runs ADD COLUMN {column} {kind}")
            with con:
                yield con
        finally:
            con.close()

    def _run(self, *statements: tuple[str, Sequence[Any]]) -> tuple[list[Row], int]:
        with self._connect() as con:
            for sql, args in statements:
                cur = con.execute(sql, tuple(args))
            rows = [dict(r) for r in cur.fetchall()] if cur.description else []
            return rows, cur.rowcount


class PostgresStore(SqlStore):
    FLOAT = "DOUBLE PRECISION"  # Postgres REAL has 24 bits: it would round Unix times to the nearest two minutes

    def __init__(self, url: str) -> None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        self.pool = ConnectionPool(url, min_size=1, max_size=8, kwargs={"row_factory": dict_row}, open=True)
        with self.pool.connection() as con:
            con.execute("SELECT pg_advisory_xact_lock(712033)")  # replicas starting together create tables one by one
            for statement in self._schema():
                con.execute(statement)

    def _run(self, *statements: tuple[str, Sequence[Any]]) -> tuple[list[Row], int]:
        with self.pool.connection() as con:
            for sql, args in statements:
                cur = con.execute(sql.replace("?", "%s"), tuple(args))
            rows = [dict(r) for r in cur.fetchall()] if cur.description else []
            return rows, cur.rowcount

    def close(self) -> None:
        self.pool.close()


_postgres: dict[str, PostgresStore] = {}
_postgres_lock = threading.Lock()


def for_domain(domain: str = DEFAULT_DOMAIN) -> SqlStore:
    url = os.environ.get(f"STORE_URL_{domain.upper()}", "")
    if not url:
        return SqliteStore(runs_path())
    if not url.startswith(("postgresql://", "postgres://")):
        raise ValueError(f"STORE_URL_{domain.upper()} must be a postgresql:// URL")
    with _postgres_lock:
        if url not in _postgres:
            _postgres[url] = PostgresStore(url)
        return _postgres[url]


def _where(**filters: Any) -> tuple[str, list[Any]]:
    used = {k: v for k, v in filters.items() if v is not None}
    return (" WHERE " + " AND ".join(f"{k} = ?" for k in used) if used else ""), list(used.values())


def _approval(row: Row) -> Row:
    return {**row, "payload": json.loads(row["payload"]), "roles": json.loads(row["roles"])}


def audit(
    events: list[dict[str, Any]], run_id: str, final: dict[str, Any], status: str, extra: AuditExtra | None = None
) -> dict[str, Any]:
    """One audit record per run: question, rail decisions, tools, citations, duration, tokens and the pack's fields."""
    started: dict[str, Any] = next((e for e in events if e["type"] == "run_started"), {})
    rails = [
        {"rail": e["rail"], "decision": "block", "stage": e.get("stage"), "reason": e.get("reason")}
        for e in events
        if e["type"] == "blocked"
    ]
    for e in events:
        out = e.get("output") if e["type"] == "step_finished" else None
        if isinstance(out, dict) and out.get("rail"):
            rails.append({"rail": out["rail"], "decision": "block", "stage": "tool_call", "reason": out.get("reason")})
    return {
        "run_id": run_id,
        "trace_id": final.get("trace_id") or started.get("trace_id"),
        "question": started.get("question"),
        "options": started.get("options"),
        "status": status,
        "rail_decisions": rails,
        "tools_called": final.get(
            "tools_called", [e["name"] for e in events if e["type"] == "step_finished" and e.get("kind") == "tool"]
        ),
        "citations": final.get("citations", []),
        **(extra(final) if extra else {}),
        "duration_ms": final.get("duration_ms"),
        "tokens": final.get("usage"),
        "trajectory": f"artifacts/trajectories/{run_id}.json",
    }
