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
            finished_at REAL, status TEXT, trace_id TEXT, options TEXT, final TEXT);
        CREATE TABLE IF NOT EXISTS run_events (run_id TEXT, seq INTEGER, event TEXT, PRIMARY KEY (run_id, seq));
        """
    )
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
                "UPDATE runs SET finished_at=?, status=?, final=? WHERE run_id=?",
                (event["ts"], status, json.dumps(event, default=str), run_id),
            )
        con.commit()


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
    out["events"] = [
        json.loads(r["event"])
        for r in con.execute("SELECT event FROM run_events WHERE run_id=? ORDER BY seq", (run_id,))
    ]
    return out
