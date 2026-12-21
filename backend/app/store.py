"""Run history: every event of every run, so runs can be listed, inspected and replayed."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from agent.config import ARTIFACTS
from tools.tracing import span


def runs_path() -> Path:
    return Path(os.environ.get("FIELDOPS_RUNS_PATH", ARTIFACTS / "runs.sqlite"))


def connect() -> sqlite3.Connection:
    path = runs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, kind TEXT, question TEXT, started_at REAL,
            finished_at REAL, status TEXT, trace_id TEXT, options TEXT, final TEXT, audit TEXT);
        CREATE TABLE IF NOT EXISTS run_events (run_id TEXT, seq INTEGER, event TEXT, PRIMARY KEY (run_id, seq));
        """
    )
    if "audit" not in {r[1] for r in con.execute("PRAGMA table_info(runs)")}:  # databases from Phase 2
        con.execute("ALTER TABLE runs ADD COLUMN audit TEXT")
    return con


def record(con: sqlite3.Connection, seq: int, event: dict[str, Any], kind: str) -> None:
    run_id, etype = event["run_id"], event["type"]
    if etype == "heartbeat":
        return
    with span("db.query", statement="INSERT", table="run_events"):
        con.execute("INSERT OR REPLACE INTO run_events VALUES (?,?,?)", (run_id, seq, json.dumps(event, default=str)))
        if etype == "run_started":
            con.execute(
                "INSERT OR REPLACE INTO runs (run_id, kind, question, started_at, status, trace_id, options) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    run_id,
                    kind,
                    event.get("question"),
                    event["ts"],
                    "running",
                    event.get("trace_id"),
                    json.dumps(event.get("options")),
                ),
            )
        elif etype in ("final_answer", "error", "blocked"):
            status = {"final_answer": "succeeded", "error": "failed", "blocked": "blocked"}[etype]
            con.execute(
                "UPDATE runs SET finished_at=?, status=?, final=?, audit=? WHERE run_id=?",
                (
                    event["ts"],
                    status,
                    json.dumps(event, default=str),
                    json.dumps(audit(con, run_id, event, status)),
                    run_id,
                ),
            )
        con.commit()


def audit(con: sqlite3.Connection, run_id: str, final: dict[str, Any], status: str) -> dict[str, Any]:
    """One audit record per run: question, rail decisions, tools, citations, work order, duration, tokens."""
    events = [
        json.loads(r["event"])
        for r in con.execute("SELECT event FROM run_events WHERE run_id=? ORDER BY seq", (run_id,))
    ]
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
    wo = final.get("work_order") or {}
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
        "work_order_id": wo.get("wo_id"),
        "work_order_status": wo.get("status"),
        "duration_ms": final.get("duration_ms"),
        "tokens": final.get("usage"),
        "trajectory": f"artifacts/trajectories/{run_id}.json",
    }


def list_runs(con: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    rows = con.execute(
        "SELECT run_id, kind, question, started_at, finished_at, status, trace_id FROM runs "
        "ORDER BY started_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_run(con: sqlite3.Connection, run_id: str) -> dict[str, Any] | None:
    row = con.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if row is None:
        return None
    out = dict(row)
    out["options"] = json.loads(out["options"] or "null")
    out["final"] = json.loads(out["final"] or "null")
    out["audit"] = json.loads(out.get("audit") or "null")
    out["events"] = [
        json.loads(r["event"])
        for r in con.execute("SELECT event FROM run_events WHERE run_id=? ORDER BY seq", (run_id,))
    ]
    return out
