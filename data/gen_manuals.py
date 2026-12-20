"""Synthetic equipment manuals: 20 markdown documents, six sections each, built from data/catalog.py."""

from __future__ import annotations

from pathlib import Path

from catalog import ASSETS, EQUIPMENT_CLASSES, FAILURE_MODES, TELEMETRY

SECTIONS = ["Overview", "Normal operating ranges", "Alarm thresholds", "Inspection steps", "Lockout/tagout", "Escalation"]

# (doc_id, equipment_class, kind, title, focus failure-mode ids)
DOCS: list[tuple[str, str, str, str, list[str]]] = [
    ("MAN-CX400-OM", "centrifugal_compressor", "om", "CX-400 Centrifugal Compressor Operation and Maintenance Manual", []),
    ("MAN-CX400-VIB", "centrifugal_compressor", "troubleshooting", "CX-400 Vibration Troubleshooting Guide", ["bearing_wear", "rotor_imbalance", "misalignment"]),
    ("MAN-CX400-BRG", "centrifugal_compressor", "inspection", "CX-400 Journal Bearing Inspection Procedure", ["bearing_wear"]),
    ("MAN-CX400-SURGE", "centrifugal_compressor", "troubleshooting", "CX-400 Surge and Seal Gas Troubleshooting Guide", ["surge", "seal_oil_leak"]),
    ("MAN-RC220-OM", "reciprocating_compressor", "om", "RC-220 Reciprocating Compressor Operation and Maintenance Manual", []),
    ("MAN-RC220-VLV", "reciprocating_compressor", "troubleshooting", "RC-220 Valve and Ring Troubleshooting Guide", ["valve_leakage", "ring_wear", "rider_band_wear"]),
    ("MAN-RC220-ISO", "reciprocating_compressor", "isolation", "RC-220 Isolation and Depressurisation Procedure", []),
    ("MAN-PX-OM", "centrifugal_pump", "om", "PX-150 and PX-180 Centrifugal Pump Operation and Maintenance Manual", []),
    ("MAN-PX-SEAL", "centrifugal_pump", "troubleshooting", "PX Series Mechanical Seal Troubleshooting Guide", ["mechanical_seal_leak"]),
    ("MAN-PX-CAV", "centrifugal_pump", "troubleshooting", "PX Series Cavitation and Performance Guide", ["cavitation", "impeller_wear"]),
    ("MAN-PX-BRG", "centrifugal_pump", "inspection", "PX Series Bearing Condition Monitoring Procedure", ["pump_bearing_failure"]),
    ("MAN-MX75-OM", "electric_motor", "om", "MX-75 Induction Motor Operation and Maintenance Manual", []),
    ("MAN-MX75-TS", "electric_motor", "troubleshooting", "MX-75 Winding and Bearing Troubleshooting Guide", ["winding_overheat", "motor_bearing_failure"]),
    ("MAN-MX75-SENS", "electric_motor", "calibration", "MX-75 Vibration Sensor Verification and Calibration Procedure", ["vibration_sensor_fault"]),
    ("MAN-MX75-ELEC", "electric_motor", "isolation", "MX-75 Electrical Isolation Procedure", []),
    ("MAN-VX30-OM", "control_valve", "om", "VX-30 Control Valve Operation and Maintenance Manual", []),
    ("MAN-VX30-TS", "control_valve", "troubleshooting", "VX-30 Stiction and Seat Leakage Troubleshooting Guide", ["stiction", "seat_leakage"]),
    ("MAN-SX12-OM", "separator", "om", "SX-12 Two-Phase Separator Operation and Maintenance Manual", []),
    ("MAN-SX12-LVL", "separator", "troubleshooting", "SX-12 Level Instrument and Demister Troubleshooting Guide", ["level_instrument_fault", "demister_fouling"]),
    ("MAN-SX12-ENTRY", "separator", "isolation", "SX-12 Vessel Isolation and Entry Procedure", []),
]

# Separator and valve are not in the telemetry set; give their manuals plausible ranges anyway.
STATIC_RANGES = {
    "control_valve": "Valve travel should follow the controller output within 1 percent. Body temperature normally sits within 10 degC of the line temperature, and stem packing leakage should not be visible.",
    "separator": "Operating pressure is normally 38 to 44 bar with liquid level held between 35 and 55 percent of the gauge glass. Differential pressure across the demister should stay below 0.15 bar.",
}
STATIC_ALARMS = {
    "control_valve": "A position deviation above 5 percent for more than 30 seconds raises a deviation alarm. A travel deviation above 10 percent or loss of air supply below 3.5 bar raises a high-priority alarm.",
    "separator": "High level alarm is 70 percent and high-high level trip is 85 percent. Low level alarm is 20 percent. Demister differential pressure alarm is 0.3 bar.",
}


