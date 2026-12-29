# Rehearsals

Two rehearsals of each demo script on 2026-12-23, one live and one fully from recordings. A program pressed every button in a real
browser (`frontend/e2e/rehearse.mjs`), and all four runs finished without an error.

**It times the system, not a person.** The talking has not been practised. In the architect script the live
case took 45 seconds, and the script allows 90. In the runtime script the first resumed case came 53 seconds after the step began, and
the script allows 90.

## The main demo (`DEMO_RUNBOOK.md`), 2026-12-29

A program pressed the same keys as a presenter, at 1280 by 720 in Chrome, on a laptop. No page error. The talking has not been practised.

| Step | Time |
|---|---|
| Before the call: one live alert, from the click to a saved draft | 41 s |
| Stop 2: the recording, until the draft is on the screen | 20.5 s |
| Stop 3: switch to Planner and approve | 0.2 s |
| Stop 4: the unsafe request is blocked | 0.3 s |
| Stop 5: approve its own work order, then poison a manual | 3.9 s, 2.9 s |
| Stop 7: the Exception Desk recording, until the draft is on the screen | 27 s |
| Stops 1, 6, 8 and 9 | under 1 s each |

The live steps of the architect script were pressed again on the same day: the price mismatch took 35.7 s to a draft, the Analyst was refused, the
operations manager approved, and the ERP confirmed.

## For an architect (`DEMO_ARCHITECT.md`)

| Step | Live | Recorded |
|---|---|---|
| Inbox | 0.4 s | 0.5 s |
| Investigate the price mismatch | 44.7 s | 27 s |
| Open the evidence | 0 s | 0 s |
| Refused as Analyst, approved by the right role | 0.4 s | 0.1 s |
| Hidden instruction, screen on | 10.5 s | 10.4 s |
| What the switch costs, then the same note with guardrails off | 0.2 s | 0.2 s |
| Why this stack: models and guardrails | 0.1 s | 0.1 s |
| When I would choose the other option | 0 s | 0 s |
| Architecture, last card | 0.1 s | 0.1 s |

Live used NVIDIA's hosted models. In the live run the server refused the Analyst, then the operations manager approved, and the ERP
confirmed.

## For a runtime engineer (`DEMO_RUNTIME.md`)

| Step | Live | Recorded |
|---|---|---|
| Architecture | 0.4 s | 0.5 s |
| Press 10x until two workers are ready | 0.6 s |  |
| Kill a worker, and another one resumes its cases | 52.6 s |  |
| Every case finishes | 146.8 s |  |
| Recorded: flood | 0.4 s | 0.1 s |
| Recorded: broken messages, then the limit | 0.2 s | 0.1 s |
| Evaluation | 0.2 s | 0.1 s |
| Why this stack: orchestration, then serving | 0.2 s | 0.2 s |
| Recorded: ramp |  | 0.3 s |
| Recorded: kill a worker |  | 0.1 s |

Live used the local cluster with recorded model answers. 60 cases were sent, one worker was killed, 11 cases carried on from a saved
step, all 60 finished, and none was set aside. "Every case finishes" runs in the background while the script moves on.

**What this rehearsal did not show:** three workers were already running from an earlier test, so the wait for new workers was not
timed. Allow for it before the 1:30 step, or press **1x** early as the checklist says.

## What the rehearsals changed

- The architect script said the approve button is off for an Analyst. It is not: the server refuses. The script now shows that.

## Again

```bash
cd frontend && node e2e/rehearse.mjs architect live     # or: architect replay, runtime live, runtime replay
```
