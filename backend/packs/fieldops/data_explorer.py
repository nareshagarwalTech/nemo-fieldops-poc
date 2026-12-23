"""Read-only explorer over the whole synthetic dataset, for the Data tab.

Files that are not SQL (telemetry, alerts, anomaly labels, limits, manuals, golden set) are loaded once into a
small SQLite file under artifacts/. Each query opens that file and the working CMMS read-only, so a query sees
drafts and approvals as they happen and can never change anything. An authorizer allows reads only, a progress
handler stops long queries, and results are capped.
"""

from __future__ import annotations

import csv
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from core.paths import REPO
from core.tracing import span
from packs.fieldops.paths import cmms_path, data_dir

MAX_ROWS = 1000
TIME_BUDGET_S = 2.0
EXPLORER_PATH = REPO / "artifacts" / "data_explorer.sqlite"
GOLDEN_PATH = REPO / "data" / "golden_set.json"

DESCRIPTIONS: dict[str, str] = {
    "equipment_classes": "The 7 invented equipment types: model, permit and lockout rules.",
    "assets": "Each synthetic asset, its class, site area and install date.",
    "parts": "Spare parts, the classes they fit, and stock on hand.",
    "work_orders": "Past and drafted work orders (the working copy, so new drafts show up here).",
    "approval_log": "Every approve or reject a planner made, with who, when and why.",
    "codes": "Failure, cause and action codes used on work orders.",
    "telemetry": "Hourly readings for every asset over 30 days: pressure, temperature, vibration, flow.",
    "telemetry_limits": "Alarm limits per asset and signal.",
    "alerts": "The open alerts the Copilot tab starts from.",
    "anomaly_labels": "Answer key: the faults planted in the telemetry and their true failure mode.",
    "manuals": "The 20 synthetic manuals, one row each, with the full text.",
    "golden_set": "The 30 eval questions with the tools, citations and failure mode each expects.",
}
CMMS_TABLES = ("equipment_classes", "assets", "parts", "work_orders", "approval_log", "codes")

_build_lock = threading.Lock()
_ALLOWED = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
}


class QueryError(ValueError):
    """The SQL was refused or failed; the message is safe to show."""


def _sources() -> list[Path]:
    d = data_dir()
    files = [d / n for n in ("telemetry.csv", "telemetry_limits.json", "alerts.json", "anomaly_labels.csv")]
    return [*files, *sorted((d / "manuals").glob("*.md")), GOLDEN_PATH]


def _num(v: str) -> Any:
    try:
        return float(v) if "." in v else int(v)
    except ValueError:
        return v


def _insert(con: sqlite3.Connection, table: str, rows: list[dict[str, Any]]) -> None:
    cols = list(rows[0])
    con.execute(f"CREATE TABLE {table} ({', '.join(f'"{c}"' for c in cols)})")
    con.executemany(
        f"INSERT INTO {table} VALUES ({', '.join('?' * len(cols))})",  # noqa: S608 - fixed table names, values bound
        [[json.dumps(r[c]) if isinstance(r[c], list | dict) else r[c] for c in cols] for r in rows],
    )


def _manual(path: Path) -> dict[str, Any]:
    text = path.read_text()
    meta: dict[str, str] = {}
    body = text
    if text.startswith("---"):
        head, body = text[3:].split("---", 1)
        meta = dict(line.split(": ", 1) for line in head.strip().splitlines() if ": " in line)
    return {
        "doc_id": meta.get("doc_id", path.stem),
        "title": meta.get("title", ""),
        "model": meta.get("model", ""),
        "equipment_class": meta.get("equipment_class", ""),
        "kind": meta.get("kind", ""),
        "sections": sum(1 for line in body.splitlines() if line.startswith("## ")),
        "words": len(body.split()),
        "text": body.strip(),
    }


