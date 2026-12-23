# DR-003: Which orchestration approach?

## Context

The exception team has several steps, and a run can wait hours for a person. Something must decide what runs next, keep the
state, and carry on after a crash. We built the same team three ways and compared them.

## Options

- **A plain Python loop.** The steps are function calls. It saves its state once, when it starts to wait for a person.
- **A LangGraph graph.** The same steps and prompts, as nodes. LangGraph saves the state after every step.
- **NeMo Fabric with Deep Agents.** One agent gets all the reading tools and one long instruction, and decides its own steps.

A fourth framework was cut to save time, as the plan allowed (`docs/BACKLOG.md`).

## How we tested

- **Quality:** eight cases, two of each kind, half of them unusual, three runs each. All three had the same tools, large
  model, code checks and time limit. The graph and the loop use the small model for triage. Fabric has no triage step.
- **Crash:** we killed the process in the middle of a case, three times each, and started another.
- **Waiting:** each run waited at least ten minutes for a person with no process alive, and then a new process finished it.
- **Load:** the same eight cases, sent again and again to the local cluster with recorded model answers.
- Run on 2026-12-23. A load test shared the Mac with the last hour, when the third Fabric run and the crash tests ran.
  Fabric's first run, before that, was about as slow, so this does not explain its times.
- **We corrected the scoring once.** The first version looked for the answer in a step that the Fabric agent does not have,
  and scored every Fabric answer as wrong. We found it because the runs showed drafts that the score said did not exist. The runs were scored
  again from their stored events, and not repeated. A test now covers it.

## Results

<!-- results:start -->
**The same cases, tools, models and limits**

| Approach | Right | Each run | Median time | 95% within | Tokens a case | Lines of own code |
|---|---|---|---|---|---|---|
| LangGraph graph | 24 of 24 | 8, 8, 8 | 44.5 s | 98.3 s | 43,113 | 97 |
| plain Python loop | 23 of 24 | 8, 7, 8 | 46.5 s | 92.7 s | 46,106 | 84 |
| Fabric with Deep Agents | 22 of 24 | 7, 7, 8 | 95.9 s | 182.5 s | 40,572 | 344 |

**Killed in the middle of a case, and left for 10 minutes at the approval**

| Approach | Carried on | Tokens lost | Time to a proposal after | Finished steps done again | Finished after the pause | Named stages in the trace |
|---|---|---|---|---|---|---|
| LangGraph graph | 3 of 3 | 0 | 42.3 s | 0 | 3 of 3 | 7 |
| plain Python loop | 0 of 3 | 30,645 | 45.4 s | 9 | 3 of 3 | 7 |
| Fabric with Deep Agents | 0 of 3 | 6,515 | 136.2 s | 0 | 3 of 3 | 2 |

Measured 2026-12-23, 3 runs of each variant. Source: `eval/results/lab/orchestration/summary.json`.
<!-- results:end -->

Both Fabric failures are the same case, DESK-24. It ran out of the five minutes that every version gets, and the third try
passed. The loop's one failure handed a case to a person without need. No version put a wrong action in front of a person.

**The same eight cases under load, with recorded model answers**

| Approach | 6 a minute, median | 95% within | 60 a minute, median | 95% within | Workers at 60 |
|---|---|---|---|---|---|
| LangGraph graph | 43.0 s | 49.0 s | 78.7 s | 123.0 s | 8 |
| plain Python loop | 46.9 s | 53.3 s | 81.0 s | 117.5 s | 8 |
| Fabric with Deep Agents | 130.1 s | 237.4 s | not run | not run | |

Source: `eval/results/scale/compare_*.json`, copied by hand and checked by a test. The graph and the loop behave the same under
load, so saving every step costs nothing we can see. Fabric starts a process of about 180 MB for each case. Eight cases at once
stopped a worker at its normal limit of 900 MB, so its workers got 1,600 MB. We did not run it at 60 a minute, because eight such
workers do not fit in the 9 GB machine.

## Decision

**Keep LangGraph for the exception team.** Quality does not decide it: 24, 23 and 22 of 24 are the same result. A crash does.
The graph carried on from its last saved step every time and lost nothing. The loop and Fabric started the case again, and the
loop repeated about 30,000 tokens of work. It costs us 97 lines of our own against 84 for the loop.

FieldOps stays on Fabric. It answers a question in one go, with nobody to wait for, and there one agent with tools fits.

## When I would choose the other option

- **The plain loop:** when a run takes seconds and may simply start again. It is the shortest, has nothing to learn, and was as
  good. We would move to the graph on the day we start to write our own checkpoints.
- **Fabric with Deep Agents:** when the steps cannot be known in advance, or when the harness and model must be easy to swap.
  It needed 5 model calls where the others needed 18, and cited the policy more often than the graph (18 against 13 of 24).
  It took about twice as long, because its calls are long and come one after another.

## What this test cannot tell us

- **Other versions of the team.** We wrote the steps first and gave them to all three. A team designed for Fabric might do
  better than one long instruction.
- **LangGraph running inside Fabric.** Version 0.7.1 ships no adapter for a LangGraph graph, so we did not test that pair.
- **Lines of code as a cost.** Fabric's 344 lines include `core/fabric_events.py`, which turns its events into our trace format
  and which FieldOps uses too. A second Fabric agent would not pay for it again.
- **Small differences.** 24 runs for each version cannot separate them on quality.

## For an interview

"I built the same agent team three ways, and quality did not separate them. I chose LangGraph because a killed run carried on
from its last step with nothing lost, and I would still use a plain loop for anything that can simply start again."
