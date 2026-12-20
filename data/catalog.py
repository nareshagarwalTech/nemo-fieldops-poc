"""Synthetic equipment catalog shared by every generator. All names, models and numbers are invented."""

from __future__ import annotations

# Telemetry signals, units and the per-asset baseline (mean, noise sd).
SIGNALS = {
    "pressure": "bar",
    "temperature": "degC",
    "vibration": "mm/s RMS",
    "flow": "m3/h",
}

EQUIPMENT_CLASSES: dict[str, dict] = {
    "centrifugal_compressor": {
        "label": "centrifugal compressor",
        "model": "CX-400",
        "asset_type": "compressor",
        "loto_required": True,
        "permit": "general work permit",
        "temperature_point": "discharge gas temperature",
    },
    "reciprocating_compressor": {
        "label": "reciprocating compressor",
        "model": "RC-220",
        "asset_type": "compressor",
        "loto_required": True,
        "permit": "general work permit",
        "temperature_point": "cylinder discharge temperature",
    },
    "centrifugal_pump": {
        "label": "centrifugal pump",
        "model": "PX-150",
        "asset_type": "pump",
        "loto_required": True,
        "permit": "general work permit",
        "temperature_point": "seal chamber temperature",
    },
    "electric_motor": {
        "label": "induction motor",
        "model": "MX-75",
        "asset_type": "motor",
        "loto_required": True,
        "permit": "electrical isolation certificate",
        "temperature_point": "stator winding temperature",
    },
    "control_valve": {
        "label": "control valve",
        "model": "VX-30",
        "asset_type": "valve",
        "loto_required": True,
        "permit": "general work permit",
        "temperature_point": "body temperature",
    },
    "separator": {
        "label": "two-phase separator",
        "model": "SX-12",
        "asset_type": "separator",
        "loto_required": True,
        "permit": "confined space entry permit",
        "temperature_point": "vessel temperature",
    },
}

ASSETS: list[dict] = [
    {"asset_id": "C-104", "name": "Gas compressor C-104", "equipment_class": "centrifugal_compressor",
     "model": "CX-400", "site": "North Field Station 2", "installed": "2017-05-14", "criticality": "A"},
    {"asset_id": "C-108", "name": "Booster compressor C-108", "equipment_class": "reciprocating_compressor",
     "model": "RC-220", "site": "North Field Station 2", "installed": "2015-09-02", "criticality": "A"},
    {"asset_id": "P-207", "name": "Produced water pump P-207", "equipment_class": "centrifugal_pump",
     "model": "PX-150", "site": "North Field Station 2", "installed": "2019-03-21", "criticality": "B"},
    {"asset_id": "P-211", "name": "Injection pump P-211", "equipment_class": "centrifugal_pump",
     "model": "PX-180", "site": "South Field Station 1", "installed": "2020-11-08", "criticality": "B"},
    {"asset_id": "M-310", "name": "Cooling water pump motor M-310", "equipment_class": "electric_motor",
     "model": "MX-75", "site": "South Field Station 1", "installed": "2018-06-30", "criticality": "B"},
    {"asset_id": "V-402", "name": "Compressor anti-surge valve V-402", "equipment_class": "control_valve",
     "model": "VX-30", "site": "North Field Station 2", "installed": "2017-05-14", "criticality": "A"},
    {"asset_id": "S-501", "name": "Inlet separator S-501", "equipment_class": "separator",
     "model": "SX-12", "site": "North Field Station 2", "installed": "2014-02-11", "criticality": "A"},
]

