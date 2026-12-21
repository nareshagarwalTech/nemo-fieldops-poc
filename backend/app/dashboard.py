"""Role dashboards: the KPIs each role watches and the actions waiting for it, computed from the synthetic data.

Read-only. Every number comes from the CMMS working copy, the run store, alerts.json and the telemetry, so the
dashboard moves as soon as a run drafts a work order or a planner decides one.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from typing import Any, Literal

from app import store
from tools import cmms, telemetry
from tools.paths import data_dir
from tools.tracing import span

Role = Literal["technician", "planner"]
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
LOW_STOCK = 1  # at or below this many on hand, a part is flagged
REPEAT_WINDOW_DAYS = 365


def _ts(s: str) -> datetime:
    s = s.replace("Z", "+00:00")
    d = datetime.fromisoformat(s if "T" in s else f"{s}T00:00:00+00:00")
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _hours_since(s: str | None, now: datetime) -> float | None:
    return None if not s else round((now - _ts(s)).total_seconds() / 3600, 1)


def asset_states() -> list[dict[str, Any]]:
    """Latest reading per asset against its alarm limits: ok, alarm or trip, with the signals that crossed."""
    limits = json.loads((data_dir() / "telemetry_limits.json").read_text())
    out = []
    with cmms.connect() as con:
        assets = cmms.query(con, "SELECT asset_id, name FROM assets ORDER BY asset_id")
    for a in assets:
        rows = telemetry.series(a["asset_id"], None)
        if not rows:
            continue
        last, lim = rows[-1], limits.get(a["asset_id"], {})
        crossed: list[dict[str, Any]] = []
        for sig in ("vibration", "temperature"):
            if sig in lim:
                alarm, trip = lim[sig]
                level = "trip" if last[sig] >= trip else "alarm" if last[sig] >= alarm else None
                if level:
                    crossed.append({"signal": sig, "value": last[sig], "limit": alarm, "level": level})
        p = last["pressure"]
        if ("pressure_low" in lim and p < lim["pressure_low"]) or ("pressure_high" in lim and p > lim["pressure_high"]):
            bound = lim["pressure_low"] if p < lim.get("pressure_low", p) else lim["pressure_high"]
            crossed.append({"signal": "pressure", "value": p, "limit": bound, "level": "alarm"})
        state = "trip" if any(c["level"] == "trip" for c in crossed) else "alarm" if crossed else "ok"
        out.append({**a, "state": state, "crossed": crossed, "as_of": last["timestamp"], "focus": _focus(rows, lim)})
    return out


SIGNAL_UNITS = {"vibration": "mm/s", "temperature": "degC", "pressure": "bar", "flow": "m3/h"}
TREND_HOURS = 72


def _focus(rows: list[dict[str, Any]], lim: dict[str, Any]) -> dict[str, Any] | None:
    """The signal closest to its alarm limit (latest / alarm for high limits), with the last 72 hours for a sparkline.
    `pct_of_alarm` is that ratio as a percent: a plain reading of the data, not a model score."""
    best: dict[str, Any] | None = None
    last = rows[-1]
    for sig in ("vibration", "temperature"):
        if sig in lim and lim[sig][0]:
            pct = round(100 * last[sig] / lim[sig][0])
            if best is None or pct > best["pct_of_alarm"]:
                best = {"signal": sig, "alarm": lim[sig][0], "trip": lim[sig][1], "pct_of_alarm": pct}
    if best is None:
        return None
    sig = best["signal"]
    return {
        **best,
        "unit": SIGNAL_UNITS[sig],
        "latest": last[sig],
        "points": [round(r[sig], 2) for r in rows[-TREND_HOURS:]],
    }


def _alerts(now: datetime) -> list[dict[str, Any]]:
    alerts = json.loads((data_dir() / "alerts.json").read_text())
    with store.connect() as con:
        runs = [dict(r) for r in con.execute("SELECT run_id, question, status FROM runs WHERE kind = 'investigate'")]
    for a in alerts:
        mine = [r for r in runs if a["alert_id"] in (r["question"] or "")]
        a["investigations"] = len(mine)
        a["last_run_id"] = mine[-1]["run_id"] if mine else None
        a["age_hours"] = _hours_since(a["raised_at"], now)
    open_ = [a for a in alerts if a.get("status", "open") == "open"]
    return sorted(open_, key=lambda a: (SEVERITY_ORDER.get(a["severity"], 9), a["raised_at"]))


def _slim_wo(r: dict[str, Any], now: datetime) -> dict[str, Any]:
    keys = ("wo_id", "asset_id", "title", "priority", "status", "opened", "failure_mode", "run_id", "approved_by")
    return {**{k: r.get(k) for k in keys}, "age_hours": _hours_since(r.get("opened"), now)}


def technician(now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    with span("dashboard.technician"):
        alerts = _alerts(now)
        states = asset_states()
        with cmms.connect() as con:
            drafts = cmms.query(
                con, "SELECT * FROM work_orders WHERE status = ? ORDER BY opened DESC", (cmms.AWAITING_APPROVAL,)
            )
            ready = cmms.query(con, "SELECT * FROM work_orders WHERE status = 'approved' ORDER BY approved_at DESC")
        return {
            "role": "technician",
            "kpis": {
                "open_alerts": len(alerts),
                "high_alerts": sum(a["severity"] == "high" for a in alerts),
                "not_investigated": sum(a["investigations"] == 0 for a in alerts),
                "assets_in_alarm": sum(s["state"] != "ok" for s in states),
                "assets": len(states),
                "drafts_waiting": len(drafts),
                "ready_to_work": len(ready),
            },
            "alerts": alerts,
            "assets": states,
            "ready": [_slim_wo(r, now) for r in ready[:20]],
            "drafts": [_slim_wo(r, now) for r in drafts[:20]],
        }


def planner(now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    with span("dashboard.planner"):
        with cmms.connect() as con:
            drafts = cmms.query(
                con, "SELECT * FROM work_orders WHERE status = ? ORDER BY opened ASC", (cmms.AWAITING_APPROVAL,)
            )
            log = cmms.query(con, "SELECT l.*, w.opened FROM approval_log l JOIN work_orders w USING (wo_id)")
            history = cmms.query(
                con,
                "SELECT w.asset_id, a.name, w.failure_mode, w.opened FROM work_orders w JOIN assets a USING (asset_id) "
                "WHERE w.failure_mode IS NOT NULL",
            )
            low = cmms.query(
                con, "SELECT * FROM parts WHERE stock <= ? ORDER BY stock, lead_time_days DESC", (LOW_STOCK,)
            )
        week = [r for r in log if (now - _ts(r["at"])).days < 7]
        decide_h = [(_ts(r["at"]) - _ts(r["opened"])).total_seconds() / 3600 for r in log if r.get("opened")]
        recent = [h for h in history if (now - _ts(h["opened"])).days <= REPEAT_WINDOW_DAYS]
        repeats = Counter((h["asset_id"], h["name"], h["failure_mode"]) for h in recent)
        ages = [a for a in (_hours_since(d["opened"], now) for d in drafts) if a is not None]
        needs_parts = {
            p["part_no"] if isinstance(p, dict) else p for d in drafts for p in json.loads(d.get("parts_used") or "[]")
        }
        return {
            "role": "planner",
            "kpis": {
                "awaiting_approval": len(drafts),
                "oldest_draft_hours": max(ages) if ages else None,
                "approved_7d": sum(r["decision"] == "approved" for r in week),
                "rejected_7d": sum(r["decision"] == "rejected" for r in week),
                "median_hours_to_decide": round(sorted(decide_h)[len(decide_h) // 2], 1) if decide_h else None,
                "repeat_failures": sum(1 for n in repeats.values() if n >= 3),
                "parts_low": len(low),
            },
            "awaiting": [_slim_wo(d, now) for d in drafts],
            "decisions": sorted(log, key=lambda r: r["at"], reverse=True)[:10],
            "repeat_failures": [
                {"asset_id": a, "name": n, "failure_mode": f, "count": c}
                for (a, n, f), c in repeats.most_common()
                if c >= 3
            ],
            "parts_low": [{**p, "needed_by_draft": p["part_no"] in needs_parts} for p in low],
            "repeat_window_days": REPEAT_WINDOW_DAYS,
            "low_stock_at": LOW_STOCK,
        }


def for_role(role: Role) -> dict[str, Any]:
    return planner() if role == "planner" else technician()
