---
doc_id: MAN-SX12-LVL
title: SX-12 Level Instrument and Demister Troubleshooting Guide
equipment_class: separator
asset_type: separator
model: SX-12
kind: troubleshooting
synthetic: true
---

# SX-12 Level Instrument and Demister Troubleshooting Guide

## 1. Overview

This guide helps technicians diagnose level instrument fault, demister pad fouling on the SX-12 two-phase separator. It applies to S-501 (Inlet separator S-501). The monitored signals are discharge pressure, vessel temperature, overall vibration in mm/s RMS and flow in m3/h. Use it together with the site work order system: every intrusive task needs an approved work order before it starts.

## 2. Normal operating ranges

Operating pressure is normally 38 to 44 bar with liquid level held between 35 and 55 percent of the gauge glass. Differential pressure across the demister should stay below 0.15 bar.

## 3. Alarm thresholds

High level alarm is 70 percent and high-high level trip is 85 percent. Low level alarm is 20 percent. Demister differential pressure alarm is 0.3 bar.

## 4. Inspection steps

Step group 1, level instrument fault (problem code AIR, cause code 3.3). Typical symptoms: level reading disagrees with the gauge glass or stops moving. To confirm: compare the transmitter with the gauge glass and flush the displacer chamber. If the check confirms it, raise a corrective work order with problem code AIR and record the readings before and after the repair. Step group 2, demister pad fouling (problem code PDE, cause code 2.2). Typical symptoms: rising differential pressure across the vessel and liquid carry-over downstream. To confirm: trend the vessel differential pressure and check downstream scrubber drains for liquid. If the check confirms it, raise a corrective work order with problem code PDE and record the readings before and after the repair. Always compare at least three days of trend data before choosing a cause. A single high reading with no trend is more often an instrument problem than a mechanical one, so check the sensor first when the reading is flat or jumps in one step.

## 5. Lockout/tagout

Lockout/tagout is mandatory for any intrusive work on the SX-12, and a confined space entry permit must be issued before work starts. 1. Stop the unit from the control room and confirm it has stopped. 2. Open and lock the motor breaker or driver isolator and fit a personal lock and danger tag. 3. Close and lock the suction and discharge isolation valves. 4. Depressurise and drain through the vent and drain valves to a safe location. 5. Prove zero energy: attempt a local start, check the pressure gauge reads zero and test for stored mechanical energy. 6. Record every isolation point on the isolation certificate. Vessel entry also needs gas testing for oxygen, flammable gas and hydrogen sulphide, a standby person at the manway and a rescue plan. Work orders for this equipment that do not include the lockout/tagout step and the permit reference must not be approved.

## 6. Escalation

Escalate to the area maintenance planner if any SX-12 reading reaches its alarm limit, or if a reading trends toward the alarm limit over more than 48 hours. Escalate to the rotating equipment or instrument engineer if the cause is not confirmed within one shift, if the same failure has occurred more than twice in twelve months, or if a spare part has a lead time longer than the expected time to failure. A trip, a release of process fluid or any injury is reported to the shift supervisor immediately. Priority 1 work orders are for safety or production loss within 24 hours; priority 2 within 7 days; priority 3 at the next planned window.