def _build(target: Path) -> None:
    d = data_dir()
    tmp = target.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        with (d / "telemetry.csv").open() as f:
            _insert(con, "telemetry", [{k: _num(v) for k, v in r.items()} for r in csv.DictReader(f)])
        with (d / "anomaly_labels.csv").open() as f:
            _insert(con, "anomaly_labels", list(csv.DictReader(f)))
        _insert(con, "alerts", json.loads((d / "alerts.json").read_text()))
        limits = json.loads((d / "telemetry_limits.json").read_text())
        limit_rows = []
        for asset, sigs in limits.items():
            for sig, v in sigs.items():
                lo, hi = v if isinstance(v, list) else [v, None]
                limit_rows.append({"asset_id": asset, "signal_limit": sig, "alarm": lo, "trip": hi})
        _insert(con, "telemetry_limits", limit_rows)
        _insert(con, "manuals", [_manual(p) for p in sorted((d / "manuals").glob("*.md"))])
        questions = json.loads(GOLDEN_PATH.read_text())["questions"]
        keys = sorted({k for q in questions for k in q}, key=lambda k: (k not in ("id", "category", "question"), k))
        _insert(con, "golden_set", [{k: q.get(k) for k in keys} for q in questions])
        con.commit()
    finally:
        con.close()
    tmp.replace(target)


def explorer_db() -> Path:
    """The non-SQL files as SQLite, rebuilt when any source file is newer."""
    newest = max(p.stat().st_mtime for p in _sources())
    with _build_lock:
        if not EXPLORER_PATH.exists() or EXPLORER_PATH.stat().st_mtime < newest:
            with span("data.build_explorer"):
                EXPLORER_PATH.parent.mkdir(parents=True, exist_ok=True)
                _build(EXPLORER_PATH)
    return EXPLORER_PATH


def _authorize(action: int, *_: Any) -> int:
    return sqlite3.SQLITE_OK if action in _ALLOWED else sqlite3.SQLITE_DENY


def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(f"{explorer_db().as_uri()}?mode=ro", uri=True, check_same_thread=False)
    con.execute("ATTACH DATABASE ? AS cmms", (f"{cmms_path().as_uri()}?mode=ro",))
    con.execute("PRAGMA query_only = ON")
    con.set_authorizer(_authorize)
    return con


def run_query(sql: str) -> dict[str, Any]:
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise QueryError("Type a SELECT query.")
    if ";" in sql:
        raise QueryError("One statement at a time.")
    with span("data.query", chars=len(sql)) as s:
        con = _connect()
        start = time.monotonic()
        con.set_progress_handler(lambda: int(time.monotonic() - start > TIME_BUDGET_S), 10_000)
        try:
            cur = con.execute(sql)
            if cur.description is None:
                raise QueryError("Only SELECT queries are allowed here.")
            columns = [c[0] for c in cur.description]
            rows = cur.fetchmany(MAX_ROWS + 1)
        except sqlite3.DatabaseError as e:
            msg = str(e)
            if "interrupted" in msg:
                msg = f"Stopped after {TIME_BUDGET_S:.0f} s. Add a WHERE or LIMIT."
            elif "not authorized" in msg:
                msg = "Read-only: only SELECT queries are allowed here."
            s.set_attribute("fieldops.error", msg)
            raise QueryError(msg) from e
        finally:
            con.close()
        truncated = len(rows) > MAX_ROWS
        rows = rows[:MAX_ROWS]
        s.set_attribute("fieldops.rows", len(rows))
        return {
            "columns": columns,
            "rows": [list(r) for r in rows],
            "truncated": truncated,
            "ms": round((time.monotonic() - start) * 1000, 1),
        }


def tables() -> list[dict[str, Any]]:
    with span("data.tables"):
        con = _connect()
        con.set_authorizer(None)  # PRAGMA table_info is a read, but the authorizer reports it as a pragma
        try:
            out = []
            for name, desc in DESCRIPTIONS.items():
                schema = "cmms." if name in CMMS_TABLES else ""
                cols = [r[1] for r in con.execute(f"PRAGMA {schema}table_info({name})")]
                count = con.execute(f"SELECT count(*) FROM {schema}{name}").fetchone()[0]  # noqa: S608 - fixed names
                source = "CMMS (SQLite)" if schema else "generated files"
                out.append({"name": name, "description": desc, "columns": cols, "rows": count, "source": source})
            return out
        finally:
            con.close()
