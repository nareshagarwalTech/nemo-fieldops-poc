"""Telemetry access over the generated CSV: windowed stats, trend, flat-line detection and alarm limits."""

from __future__ import annotations

import csv
import json
import statistics
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.tracing import span
from packs.fieldops.paths import data_dir

SIGNALS = ("pressure", "temperature", "vibration", "flow")
UNITS = {"pressure": "bar", "temperature": "degC", "vibration": "mm/s RMS", "flow": "m3/h"}


@lru_cache(maxsize=4)
def _limits(path: str) -> dict[str, Any]:
    """Alarm limits written by data/generate.py from the same catalog that writes the manuals."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, list[dict[str, Any]]]:
    rows: dict[str, list[dict[str, Any]]] = {}
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.setdefault(r["asset_id"], []).append(
                {"timestamp": r["timestamp"], **{s: float(r[s]) for s in SIGNALS}}
            )
    return rows


def _parse(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")


def series(asset_id: str, hours: int | None = None, csv_path: Path | None = None) -> list[dict[str, Any]]:
    rows = _load(str(csv_path or data_dir() / "telemetry.csv")).get(asset_id, [])
    if hours is None or not rows:
        return rows
    cutoff = _parse(rows[-1]["timestamp"]) - timedelta(hours=hours - 1)
    return [r for r in rows if _parse(r["timestamp"]) >= cutoff]


def summary(
    asset_id: str, hours: int = 72, signals: list[str] | None = None, csv_path: Path | None = None
) -> dict[str, Any]:
    with span("telemetry.summary", asset_id=asset_id, hours=hours) as s:
        rows = series(asset_id, hours, csv_path)
        if not rows:
            return {"error": f"no telemetry for asset {asset_id}"}
        full = series(asset_id, None, csv_path)
        baseline = full[: len(full) // 2]
        limits = _limits(str(data_dir() / "telemetry_limits.json")).get(asset_id, {})
        out: dict[str, Any] = {
            "asset_id": asset_id,
            "window_hours": hours,
            "from": rows[0]["timestamp"],
            "to": rows[-1]["timestamp"],
            "signals": {},
        }
        for sig in signals or list(SIGNALS):
            vals = [r[sig] for r in rows]
            base = [r[sig] for r in baseline]
            n = len(vals)
            xbar = (n - 1) / 2
            slope = sum((i - xbar) * (v - statistics.fmean(vals)) for i, v in enumerate(vals)) / max(
                1e-9, sum((i - xbar) ** 2 for i in range(n))
            )
            longest_flat = run = 1
            for a, b in zip(vals, vals[1:], strict=False):
                run = run + 1 if a == b else 1
                longest_flat = max(longest_flat, run)
            info: dict[str, Any] = {
                "unit": UNITS[sig],
                "latest": vals[-1],
                "min": min(vals),
                "max": max(vals),
                "mean": round(statistics.fmean(vals), 2),
                "baseline_mean": round(statistics.fmean(base), 2),
                "baseline_sd": round(statistics.pstdev(base), 3),
                "trend_per_day": round(slope * 24, 3),
                "longest_flat_hours": longest_flat,
            }
            if sig in ("vibration", "temperature") and sig in limits:
                info["alarm"], info["trip"] = limits[sig]
            if sig == "pressure" and "pressure_low" in limits:
                info["alarm_low"], info["alarm_high"] = limits["pressure_low"], limits["pressure_high"]
            out["signals"][sig] = info
        step = max(1, len(rows) // 24)
        out["samples"] = [
            {"timestamp": r["timestamp"], **{k: r[k] for k in (signals or SIGNALS)}} for r in rows[::step]
        ]
        s.set_attribute("fieldops.points", len(rows))
        return out


def anomalies(asset_id: str) -> list[dict[str, Any]]:
    """Labelled anomaly windows for an asset (the chart draws them as bands). The true failure mode is eval-only."""
    import csv

    path = data_dir() / "anomaly_labels.csv"
    if not path.exists():
        return []
    with path.open() as f:
        return [
            {k: r[k] for k in ("anomaly_id", "signal", "type", "start", "end")}
            for r in csv.DictReader(f)
            if r["asset_id"] == asset_id
        ]
