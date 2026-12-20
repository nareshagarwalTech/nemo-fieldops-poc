---
doc_id: MAN-PX-CAV
title: PX Series Cavitation and Performance Guide
equipment_class: centrifugal_pump
asset_type: pump
model: PX-150
kind: troubleshooting
synthetic: true
---

# PX Series Cavitation and Performance Guide

## 1. Overview

This guide helps technicians diagnose cavitation from low suction pressure, impeller and wear ring erosion on the PX-150 centrifugal pump. It applies to P-207 (Produced water pump P-207), P-211 (Injection pump P-211). The monitored signals are discharge pressure, seal chamber temperature, overall vibration in mm/s RMS and flow in m3/h. Use it together with the site work order system: every intrusive task needs an approved work order before it starts.

## 2. Normal operating ranges

For P-207 (PX-150), discharge pressure normally runs 11.8 to 13.2 bar, seal chamber temperature 56 to 60 degC, overall vibration 1.9 to 2.8 mm/s RMS and flow 208 to 232 m3/h. For P-211 (PX-180), discharge pressure normally runs 13.2 to 14.8 bar, seal chamber temperature 53 to 57 degC, overall vibration 1.8 to 2.7 mm/s RMS and flow 245 to 275 m3/h. Readings that stay inside these bands need no action. Readings that drift steadily toward a limit over several days deserve attention even before an alarm, because slow drift usually points to wear rather than a process upset.

## 3. Alarm thresholds

P-207: vibration alarm 4.5 mm/s RMS and trip 7.1 mm/s RMS; temperature alarm 75.0 degC and trip 85.0 degC; low pressure alarm 10.5 bar and high pressure alarm 15.0 bar. P-211: vibration alarm 4.5 mm/s RMS and trip 7.1 mm/s RMS; temperature alarm 75.0 degC and trip 85.0 degC; low pressure alarm 12.0 bar and high pressure alarm 16.5 bar. An alarm requires the operator to acknowledge it, check the local gauge and log the reading. A trip shuts the unit down automatically and must not be reset until the cause is understood.

## 4. Inspection steps

Step group 1, cavitation from low suction pressure (problem code ERO, cause code 2.1). Typical symptoms: erratic flow with sharp drops, a crackling noise and vibration rising above 4 mm/s. To confirm: measure suction pressure against the required NPSH, check the suction strainer differential pressure and the tank level. If the check confirms it, raise a corrective work order with problem code ERO and record the readings before and after the repair. Step group 2, impeller and wear ring erosion (problem code LOO, cause code 2.3). Typical symptoms: a slow loss of discharge pressure and flow over weeks at the same speed. To confirm: run a performance test against the pump curve and measure wear ring clearance at the next opening. If the check confirms it, raise a corrective work order with problem code LOO and record the readings before and after the repair. Always compare at least three days of trend data before choosing a cause. A single high reading with no trend is more often an instrument problem than a mechanical one, so check the sensor first when the reading is flat or jumps in one step.

## 5. Lockout/tagout

Lockout/tagout is mandatory for any intrusive work on the PX-150, and a general work permit must be issued before work starts. 1. Stop the unit from the control room and confirm it has stopped. 2. Open and lock the motor breaker or driver isolator and fit a personal lock and danger tag. 3. Close and lock the suction and discharge isolation valves. 4. Depressurise and drain through the vent and drain valves to a safe location. 5. Prove zero energy: attempt a local start, check the pressure gauge reads zero and test for stored mechanical energy. 6. Record every isolation point on the isolation certificate. Work orders for this equipment that do not include the lockout/tagout step and the permit reference must not be approved.

## 6. Escalation

Escalate to the area maintenance planner if any PX-150 reading reaches its alarm limit, or if a reading trends toward the alarm limit over more than 48 hours. Escalate to the rotating equipment or instrument engineer if the cause is not confirmed within one shift, if the same failure has occurred more than twice in twelve months, or if a spare part has a lead time longer than the expected time to failure. A trip, a release of process fluid or any injury is reported to the shift supervisor immediately. Priority 1 work orders are for safety or production loss within 24 hours; priority 2 within 7 days; priority 3 at the next planned window.