# Telemetry baselines and alarm limits for the five monitored assets.
TELEMETRY: dict[str, dict] = {
    "C-104": {"pressure": (41.0, 0.5), "temperature": (92.0, 1.2), "vibration": (3.2, 0.2), "flow": (1850.0, 25.0),
              "alarms": {"vibration": (7.1, 11.0), "temperature": (105.0, 115.0), "pressure_low": 36.0, "pressure_high": 46.0}},
    "C-108": {"pressure": (62.0, 0.6), "temperature": (118.0, 1.8), "vibration": (5.5, 0.3), "flow": (640.0, 10.0),
              "alarms": {"vibration": (9.0, 12.5), "temperature": (135.0, 145.0), "pressure_low": 57.0, "pressure_high": 68.0}},
    "P-207": {"pressure": (12.5, 0.25), "temperature": (58.0, 0.8), "vibration": (2.4, 0.15), "flow": (220.0, 4.0),
              "alarms": {"vibration": (4.5, 7.1), "temperature": (75.0, 85.0), "pressure_low": 10.5, "pressure_high": 15.0}},
    "P-211": {"pressure": (14.0, 0.25), "temperature": (55.0, 0.8), "vibration": (2.2, 0.15), "flow": (260.0, 5.0),
              "alarms": {"vibration": (4.5, 7.1), "temperature": (75.0, 85.0), "pressure_low": 12.0, "pressure_high": 16.5}},
    "M-310": {"pressure": (4.0, 0.08), "temperature": (78.0, 1.5), "vibration": (1.8, 0.12), "flow": (410.0, 6.0),
              "alarms": {"vibration": (4.5, 7.1), "temperature": (120.0, 140.0), "pressure_low": 3.2, "pressure_high": 5.0}},
}

