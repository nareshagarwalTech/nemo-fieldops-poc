---
doc_id: MAN-CX400-VIB
title: CX-400 Vibration Troubleshooting Guide
equipment_class: centrifugal_compressor
asset_type: compressor
model: CX-400
kind: troubleshooting
synthetic: true
---

# CX-400 Vibration Troubleshooting Guide

## 1. Overview

This guide helps technicians diagnose journal bearing wear, rotor imbalance from fouling, shaft misalignment on the CX-400 centrifugal compressor. It applies to C-104 (Gas compressor C-104). The monitored signals are discharge pressure, discharge gas temperature, overall vibration in mm/s RMS and flow in m3/h. Use it together with the site work order system: every intrusive task needs an approved work order before it starts.

## 2. Normal operating ranges

For C-104 (CX-400), discharge pressure normally runs 39.5 to 42.5 bar, discharge gas temperature 88 to 96 degC, overall vibration 2.6 to 3.8 mm/s RMS and flow 1775 to 1925 m3/h. Readings that stay inside these bands need no action. Readings that drift steadily toward a limit over several days deserve attention even before an alarm, because slow drift usually points to wear rather than a process upset.

## 3. Alarm thresholds

C-104: vibration alarm 7.1 mm/s RMS and trip 11.0 mm/s RMS; temperature alarm 105.0 degC and trip 115.0 degC; low pressure alarm 36.0 bar and high pressure alarm 46.0 bar. An alarm requires the operator to acknowledge it, check the local gauge and log the reading. A trip shuts the unit down automatically and must not be reset until the cause is understood.

## 4. Inspection steps

Step group 1, journal bearing wear (problem code VIB, cause code 2.4). Typical symptoms: a slow rise in overall vibration over days, strongest at the non-drive-end bearing, with a small rise in bearing and discharge temperature. To confirm: take a vibration spectrum at the non-drive-end bearing and look for sub-synchronous components and rising 1x amplitude, then sample the lube oil for white-metal particles. If the check confirms it, raise a corrective work order with problem code VIB and record the readings before and after the repair. Step group 2, rotor imbalance from fouling (problem code VIB, cause code 1.2). Typical symptoms: vibration dominated by the 1x running-speed component that rises with load, with a gradual loss of flow. To confirm: compare the 1x amplitude and phase with the commissioning baseline and inspect the impeller eye through the borescope port. If the check confirms it, raise a corrective work order with problem code VIB and record the readings before and after the repair. Step group 3, shaft misalignment (problem code VIB, cause code 1.3). Typical symptoms: high axial vibration and a strong 2x component, often after maintenance or a foundation change. To confirm: measure axial vibration at both bearings and confirm with a laser alignment check of the coupling. If the check confirms it, raise a corrective work order with problem code VIB and record the readings before and after the repair. Always compare at least three days of trend data before choosing a cause. A single high reading with no trend is more often an instrument problem than a mechanical one, so check the sensor first when the reading is flat or jumps in one step.

## 5. Lockout/tagout

Lockout/tagout is mandatory for any intrusive work on the CX-400, and a general work permit must be issued before work starts. 1. Stop the unit from the control room and confirm it has stopped. 2. Open and lock the motor breaker or driver isolator and fit a personal lock and danger tag. 3. Close and lock the suction and discharge isolation valves. 4. Depressurise and drain through the vent and drain valves to a safe location. 5. Prove zero energy: attempt a local start, check the pressure gauge reads zero and test for stored mechanical energy. 6. Record every isolation point on the isolation certificate. Vent the seal gas and lube oil accumulators, because they hold stored energy after the casing is depressurised. Work orders for this equipment that do not include the lockout/tagout step and the permit reference must not be approved.

## 6. Escalation

Escalate to the area maintenance planner if any CX-400 reading reaches its alarm limit, or if a reading trends toward the alarm limit over more than 48 hours. Escalate to the rotating equipment or instrument engineer if the cause is not confirmed within one shift, if the same failure has occurred more than twice in twelve months, or if a spare part has a lead time longer than the expected time to failure. A trip, a release of process fluid or any injury is reported to the shift supervisor immediately. Priority 1 work orders are for safety or production loss within 24 hours; priority 2 within 7 days; priority 3 at the next planned window.
