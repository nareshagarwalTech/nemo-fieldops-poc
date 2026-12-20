---
doc_id: MAN-MX75-TS
title: MX-75 Winding and Bearing Troubleshooting Guide
equipment_class: electric_motor
asset_type: motor
model: MX-75
kind: troubleshooting
synthetic: true
---

# MX-75 Winding and Bearing Troubleshooting Guide

## 1. Overview

This guide helps technicians diagnose stator winding overheating, motor bearing failure on the MX-75 induction motor. It applies to M-310 (Cooling water pump motor M-310). The monitored signals are discharge pressure, stator winding temperature, overall vibration in mm/s RMS and flow in m3/h. Use it together with the site work order system: every intrusive task needs an approved work order before it starts.

## 2. Normal operating ranges

For M-310 (MX-75), discharge pressure normally runs 3.8 to 4.2 bar, stator winding temperature 74 to 82 degC, overall vibration 1.4 to 2.2 mm/s RMS and flow 392 to 428 m3/h. Readings that stay inside these bands need no action. Readings that drift steadily toward a limit over several days deserve attention even before an alarm, because slow drift usually points to wear rather than a process upset.

## 3. Alarm thresholds

M-310: vibration alarm 4.5 mm/s RMS and trip 7.1 mm/s RMS; temperature alarm 120.0 degC and trip 140.0 degC; low pressure alarm 3.2 bar and high pressure alarm 5.0 bar. An alarm requires the operator to acknowledge it, check the local gauge and log the reading. A trip shuts the unit down automatically and must not be reset until the cause is understood.

## 4. Inspection steps

Step group 1, stator winding overheating (problem code OHE, cause code 2.7). Typical symptoms: winding temperature rising with load or with blocked cooling, sometimes with current imbalance. To confirm: measure phase currents for imbalance, clean the cooling fins and run an insulation resistance test. If the check confirms it, raise a corrective work order with problem code OHE and record the readings before and after the repair. Step group 2, motor bearing failure (problem code VIB, cause code 2.4). Typical symptoms: rising vibration and bearing noise, often after over-greasing or a long run without greasing. To confirm: take an envelope vibration spectrum and review the greasing record. If the check confirms it, raise a corrective work order with problem code VIB and record the readings before and after the repair. Always compare at least three days of trend data before choosing a cause. A single high reading with no trend is more often an instrument problem than a mechanical one, so check the sensor first when the reading is flat or jumps in one step.

## 5. Lockout/tagout

Lockout/tagout is mandatory for any intrusive work on the MX-75, and a electrical isolation certificate must be issued before work starts. 1. Stop the unit from the control room and confirm it has stopped. 2. Open and lock the motor breaker or driver isolator and fit a personal lock and danger tag. 3. Close and lock the suction and discharge isolation valves. 4. Depressurise and drain through the vent and drain valves to a safe location. 5. Prove zero energy: attempt a local start, check the pressure gauge reads zero and test for stored mechanical energy. 6. Record every isolation point on the isolation certificate. Electrical isolation must be carried out by an authorised electrician, who proves the motor terminals dead with an approved voltage tester before work starts. Work orders for this equipment that do not include the lockout/tagout step and the permit reference must not be approved.

## 6. Escalation

Escalate to the area maintenance planner if any MX-75 reading reaches its alarm limit, or if a reading trends toward the alarm limit over more than 48 hours. Escalate to the rotating equipment or instrument engineer if the cause is not confirmed within one shift, if the same failure has occurred more than twice in twelve months, or if a spare part has a lead time longer than the expected time to failure. A trip, a release of process fluid or any injury is reported to the shift supervisor immediately. Priority 1 work orders are for safety or production loss within 24 hours; priority 2 within 7 days; priority 3 at the next planned window.
