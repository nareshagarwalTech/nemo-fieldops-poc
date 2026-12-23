"""Mock CMMS in SQLite. Every query runs in its own span.

There is deliberately no function here that approves a work order; approval lives in the API (planner role only).
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.tracing import current_trace_id, run_id_var, span
from packs.fieldops.paths import cmms_path

AWAITING_APPROVAL = "awaiting_approval"


def connect(path: Path | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(path or cmms_path())
    con.row_factory = sqlite3.Row
    return con


def query(con: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with span("db.query", statement=sql.split()[0].upper(), table=_table(sql)) as s:
        rows = [dict(r) for r in con.execute(sql, params).fetchall()]
        s.set_attribute("fieldops.rows", len(rows))
        return rows


def _table(sql: str) -> str:
    words = sql.replace("\n", " ").split()
    for kw in ("FROM", "INTO", "UPDATE"):
        if kw in (w.upper() for w in words):
            i = [w.upper() for w in words].index(kw)
            return words[i + 1] if i + 1 < len(words) else ""
    return ""


def get_asset(con: sqlite3.Connection, asset_id: str) -> dict[str, Any] | None:
    rows = query(
        con,
        "SELECT a.*, c.label, c.asset_type, c.loto_required, c.permit FROM assets a "
        "JOIN equipment_classes c USING (equipment_class) WHERE a.asset_id = ?",
        (asset_id,),
    )
    return rows[0] if rows else None


def work_history(con: sqlite3.Connection, asset_id: str, include_class: bool = True, limit: int = 15) -> dict[str, Any]:
    asset = get_asset(con, asset_id)
    if asset is None:
        return {"error": f"unknown asset {asset_id}"}
    own = query(
        con,
        "SELECT wo_id, asset_id, title, type, failure_mode, problem_code, cause_code, remedy_code, priority, "
        "opened, labour_hours, parts_used, technician_notes FROM work_orders "
        "WHERE asset_id = ? AND type = 'corrective' AND status = 'closed' ORDER BY opened DESC",
        (asset_id,),
    )
    result: dict[str, Any] = {
        "asset": {k: asset[k] for k in ("asset_id", "name", "equipment_class", "model", "criticality")},
        "corrective_count": len(own),
        "failure_mode_counts": dict(Counter(o["failure_mode"] for o in own).most_common()),
        "recent": [_slim(o) for o in own[:limit]],
    }
    if include_class:
        peers = query(
            con,
            "SELECT w.failure_mode, w.asset_id FROM work_orders w JOIN assets a USING (asset_id) "
            "WHERE a.equipment_class = ? AND w.asset_id != ? AND w.type = 'corrective' AND w.status = 'closed'",
            (asset["equipment_class"], asset_id),
        )
        result["class_failure_mode_counts"] = dict(Counter(p["failure_mode"] for p in peers).most_common())
    return result


def _slim(o: dict[str, Any]) -> dict[str, Any]:
    o = dict(o)
    o["parts_used"] = json.loads(o["parts_used"] or "[]")
    return o


def parts_for(
    con: sqlite3.Connection, asset_id: str | None = None, part_nos: list[str] | None = None, keyword: str | None = None
) -> list[dict[str, Any]]:
    sql, params = "SELECT * FROM parts WHERE 1=1", []
    if asset_id:
        sql += " AND equipment_class = (SELECT equipment_class FROM assets WHERE asset_id = ?)"
        params.append(asset_id)
    if part_nos:
        sql += f" AND part_no IN ({','.join('?' * len(part_nos))})"
        params.extend(part_nos)
    if keyword:
        sql += " AND lower(description) LIKE ?"
        params.append(f"%{keyword.lower()}%")
    rows = query(con, sql + " ORDER BY part_no", tuple(params))
    for r in rows:
        r["available"] = r["stock"] > 0
    return rows


def insert_draft(con: sqlite3.Connection, draft: dict[str, Any]) -> str:
    """Insert a drafted work order. Status is always awaiting_approval; callers cannot choose it."""
    row = query(con, "SELECT COALESCE(MAX(CAST(SUBSTR(wo_id, 4) AS INTEGER)), 24000) AS n FROM work_orders")[0]
    wo_id = f"WO-{row['n'] + 1}"
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with span("db.query", statement="INSERT", table="work_orders"):
        con.execute(
            "INSERT INTO work_orders (wo_id, asset_id, title, type, failure_mode, problem_code, cause_code, "
            "remedy_code, "
            "priority, opened, parts_used, technician_notes, status, run_id, trace_id, procedure_steps, loto_required, "
            "permit, estimated_hours, created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                wo_id,
                draft["asset_id"],
                draft["title"],
                "corrective",
                draft.get("failure_mode"),
                draft["problem_code"],
                draft.get("cause_code"),
                draft.get("remedy_code"),
                draft["priority"],
                now,
                json.dumps(draft.get("parts", [])),
                draft.get("summary", ""),
                AWAITING_APPROVAL,
                run_id_var.get(),
                current_trace_id(),
                json.dumps(draft["procedure_steps"]),
                int(draft["loto_required"]),
                draft.get("permit"),
                draft["estimated_hours"],
                "copilot",
            ),
        )
        con.commit()
    return wo_id