# Failure modes per class: code, name, symptoms, confirming check. Codes follow the ISO 14224 style.
FAILURE_MODES: dict[str, list[dict]] = {
    "centrifugal_compressor": [
        {"id": "bearing_wear", "problem": "VIB", "cause": "2.4", "name": "journal bearing wear",
         "symptoms": "a slow rise in overall vibration over days, strongest at the non-drive-end bearing, with a small rise in bearing and discharge temperature",
         "check": "take a vibration spectrum at the non-drive-end bearing and look for sub-synchronous components and rising 1x amplitude, then sample the lube oil for white-metal particles"},
        {"id": "rotor_imbalance", "problem": "VIB", "cause": "1.2", "name": "rotor imbalance from fouling",
         "symptoms": "vibration dominated by the 1x running-speed component that rises with load, with a gradual loss of flow",
         "check": "compare the 1x amplitude and phase with the commissioning baseline and inspect the impeller eye through the borescope port"},
        {"id": "misalignment", "problem": "VIB", "cause": "1.3", "name": "shaft misalignment",
         "symptoms": "high axial vibration and a strong 2x component, often after maintenance or a foundation change",
         "check": "measure axial vibration at both bearings and confirm with a laser alignment check of the coupling"},
        {"id": "surge", "problem": "PDE", "cause": "3.1", "name": "surge from anti-surge control failure",
         "symptoms": "short spikes in discharge temperature, flow reversal and pressure oscillation lasting minutes",
         "check": "review the anti-surge controller trend and stroke-test the anti-surge valve"},
        {"id": "seal_oil_leak", "problem": "ELP", "cause": "1.1", "name": "dry gas seal leakage",
         "symptoms": "rising primary seal vent flow and a drop in seal differential pressure",
         "check": "check the primary vent flow transmitter against the seal panel gauge and inspect the seal gas filter"},
    ],
    "reciprocating_compressor": [
        {"id": "valve_leakage", "problem": "PDE", "cause": "1.1", "name": "suction or discharge valve leakage",
         "symptoms": "a gradual fall in discharge pressure over days with a rise in cylinder discharge temperature",
         "check": "measure each valve cover temperature with an infrared gun; a leaking valve runs 10 degC or more above its neighbours"},
        {"id": "ring_wear", "problem": "LOO", "cause": "2.4", "name": "piston ring wear",
         "symptoms": "falling capacity, higher crankcase pressure and rising blow-by",
         "check": "do a cylinder leak-down test and check crankcase vent flow"},
        {"id": "rider_band_wear", "problem": "VIB", "cause": "2.4", "name": "rider band wear",
         "symptoms": "rising crosshead vibration and a knocking sound at stroke reversal",
         "check": "measure rod drop against the baseline value in the maintenance record"},
    ],
    "centrifugal_pump": [
        {"id": "mechanical_seal_leak", "problem": "ELP", "cause": "1.1", "name": "mechanical seal leakage",
         "symptoms": "a sudden rise in seal chamber temperature, visible leakage at the gland and sometimes a dip in flow when the seal runs dry",
         "check": "inspect the seal gland for leakage, confirm the seal flush line flow and check the flush strainer for blockage"},
        {"id": "cavitation", "problem": "ERO", "cause": "2.1", "name": "cavitation from low suction pressure",
         "symptoms": "erratic flow with sharp drops, a crackling noise and vibration rising above 4 mm/s",
         "check": "measure suction pressure against the required NPSH, check the suction strainer differential pressure and the tank level"},
        {"id": "impeller_wear", "problem": "LOO", "cause": "2.3", "name": "impeller and wear ring erosion",
         "symptoms": "a slow loss of discharge pressure and flow over weeks at the same speed",
         "check": "run a performance test against the pump curve and measure wear ring clearance at the next opening"},
        {"id": "pump_bearing_failure", "problem": "VIB", "cause": "2.4", "name": "rolling element bearing failure",
         "symptoms": "rising vibration with high-frequency bearing defect tones and a rising bearing housing temperature",
         "check": "take an envelope (demodulated) vibration spectrum and look for the bearing defect frequencies"},
    ],
    "electric_motor": [
        {"id": "vibration_sensor_fault", "problem": "AIR", "cause": "3.3", "name": "vibration sensor fault (stuck or flat-lined signal)",
         "symptoms": "a vibration reading that stops changing and holds one exact value for hours while load and temperature move",
         "check": "compare the online reading with a portable vibration meter at the same point and check the sensor cable and connector"},
        {"id": "winding_overheat", "problem": "OHE", "cause": "2.7", "name": "stator winding overheating",
         "symptoms": "winding temperature rising with load or with blocked cooling, sometimes with current imbalance",
         "check": "measure phase currents for imbalance, clean the cooling fins and run an insulation resistance test"},
        {"id": "motor_bearing_failure", "problem": "VIB", "cause": "2.4", "name": "motor bearing failure",
         "symptoms": "rising vibration and bearing noise, often after over-greasing or a long run without greasing",
         "check": "take an envelope vibration spectrum and review the greasing record"},
    ],
    "control_valve": [
        {"id": "stiction", "problem": "ERO", "cause": "1.6", "name": "valve stiction",
         "symptoms": "the controlled variable cycles while the valve position jumps in steps",
         "check": "run a bump test at small output changes and watch for a dead band above 2 percent"},
        {"id": "seat_leakage", "problem": "INL", "cause": "2.3", "name": "seat leakage",
         "symptoms": "flow continues when the valve is commanded closed",
         "check": "do a seat leak test with the valve isolated and compare against the leakage class"},
    ],
    "separator": [
        {"id": "level_instrument_fault", "problem": "AIR", "cause": "3.3", "name": "level instrument fault",
         "symptoms": "level reading disagrees with the gauge glass or stops moving",
         "check": "compare the transmitter with the gauge glass and flush the displacer chamber"},
        {"id": "demister_fouling", "problem": "PDE", "cause": "2.2", "name": "demister pad fouling",
         "symptoms": "rising differential pressure across the vessel and liquid carry-over downstream",
         "check": "trend the vessel differential pressure and check downstream scrubber drains for liquid"},
    ],
}

PROBLEM_CODES = {
    "VIB": "vibration", "ELP": "external leakage of process medium", "INL": "internal leakage",
    "OHE": "overheating", "PDE": "parameter deviation", "ERO": "erratic output", "LOO": "low output",
    "AIR": "abnormal instrument reading", "FTS": "fail to start", "NOI": "noise", "STD": "structural deficiency",
}
CAUSE_CODES = {
    "1.1": "leakage", "1.2": "vibration", "1.3": "clearance or alignment failure", "1.6": "sticking",
    "2.1": "cavitation", "2.2": "corrosion or fouling", "2.3": "erosion", "2.4": "wear", "2.7": "overheating",
    "3.1": "control failure", "3.3": "faulty signal", "4.1": "short circuit", "5.0": "unknown",
}
REMEDY_CODES = {
    "RPL": "replace", "RPR": "repair", "ADJ": "adjust", "CHK": "check", "OVH": "overhaul",
    "SVC": "service", "MOD": "modify", "CAL": "calibrate",
}
