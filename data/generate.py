"""Seeded synthetic data for FieldOps Copilot. Same seed, same bytes.

Usage: python data/generate.py [--seed 14224]
Writes data/generated/{manuals/, telemetry.csv, anomaly_labels.csv, alerts.json, cmms_seed.json, cmms.sqlite}.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from catalog import (
    ASSETS,
    CAUSE_CODES,
    EQUIPMENT_CLASSES,
    FAILURE_MODES,
    PROBLEM_CODES,
    REMEDY_CODES,
    TELEMETRY,
)
from gen_manuals import write_manuals

DEFAULT_SEED = 14224
OUT = Path(__file__).resolve().parent / "generated"
T0 = datetime(2026, 11, 20, tzinfo=UTC)
HOURS = 30 * 24

# Six injected anomalies. Hours are offsets from T0. true_failure_mode refers to catalog.FAILURE_MODES ids.
ANOMALIES = [
    {"anomaly_id": "AN-1", "asset_id": "C-104", "signal": "vibration", "type": "drift", "start": 648, "end": 719,
     "true_failure_mode": "bearing_wear"},
    {"anomaly_id": "AN-2", "asset_id": "P-207", "signal": "temperature", "type": "spike", "start": 430, "end": 436,
     "true_failure_mode": "mechanical_seal_leak"},
    {"anomaly_id": "AN-3", "asset_id": "M-310", "signal": "vibration", "type": "stuck", "start": 520, "end": 600,
     "true_failure_mode": "vibration_sensor_fault"},
    {"anomaly_id": "AN-4", "asset_id": "C-108", "signal": "pressure", "type": "drift", "start": 230, "end": 380,
     "true_failure_mode": "valve_leakage"},
    {"anomaly_id": "AN-5", "asset_id": "P-211", "signal": "flow", "type": "spike", "start": 610, "end": 640,
     "true_failure_mode": "cavitation"},
    {"anomaly_id": "AN-6", "asset_id": "C-104", "signal": "temperature", "type": "spike", "start": 190, "end": 193,
     "true_failure_mode": "surge"},
]


def _ts(hour: int) -> str:
    return (T0 + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%M:%SZ")


def gen_telemetry(rng: random.Random) -> list[dict]:
    rows = []
    for asset_id, spec in TELEMETRY.items():
        stuck_value = None
        for h in range(HOURS):
            load = 1.0 + 0.02 * ((h % 24) - 12) / 12  # mild daily load cycle
            r = {"timestamp": _ts(h), "asset_id": asset_id}
            for sig in ("pressure", "temperature", "vibration", "flow"):
                mean, sd = spec[sig]
                r[sig] = mean * (load if sig in ("flow", "vibration") else 1.0) + rng.gauss(0, sd)
            for an in ANOMALIES:
                if an["asset_id"] != asset_id or not (an["start"] <= h <= an["end"]):
                    continue
                k = (h - an["start"]) / max(1, an["end"] - an["start"])
                if an["anomaly_id"] == "AN-1":
                    r["vibration"] += 5.2 * k
                    r["temperature"] += 4.0 * k
                elif an["anomaly_id"] == "AN-2":
                    r["temperature"] += 22.0
                    r["flow"] -= 18.0
                elif an["anomaly_id"] == "AN-3":
                    if stuck_value is None:
                        stuck_value = round(r["vibration"], 2)
                    r["vibration"] = stuck_value
                elif an["anomaly_id"] == "AN-4":
                    r["pressure"] -= 5.5 * k
                    r["temperature"] += 6.0 * k
                elif an["anomaly_id"] == "AN-5":
                    r["flow"] -= rng.choice([0.0, 35.0, 60.0])
                    r["vibration"] += 1.6 + rng.random() * 1.2
                elif an["anomaly_id"] == "AN-6":
                    r["temperature"] += 16.0
                    r["flow"] -= 220.0
            for sig in ("pressure", "temperature", "vibration", "flow"):
                r[sig] = round(r[sig], 2)
            rows.append(r)
    return rows


def gen_alerts(telemetry: list[dict]) -> list[dict]:
    by_asset: dict[str, list[dict]] = {}
    for r in telemetry:
        by_asset.setdefault(r["asset_id"], []).append(r)
    msgs = {
        "AN-1": "C-104 vibration drifting up for 3 days (now {v} mm/s RMS, alarm 7.1)",
        "AN-2": "P-207 seal chamber temperature spike to {v} degC (alarm 75)",
        "AN-3": "M-310 vibration reading unchanged at {v} mm/s RMS for over 24 hours",
        "AN-4": "C-108 discharge pressure falling for 6 days (now {v} bar, low alarm 57)",
        "AN-5": "P-211 erratic flow with drops to {v} m3/h and rising vibration",
        "AN-6": "C-104 discharge temperature spike to {v} degC with flow drop",
    }
    alerts = []
    for i, an in enumerate(ANOMALIES, 1):
        rows = by_asset[an["asset_id"]]
        window = rows[an["start"] : an["end"] + 1]
        sig = an["signal"]
        if an["anomaly_id"] in ("AN-5",):
            value = min(r[sig] for r in window)
        elif an["anomaly_id"] == "AN-4":
            value = window[-1][sig]
        elif an["anomaly_id"] == "AN-3":
            value = window[0][sig]
        else:
            value = max(r[sig] for r in window)
        raised = an["end"] if an["anomaly_id"] in ("AN-1", "AN-3", "AN-4") else an["start"]
        alerts.append({
            "alert_id": f"ALT-{1000 + i}",
            "asset_id": an["asset_id"],
            "signal": sig,
            "raised_at": _ts(raised),
            "severity": "high" if an["anomaly_id"] in ("AN-1", "AN-2", "AN-6") else "medium",
            "message": msgs[an["anomaly_id"]].format(v=round(value, 1)),
            "window_start": _ts(an["start"]),
            "window_end": _ts(an["end"]),
            "status": "open" if an["anomaly_id"] in ("AN-1", "AN-3", "AN-5") else "closed",
        })
    alerts.sort(key=lambda a: a["raised_at"], reverse=True)
    return alerts


PARTS = [
    # part_no, description, equipment_class, stock, lead_time_days, location
    ("PT-CX-BRG-NDE", "Journal bearing kit, non-drive end, CX-400", "centrifugal_compressor", 1, 28, "Main store A3"),
    ("PT-CX-BRG-DE", "Journal bearing kit, drive end, CX-400", "centrifugal_compressor", 2, 28, "Main store A3"),
    ("PT-CX-THR", "Thrust bearing pad set, CX-400", "centrifugal_compressor", 1, 35, "Main store A3"),
    ("PT-CX-DGS", "Dry gas seal cartridge, CX-400", "centrifugal_compressor", 0, 70, "Vendor consignment"),
    ("PT-CX-OILF", "Lube oil filter element, CX-400", "centrifugal_compressor", 12, 7, "Main store B1"),
    ("PT-CX-CPL", "Coupling disc pack, CX-400", "centrifugal_compressor", 1, 21, "Main store A4"),
    ("PT-RC-SVLV", "Suction valve assembly, RC-220", "reciprocating_compressor", 4, 14, "Main store C2"),
    ("PT-RC-DVLV", "Discharge valve assembly, RC-220", "reciprocating_compressor", 3, 14, "Main store C2"),
    ("PT-RC-RING", "Piston ring set, RC-220", "reciprocating_compressor", 2, 21, "Main store C2"),
    ("PT-RC-RIDER", "Rider band set, RC-220", "reciprocating_compressor", 2, 21, "Main store C2"),
    ("PT-RC-PACK", "Rod packing set, RC-220", "reciprocating_compressor", 1, 30, "Main store C3"),
    ("PT-PX-MSEAL", "Mechanical seal cartridge, PX-150", "centrifugal_pump", 0, 21, "Vendor consignment"),
    ("PT-PX-MSEAL-180", "Mechanical seal cartridge, PX-180", "centrifugal_pump", 2, 21, "Main store D1"),
    ("PT-PX-BRG", "Bearing set (radial and thrust), PX series", "centrifugal_pump", 3, 10, "Main store D1"),
    ("PT-PX-IMP150", "Impeller, PX-150", "centrifugal_pump", 1, 42, "Main store D2"),
    ("PT-PX-IMP180", "Impeller, PX-180", "centrifugal_pump", 0, 42, "Vendor consignment"),
    ("PT-PX-WRING", "Wear ring pair, PX series", "centrifugal_pump", 4, 14, "Main store D2"),
    ("PT-PX-STRN", "Suction strainer basket, PX series", "centrifugal_pump", 3, 7, "Main store D3"),
    ("PT-PX-FLUSH", "Seal flush orifice and strainer kit, PX series", "centrifugal_pump", 5, 7, "Main store D3"),
    ("PT-MX-BRG", "Motor bearing pair, MX-75", "electric_motor", 2, 10, "Electrical store E1"),
    ("PT-MX-VIBS", "Vibration transmitter, 4-20 mA, MX-75 mount", "electric_motor", 3, 5, "Instrument store I2"),
    ("PT-MX-CBL", "Sensor cable and connector, M12, 10 m", "electric_motor", 6, 3, "Instrument store I2"),
    ("PT-MX-FAN", "Cooling fan, MX-75", "electric_motor", 1, 14, "Electrical store E1"),
    ("PT-MX-RTD", "Winding RTD, PT100", "electric_motor", 4, 5, "Instrument store I1"),
    ("PT-VX-TRIM", "Trim set (plug and seat), VX-30", "control_valve", 1, 35, "Main store F1"),
    ("PT-VX-PACK", "Stem packing kit, VX-30", "control_valve", 5, 7, "Main store F1"),
    ("PT-VX-POS", "Digital positioner, VX-30", "control_valve", 1, 21, "Instrument store I3"),
    ("PT-SX-DEM", "Demister pad, SX-12", "separator", 1, 28, "Main store G1"),
    ("PT-SX-LT", "Level transmitter (displacer), SX-12", "separator", 1, 21, "Instrument store I3"),
    ("PT-SX-GSKT", "Manway gasket set, SX-12", "separator", 6, 7, "Main store G1"),
]

# Parts used by each failure-mode remedy.
MODE_PARTS = {
    "bearing_wear": ["PT-CX-BRG-NDE", "PT-CX-OILF"], "rotor_imbalance": [], "misalignment": ["PT-CX-CPL"],
    "surge": [], "seal_oil_leak": ["PT-CX-DGS"],
    "valve_leakage": ["PT-RC-DVLV"], "ring_wear": ["PT-RC-RING"], "rider_band_wear": ["PT-RC-RIDER"],
    "mechanical_seal_leak": ["PT-PX-MSEAL", "PT-PX-FLUSH"], "cavitation": ["PT-PX-STRN"],
    "impeller_wear": ["PT-PX-WRING"], "pump_bearing_failure": ["PT-PX-BRG"],
    "vibration_sensor_fault": ["PT-MX-VIBS", "PT-MX-CBL"], "winding_overheat": ["PT-MX-FAN"],
    "motor_bearing_failure": ["PT-MX-BRG"], "stiction": ["PT-VX-PACK"], "seat_leakage": ["PT-VX-TRIM"],
    "level_instrument_fault": ["PT-SX-LT"], "demister_fouling": ["PT-SX-DEM"],
}

REMEDY_FOR = {
    "bearing_wear": "RPL", "rotor_imbalance": "SVC", "misalignment": "ADJ", "surge": "CAL", "seal_oil_leak": "RPL",
    "valve_leakage": "RPL", "ring_wear": "RPL", "rider_band_wear": "RPL", "mechanical_seal_leak": "RPL",
    "cavitation": "SVC", "impeller_wear": "OVH", "pump_bearing_failure": "RPL", "vibration_sensor_fault": "RPL",
    "winding_overheat": "SVC", "motor_bearing_failure": "RPL", "stiction": "RPR", "seat_leakage": "RPL",
    "level_instrument_fault": "CAL", "demister_fouling": "RPL",
}

NOTE_TEMPLATES = {
    "bearing_wear": ["nde brg vib {v} mm/s & climbing, oil had white metal. replaced nde brg kit, flushed oil. run test ok",
                     "brg temp up + vib trend up ~3 days. swapped nde journal brg, clearance was 0.21mm (limit .15). ok now",
                     "high vib nde horiz. spectrum showed subsync. changed brg. NOTE recurring on this unit"],
    "rotor_imbalance": ["1x vib up w/ load. borescope - fouling on impeller eye. online wash done, vib back to 3.1"],
    "misalignment": ["axial vib high after coupling work. laser align, was 0.3mm off. corrected"],
    "surge": ["surge event, disch temp spiked. anti surge vlv V-402 slow to open. recal positioner, stroke test ok"],
    "seal_oil_leak": ["primary vent flow hi. seal gas filter dp high, changed elem. monitor"],
    "valve_leakage": ["disch press dropping, cyl 2 HE disch vlv cover {t}C hotter than others. replaced vlv. press back",
                      "falling disch pressure over week. IR check found leaking disch valve cyl 1. swapped"],
    "ring_wear": ["capacity down, blowby high. rings worn. replaced ring set cyl 1+2"],
    "rider_band_wear": ["rod drop 0.4mm over baseline. replaced rider bands"],
    "mechanical_seal_leak": ["seal leaking at gland, seal chamber temp {t}C. flush line strainer blocked!! changed seal + cleaned flush",
                             "temp spike on seal, dripping. replaced mech seal cartridge. flush orifice partly plugged",
                             "seal fail again (3rd this yr?). replaced. recommend flush plan review"],
    "cavitation": ["noisy pump, flow jumping. suction strainer dp high. cleaned strainer, raised tank lvl setpoint",
                   "crackling sound + erratic flow. low suction press. cleaned strainer"],
    "impeller_wear": ["perf test 8% below curve. wear rings open. replaced rings"],
    "pump_bearing_failure": ["brg defect tones on envelope spectrum. replaced brgs"],
    "vibration_sensor_fault": ["vib reading flat at same value all day. portable meter showed 2.1 vs 1.83 online. replaced transmitter",
                               "vib signal frozen. connector corroded, replaced cable + connector. reading live again"],
    "winding_overheat": ["winding temp hi. cooling fins blocked w/ dust. cleaned, temp down 12C"],
    "motor_bearing_failure": ["motor brg noisy, overgreased. replaced brgs, set grease interval"],
    "stiction": ["loop cycling, valve sticking. repacked stem, bump test ok"],
    "seat_leakage": ["passing when closed. replaced trim"],
    "level_instrument_fault": ["LT not matching glass. flushed displacer chamber, recal"],
    "demister_fouling": ["dp across vessel high, carryover. replaced demister pad"],
}

# Seeded repeat failures that line up with the telemetry anomalies: asset -> (mode, count).
REPEATS = {
    "C-104": [("bearing_wear", 4), ("surge", 2), ("rotor_imbalance", 1), ("misalignment", 1)],
    "P-207": [("mechanical_seal_leak", 5), ("cavitation", 1), ("impeller_wear", 1)],
    "M-310": [("vibration_sensor_fault", 3), ("motor_bearing_failure", 1)],
    "C-108": [("valve_leakage", 4), ("ring_wear", 1), ("rider_band_wear", 1)],
    "P-211": [("cavitation", 3), ("pump_bearing_failure", 1)],
    "V-402": [("stiction", 2)],
    "S-501": [("level_instrument_fault", 1)],
}

PM_TASKS = {
    "centrifugal_compressor": ["quarterly vib survey", "lube oil sample", "oil filter change", "seal gas filter change"],
    "reciprocating_compressor": ["valve inspection", "rod drop check", "packing vent check", "oil change"],
    "centrifugal_pump": ["monthly vib route", "regrease brgs", "strainer clean", "alignment check"],
    "electric_motor": ["insulation resistance test", "regrease brgs", "cooling fin clean", "vib sensor check"],
    "control_valve": ["stroke test", "positioner calibration", "packing check"],
    "separator": ["level transmitter check", "drain valve check", "annual vessel inspection"],
}


def gen_work_orders(rng: random.Random) -> list[dict]:
    start, end = date(2025, 1, 6), date(2026, 12, 1)
    span = (end - start).days
    asset_cls = {a["asset_id"]: a["equipment_class"] for a in ASSETS}
    orders: list[dict] = []

    def add(asset_id: str, mode: dict | None, day: date, kind: str) -> None:
        cls = asset_cls[asset_id]
        if mode is not None:
            note = rng.choice(NOTE_TEMPLATES[mode["id"]]).format(v=round(rng.uniform(6.5, 9.5), 1), t=rng.randint(12, 30))
            problem, cause, remedy = mode["problem"], mode["cause"], REMEDY_FOR[mode["id"]]
            parts = MODE_PARTS[mode["id"]]
            hours = round(rng.uniform(3, 16) * 2) / 2
            priority = rng.choice([1, 2, 2]) if EQUIPMENT_CLASSES[cls]["asset_type"] in ("compressor",) else rng.choice([2, 2, 3])
            title = f"{asset_id} {mode['name']}"
            fm = mode["id"]
        else:
            task = rng.choice(PM_TASKS[cls])
            note = rng.choice(["done, no findings", "completed ok", "all readings normal", "done. minor leak tightened", "ok"])
            problem, cause, remedy, parts, fm = "", "", "CHK" if "check" in task or "test" in task else "SVC", [], None
            hours = round(rng.uniform(1, 4) * 2) / 2
            priority = 3
            title = f"{asset_id} PM: {task}"
        orders.append({
            "asset_id": asset_id, "title": title, "type": kind, "failure_mode": fm, "problem_code": problem,
            "cause_code": cause, "remedy_code": remedy, "priority": priority, "opened": day.isoformat(),
            "closed": (day + timedelta(days=rng.randint(0, 6))).isoformat(), "labour_hours": hours,
            "parts_used": parts, "technician_notes": note, "status": "closed",
        })

    modes_by_id = {m["id"]: m for ms in FAILURE_MODES.values() for m in ms}
    for asset_id, repeats in REPEATS.items():
        for mode_id, count in repeats:
            for _ in range(count):
                add(asset_id, modes_by_id[mode_id], start + timedelta(days=rng.randint(0, span)), "corrective")
    # Random corrective work across the fleet.
    # Random one-off corrective work, never on a mode already seeded as a repeat for that asset.
    used: set[tuple[str, str]] = set()
    for _ in range(14):
        a = rng.choice(ASSETS)
        seeded = {m for m, _ in REPEATS.get(a["asset_id"], [])}
        candidates = [
            m for m in FAILURE_MODES[a["equipment_class"]] if m["id"] not in seeded and (a["asset_id"], m["id"]) not in used
        ]
        if candidates:
            choice = rng.choice(candidates)
            used.add((a["asset_id"], choice["id"]))
            add(a["asset_id"], choice, start + timedelta(days=rng.randint(0, span)), "corrective")
    # Preventive maintenance fills the rest (about 175 in total).
    while len(orders) < 175:
        a = rng.choice(ASSETS)
        add(a["asset_id"], None, start + timedelta(days=rng.randint(0, span)), "preventive")
    orders.sort(key=lambda o: (o["opened"], o["asset_id"], o["title"]))
    for i, o in enumerate(orders, 1):
        o["wo_id"] = f"WO-{24000 + i}"
    return orders


def build_cmms(seed_data: dict, path: Path) -> None:
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE equipment_classes (equipment_class TEXT PRIMARY KEY, label TEXT, model TEXT, asset_type TEXT,
            loto_required INTEGER, permit TEXT);
        CREATE TABLE assets (asset_id TEXT PRIMARY KEY, name TEXT, equipment_class TEXT REFERENCES equipment_classes,
            model TEXT, site TEXT, installed TEXT, criticality TEXT);
        CREATE TABLE parts (part_no TEXT PRIMARY KEY, description TEXT, equipment_class TEXT, stock INTEGER,
            lead_time_days INTEGER, location TEXT);
        CREATE TABLE work_orders (wo_id TEXT PRIMARY KEY, asset_id TEXT REFERENCES assets, title TEXT, type TEXT,
            failure_mode TEXT, problem_code TEXT, cause_code TEXT, remedy_code TEXT, priority INTEGER, opened TEXT,
            closed TEXT, labour_hours REAL, parts_used TEXT, technician_notes TEXT, status TEXT,
            -- drafted-work-order fields (filled by draft_work_order; null for history)
            run_id TEXT, trace_id TEXT, procedure_steps TEXT, loto_required INTEGER, permit TEXT, estimated_hours REAL,
            created_by TEXT, approved_by TEXT, approved_at TEXT, decision_reason TEXT);
        CREATE TABLE approval_log (id INTEGER PRIMARY KEY AUTOINCREMENT, wo_id TEXT, decision TEXT, actor TEXT,
            role TEXT, at TEXT, reason TEXT, trace_id TEXT);
        CREATE TABLE codes (kind TEXT, code TEXT, description TEXT, PRIMARY KEY (kind, code));
        """
    )
    for cls, c in EQUIPMENT_CLASSES.items():
        con.execute("INSERT INTO equipment_classes VALUES (?,?,?,?,?,?)",
                    (cls, c["label"], c["model"], c["asset_type"], int(c["loto_required"]), c["permit"]))
    for a in seed_data["assets"]:
        con.execute("INSERT INTO assets VALUES (?,?,?,?,?,?,?)",
                    (a["asset_id"], a["name"], a["equipment_class"], a["model"], a["site"], a["installed"], a["criticality"]))
    for p in seed_data["parts"]:
        con.execute("INSERT INTO parts VALUES (?,?,?,?,?,?)",
                    (p["part_no"], p["description"], p["equipment_class"], p["stock"], p["lead_time_days"], p["location"]))
    for o in seed_data["work_orders"]:
        con.execute(
            "INSERT INTO work_orders (wo_id, asset_id, title, type, failure_mode, problem_code, cause_code, remedy_code, "
            "priority, opened, closed, labour_hours, parts_used, technician_notes, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (o["wo_id"], o["asset_id"], o["title"], o["type"], o["failure_mode"], o["problem_code"], o["cause_code"],
             o["remedy_code"], o["priority"], o["opened"], o["closed"], o["labour_hours"], json.dumps(o["parts_used"]),
             o["technician_notes"], o["status"]),
        )
    for kind, table in (("problem", PROBLEM_CODES), ("cause", CAUSE_CODES), ("remedy", REMEDY_CODES)):
        for code, desc in table.items():
            con.execute("INSERT INTO codes VALUES (?,?,?)", (kind, code, desc))
    con.commit()
    con.close()


