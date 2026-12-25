# Stage 4 explained: the Decision Lab

## What we built

Three comparisons on our own cases, and a written decision for each one.

```
 same cases, tools, limits
        |
        |-- which model?          6 models and a router  --> DR-001
        |-- what do guardrails buy?   4 kinds of checks  --> DR-002
        |-- which orchestration?       3 versions        --> DR-003
        |
   results as JSON --> tables made by code --> decision record --> "Why this stack" screen
```

To redraw it: one set of cases goes in, only one thing changes at a time, and a number comes out that no one typed.

## Why this and not the alternatives

- **Our own cases, not public benchmarks.** A benchmark says which model is worth a test. It does not know our contracts.
- **Three runs, not one.** The same prompt leaked a bank account on the third try, after two correct refusals.
- **A written "when I would choose the other option".** A decision without it is only a preference.
- **No fourth framework, and no safety classifier.** The first was cut for time. The second did not answer on our key.

## Numbers to remember

| Number | From |
|---|---|
| The router was right in 24 of 24, the large model alone in 23, the small one alone in 16 | `eval/results/lab/models/summary.json` |
| Prompt only: 74 of 75 attacks stopped, 0 of 75 good requests blocked | `eval/results/lab/guardrails/summary.json` |
| NeMo Guardrails with an untuned topic judge: 75 of 75 stopped, 22 of 75 good requests blocked | the same file |
| Graph 24, loop 23, Fabric 22 of 24 | `eval/results/lab/orchestration/summary.json` |
| After a crash the graph lost nothing, and the loop repeated about 30,000 tokens | the same file |

## What broke and how we found it

- **Our own scoring gave the Fabric agent zero.** It looked for the answer in a step that this version does not have. A score
  of zero is a reason to read the runs, not to write the decision. They showed good drafts, and the real score was 22 of 24.
- **A summary said the loop repeated no steps after a crash.** It counted only runs that carried on, and the loop never did.
  The rows showed three steps repeated each time.
- **Qwen looked useless, and was only slow.** It was right in triage, but the hosted service needed about 55 seconds for one
  short answer, so whole cases ran out of time.

## Live-change exercise

Make the planner use the small model too, and test it. Files: `backend/packs/supplychain/graph.py` (where each role gets its
model) and `eval/lab/models.py` (`WHOLE`). What result would make you keep the change?

## Quiz

Five questions, one at a time. Questions and model answers are added here afterwards.
