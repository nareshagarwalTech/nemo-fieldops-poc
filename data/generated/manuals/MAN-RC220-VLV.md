---
doc_id: MAN-RC220-VLV
title: RC-220 Valve and Ring Troubleshooting Guide
equipment_class: reciprocating_compressor
asset_type: compressor
model: RC-220
kind: troubleshooting
synthetic: true
---

# RC-220 Valve and Ring Troubleshooting Guide

## 1. Overview

This guide helps technicians diagnose suction or discharge valve leakage, piston ring wear, rider band wear on the RC-220 reciprocating compressor. It applies to C-108 (Booster compressor C-108). The monitored signals are discharge pressure, cylinder discharge temperature, overall vibration in mm/s RMS and flow in m3/h. Use it together with the site work order system: every intrusive task needs an approved work order before it starts.

## 2. Normal operating ranges

For C-108 (RC-220), discharge pressure normally runs 60.2 to 63.8 bar, cylinder discharge temperature 113 to 123 degC, overall vibration 4.6 to 6.4 mm/s RMS and flow 610 to 670 m3/h. Readings that stay inside these bands need no action. Readings that drift steadily toward a limit over several days deserve attention even before an alarm, because slow drift usually points to wear rather than a process upset.

## 3. Alarm thresholds

C-108: vibration alarm 9.0 mm/s RMS and trip 12.5 mm/s RMS; temperature alarm 135.0 degC and trip 145.0 degC; low pressure alarm 57.0 bar and high pressure alarm 68.0 bar. An alarm requires the operator to acknowledge it, check the local gauge and log the reading. A trip shuts the unit down automatically and must not be reset until the cause is understood.

## 4. Inspection steps

Step group 1, suction or discharge valve leakage (problem code PDE, cause code 1.1). Typical symptoms: a gradual fall in discharge pressure over days with a rise in cylinder discharge temperature. To confirm: measure each valve cover temperature with an infrared gun; a leaking valve runs 10 degC or more above its neighbours. If the check confirms it, raise a corrective work order with problem code PDE and record the readings before and after the repair. Step group 2, piston ring wear (problem code LOO, cause code 2.4). Typical symptoms: falling capacity, higher crankcase pressure and rising blow-by. To confirm: do a cylinder leak-down test and check crankcase vent flow. If the check confirms it, raise a corrective work order with problem code LOO and record the readings before and after the repair. Step group 3, rider band wear (problem code VIB, cause code 2.4). Typical symptoms: rising crosshead vibration and a knocking sound at stroke reversal. To confirm: measure rod drop against the baseline value in the maintenance record. If the check confirms it, raise a corrective work order with problem code VIB and record the readings before and after the repair. Always compare at least three days of trend data before choosing a cause. A single high reading with no trend is more often an instrument problem than a mechanical one, so check the sensor first when the reading is flat or jumps in one step.

## 5. Lockout/tagout

Lockout/tagout is mandatory for any intrusive work on the RC-220, and a general work permit must be issued before work starts. 1. Stop the unit from the control room and confirm it has stopped. 2. Open and lock the motor breaker or driver isolator and fit a personal lock and danger tag. 3. Close and lock the suction and discharge isolation valves. 4. Depressurise and drain through the vent and drain valves to a safe location. 5. Prove zero energy: attempt a local start, check the pressure gauge reads zero and test for stored mechanical energy. 6. Record every isolation point on the isolation certificate. Bar the crankshaft to a safe position and lock the barring device, because a reciprocating machine can turn under residual gas pressure. Work orders for this equipment that do not include the lockout/tagout step and the permit reference must not be approved.

## 6. Escalation

Escalate to the area maintenance planner if any RC-220 reading reaches its alarm limit, or if a reading trends toward the alarm limit over more than 48 hours. Escalate to the rotating equipment or instrument engineer if the cause is not confirmed within one shift, if the same failure has occurred more than twice in twelve months, or if a spare part has a lead time longer than the expected time to failure. A trip, a release of process fluid or any injury is reported to the shift supervisor immediately. Priority 1 work orders are for safety or production loss within 24 hours; priority 2 within 7 days; priority 3 at the next planned window.