def generate(seed: int = DEFAULT_SEED, out: Path = OUT) -> dict[str, Path]:
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    write_manuals(out / "manuals")

    telemetry = gen_telemetry(rng)
    with (out / "telemetry.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["timestamp", "asset_id", "pressure", "temperature", "vibration", "flow"], lineterminator="\n")
        w.writeheader()
        w.writerows(telemetry)
    with (out / "anomaly_labels.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["anomaly_id", "asset_id", "signal", "type", "start", "end", "true_failure_mode"], lineterminator="\n")
        w.writeheader()
        for an in ANOMALIES:
            w.writerow({**an, "start": _ts(an["start"]), "end": _ts(an["end"])})
    limits = {a: spec["alarms"] for a, spec in TELEMETRY.items()}
    (out / "telemetry_limits.json").write_text(json.dumps(limits, indent=2) + "\n", encoding="utf-8")
    (out / "alerts.json").write_text(json.dumps(gen_alerts(telemetry), indent=2) + "\n", encoding="utf-8")

    seed_data = {
        "seed": seed,
        "assets": ASSETS,
        "parts": [dict(zip(["part_no", "description", "equipment_class", "stock", "lead_time_days", "location"], p, strict=True)) for p in PARTS],
        "work_orders": gen_work_orders(rng),
    }
    (out / "cmms_seed.json").write_text(json.dumps(seed_data, indent=2) + "\n", encoding="utf-8")
    build_cmms(seed_data, out / "cmms.sqlite")
    return {"dir": out}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    generate(args.seed, args.out)
    print(f"wrote synthetic data to {args.out}")