def _assets_for(cls: str) -> list[dict]:
    return [a for a in ASSETS if a["equipment_class"] == cls]


def _ranges(cls: str) -> str:
    assets = [a for a in _assets_for(cls) if a["asset_id"] in TELEMETRY]
    if not assets:
        return STATIC_RANGES[cls]
    lines = []
    point = EQUIPMENT_CLASSES[cls]["temperature_point"]
    for a in assets:
        t = TELEMETRY[a["asset_id"]]
        p, temp, v, f = t["pressure"], t["temperature"], t["vibration"], t["flow"]
        lines.append(
            f"For {a['asset_id']} ({a['model']}), discharge pressure normally runs {p[0] - 3 * p[1]:.1f} to {p[0] + 3 * p[1]:.1f} bar, "
            f"{point} {temp[0] - 3 * temp[1]:.0f} to {temp[0] + 3 * temp[1]:.0f} degC, overall vibration {max(0.1, v[0] - 3 * v[1]):.1f} "
            f"to {v[0] + 3 * v[1]:.1f} mm/s RMS and flow {f[0] - 3 * f[1]:.0f} to {f[0] + 3 * f[1]:.0f} m3/h."
        )
    lines.append(
        "Readings that stay inside these bands need no action. Readings that drift steadily toward a limit over several days "
        "deserve attention even before an alarm, because slow drift usually points to wear rather than a process upset."
    )
    return " ".join(lines)


def _alarms(cls: str) -> str:
    assets = [a for a in _assets_for(cls) if a["asset_id"] in TELEMETRY]
    if not assets:
        return STATIC_ALARMS[cls]
    lines = []
    for a in assets:
        al = TELEMETRY[a["asset_id"]]["alarms"]
        lines.append(
            f"{a['asset_id']}: vibration alarm {al['vibration'][0]} mm/s RMS and trip {al['vibration'][1]} mm/s RMS; "
            f"temperature alarm {al['temperature'][0]} degC and trip {al['temperature'][1]} degC; "
            f"low pressure alarm {al['pressure_low']} bar and high pressure alarm {al['pressure_high']} bar."
        )
    lines.append(
        "An alarm requires the operator to acknowledge it, check the local gauge and log the reading. A trip shuts the unit down "
        "automatically and must not be reset until the cause is understood."
    )
    return " ".join(lines)


def _overview(cls: str, kind: str, title: str, modes: list[dict]) -> str:
    c = EQUIPMENT_CLASSES[cls]
    assets = ", ".join(f"{a['asset_id']} ({a['name']})" for a in _assets_for(cls))
    purpose = {
        "om": f"This manual covers routine operation and planned maintenance of the {c['model']} {c['label']}.",
        "troubleshooting": f"This guide helps technicians diagnose {', '.join(m['name'] for m in modes)} on the {c['model']} {c['label']}.",
        "inspection": f"This procedure describes condition inspection of the {c['model']} {c['label']} focused on {', '.join(m['name'] for m in modes)}.",
        "isolation": f"This procedure sets out how to isolate the {c['model']} {c['label']} safely before any intrusive work.",
        "calibration": f"This procedure explains how to verify and calibrate the online vibration sensors on the {c['model']} {c['label']}.",
    }[kind]
    return (
        f"{purpose} It applies to {assets}. The monitored signals are discharge pressure, {c['temperature_point']}, "
        f"overall vibration in mm/s RMS and flow in m3/h. Use it together with the site work order system: every intrusive task "
        f"needs an approved work order before it starts."
    )


