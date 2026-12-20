"""Generators: same seed gives identical output; shapes match the spec."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
from pathlib import Path

import generate


def _digest(d: Path) -> dict[str, str]:
    out = {}
    for p in sorted(d.rglob("*")):
        if p.is_file() and p.suffix != ".sqlite":
            out[str(p.relative_to(d))] = hashlib.sha256(p.read_bytes()).hexdigest()
    con = sqlite3.connect(d / "cmms.sqlite")
    out["cmms.sqlite(dump)"] = hashlib.sha256("\n".join(con.iterdump()).encode()).hexdigest()
    con.close()
    return out


def test_same_seed_identical(tmp_path: Path) -> None:
    generate.generate(7, tmp_path / "a")
    generate.generate(7, tmp_path / "b")
    assert _digest(tmp_path / "a") == _digest(tmp_path / "b")


def test_different_seed_differs(tmp_path: Path) -> None:
    generate.generate(7, tmp_path / "a")
    generate.generate(8, tmp_path / "b")
    assert _digest(tmp_path / "a")["telemetry.csv"] != _digest(tmp_path / "b")["telemetry.csv"]


def test_manuals_shape(dataset: Path) -> None:
    manuals = sorted((dataset / "manuals").glob("*.md"))
    assert 15 <= len(manuals) <= 25
    for m in manuals:
        raw = m.read_text()
        body = re.sub(r"^---.*?---", "", raw, flags=re.S)
        assert 300 <= len(body.split()) <= 800, m.name
        for section in (
            "Overview",
            "Normal operating ranges",
            "Alarm thresholds",
            "Inspection steps",
            "Lockout/tagout",
            "Escalation",
        ):
            assert f". {section}\n" in raw, (m.name, section)


def test_telemetry_and_labels(dataset: Path) -> None:
    rows = list(csv.DictReader((dataset / "telemetry.csv").open()))
    assert len(rows) == 5 * 30 * 24
    labels = list(csv.DictReader((dataset / "anomaly_labels.csv").open()))
    assert len(labels) == 6
    assert {lb["type"] for lb in labels} == {"drift", "spike", "stuck"}
    alerts = json.loads((dataset / "alerts.json").read_text())
    assert any(a["asset_id"] == "C-104" and "drifting up for 3 days" in a["message"] for a in alerts)


def test_cmms_shape_and_repeats(dataset: Path) -> None:
    con = sqlite3.connect(dataset / "cmms.sqlite")
    n = con.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0]
    assert 150 <= n <= 200
    assert 28 <= con.execute("SELECT COUNT(*) FROM parts").fetchone()[0] <= 32
    span = con.execute("SELECT MIN(opened), MAX(opened) FROM work_orders").fetchone()
    assert span[0] < "2025-03-01" and span[1] > "2026-09-01"
    # Repeat failures line up with the injected anomalies: the anomaly's mode is the asset's most common failure.
    for asset, mode in [
        ("C-104", "bearing_wear"),
        ("P-207", "mechanical_seal_leak"),
        ("M-310", "vibration_sensor_fault"),
        ("C-108", "valve_leakage"),
        ("P-211", "cavitation"),
    ]:
        top = con.execute(
            "SELECT failure_mode, COUNT(*) c FROM work_orders WHERE asset_id=? AND type='corrective' "
            "GROUP BY failure_mode ORDER BY c DESC LIMIT 1",
            (asset,),
        ).fetchone()
        assert top[0] == mode, (asset, top)