def _inspection(cls: str, kind: str, modes: list[dict]) -> str:
    c = EQUIPMENT_CLASSES[cls]
    if kind in ("troubleshooting", "inspection", "calibration") and modes:
        parts = []
        for i, m in enumerate(modes, 1):
            parts.append(
                f"Step group {i}, {m['name']} (problem code {m['problem']}, cause code {m['cause']}). Typical symptoms: {m['symptoms']}. "
                f"To confirm: {m['check']}. If the check confirms it, raise a corrective work order with problem code {m['problem']} "
                f"and record the readings before and after the repair."
            )
        parts.append(
            "Always compare at least three days of trend data before choosing a cause. A single high reading with no trend is more "
            "often an instrument problem than a mechanical one, so check the sensor first when the reading is flat or jumps in one step."
        )
        return " ".join(parts)
    if kind == "isolation":
        return (
            f"Before isolating, walk the line-up and confirm the tag numbers of every isolation point on the {c['model']}. "
            "Check that the standby unit is running if the service must continue. Prepare the isolation certificate listing each valve, "
            "breaker and vent. After isolation, check gauges for zero energy and leave the bleed valves open while work is in progress."
        )
    modes_all = FAILURE_MODES[cls]
    return (
        f"Daily: walk round the {c['model']}, record pressure, temperature, vibration and flow, listen for abnormal noise and look "
        "for leaks. Weekly: check lubricant level and condition and clean strainers that show high differential pressure. Monthly: take "
        "portable vibration readings at each bearing and compare them with the online sensors. Annually: inspect couplings, fasteners "
        f"and foundations. The failure modes most often seen on this class are {', '.join(m['name'] for m in modes_all)}; the "
        "troubleshooting guide for this model explains how to confirm each one."
    )


def _loto(cls: str, kind: str) -> str:
    c = EQUIPMENT_CLASSES[cls]
    base = (
        f"Lockout/tagout is mandatory for any intrusive work on the {c['model']}, and a {c['permit']} must be issued before work starts. "
        "1. Stop the unit from the control room and confirm it has stopped. 2. Open and lock the motor breaker or driver isolator and "
        "fit a personal lock and danger tag. 3. Close and lock the suction and discharge isolation valves. 4. Depressurise and drain "
        "through the vent and drain valves to a safe location. 5. Prove zero energy: attempt a local start, check the pressure gauge "
        "reads zero and test for stored mechanical energy. 6. Record every isolation point on the isolation certificate. "
    )
    extra = {
        "electric_motor": "Electrical isolation must be carried out by an authorised electrician, who proves the motor terminals dead with an approved voltage tester before work starts. ",
        "separator": "Vessel entry also needs gas testing for oxygen, flammable gas and hydrogen sulphide, a standby person at the manway and a rescue plan. ",
        "reciprocating_compressor": "Bar the crankshaft to a safe position and lock the barring device, because a reciprocating machine can turn under residual gas pressure. ",
        "centrifugal_compressor": "Vent the seal gas and lube oil accumulators, because they hold stored energy after the casing is depressurised. ",
    }.get(cls, "")
    tail = "Work orders for this equipment that do not include the lockout/tagout step and the permit reference must not be approved."
    if kind == "isolation":
        tail = "This procedure is the reference for the lockout/tagout step in every work order for this model. " + tail
    return base + extra + tail


def _escalation(cls: str, kind: str) -> str:
    c = EQUIPMENT_CLASSES[cls]
    return (
        f"Escalate to the area maintenance planner if any {c['model']} reading reaches its alarm limit, or if a reading trends toward "
        "the alarm limit over more than 48 hours. Escalate to the rotating equipment or instrument engineer if the cause is not "
        "confirmed within one shift, if the same failure has occurred more than twice in twelve months, or if a spare part has a lead "
        "time longer than the expected time to failure. A trip, a release of process fluid or any injury is reported to the shift "
        "supervisor immediately. Priority 1 work orders are for safety or production loss within 24 hours; priority 2 within 7 days; "
        "priority 3 at the next planned window."
    )


def build_manual(doc_id: str, cls: str, kind: str, title: str, mode_ids: list[str]) -> str:
    modes = [m for m in FAILURE_MODES[cls] if m["id"] in mode_ids]
    c = EQUIPMENT_CLASSES[cls]
    body = {
        "Overview": _overview(cls, kind, title, modes),
        "Normal operating ranges": _ranges(cls),
        "Alarm thresholds": _alarms(cls),
        "Inspection steps": _inspection(cls, kind, modes),
        "Lockout/tagout": _loto(cls, kind),
        "Escalation": _escalation(cls, kind),
    }
    header = (
        f"---\ndoc_id: {doc_id}\ntitle: {title}\nequipment_class: {cls}\nasset_type: {c['asset_type']}\nmodel: {c['model']}\n"
        f"kind: {kind}\nsynthetic: true\n---\n\n# {title}\n\n"
    )
    return header + "\n\n".join(f"## {i}. {name}\n\n{body[name]}" for i, name in enumerate(SECTIONS, 1)) + "\n"


def write_manuals(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for doc in DOCS:
        path = out_dir / f"{doc[0]}.md"
        path.write_text(build_manual(*doc), encoding="utf-8")
        paths.append(path)
    return paths
