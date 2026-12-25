# DR-001: Which model for which step?

## Context

A case has easy steps and hard ones. Triage puts it in one of four kinds. Planning picks who looks. The specialists read
data and contracts, and the reviewer decides. We wanted to know where a small model is enough.

## Options

- One model everywhere: each of the six hosted models that answered a tool call on 2026-12-22.
- A router: the small Nemotron Lightning does triage and is asked again of the large Nemotron Super when it is not sure.
  Every other step uses Super.

Left out: models outside NVIDIA's catalogue. We have no key for one, so this record cannot say how they compare.

## How we tested

- **Whole team:** eight cases, two of each kind, half of them unusual. None was looked at while the prompts were written.
  Three runs each, one case at a time, at most 40 model calls and 280 seconds a case.
- **One step alone:** triage on 20 cases and planning on 10, three runs each.
- The prompts, tools, checks and limits were the same for all. The prompts were written with Super, which favours it.
- Run on 2026-12-23 against NVIDIA's hosted service. Load tests used the same Mac for part of the time. They do not touch
  the hosted models, but they can add a little to the times. Versions are in the JSON file.

## Results

<!-- results:start -->
**The whole team with one model everywhere, and the router**

| Model | Right | Each run | Wrong tool calls | Median time | 95% within | Tokens a case |
|---|---|---|---|---|---|---|
| router (small, then large) | 24 of 24 | 8, 8, 8 | 6 | 42.0 s | 75.2 s | 42,853 |
| nvidia/nemotron-3.5-super-vl-120b-a12b | 23 of 24 | 8, 8, 7 | 18 | 41.0 s | 81.7 s | 41,386 |
| nvidia/nemotron-3.5-lightning-30b-a3b | 16 of 24 | 6, 5, 5 | 23 | 48.3 s | 71.7 s | 48,990 |
| nvidia/nemotron-3-ultra-550b-a55b | 23 of 24 | 7, 8, 8 | 0 | 48.6 s | 68.5 s | 41,058 |
| nvidia/nemotron-3-nano-omni-30b-a3b-reasoning | 18 of 24 | 7, 7, 4 | 24 | 34.5 s | 54.0 s | 35,114 |
| qwen/qwen4-35b-a3b | 0 of 24 | 0, 0, 0 | 1 | – | – | – |
| poolside/laguna-xs-2.1 | 17 of 24 | 6, 6, 5 | 9 | 49.9 s | 86.1 s | 33,757 |

**Triage alone**

| Model | Right | Each run | Median time | 95% within | Tokens |
|---|---|---|---|---|---|
| nvidia/nemotron-3.5-super-vl-120b-a12b | 60 of 60 | 20, 20, 20 | 1.1 s | 3.8 s | 371.0 |
| nvidia/nemotron-3.5-lightning-30b-a3b | 60 of 60 | 20, 20, 20 | 1.0 s | 3.4 s | 375.5 |
| nvidia/nemotron-3-ultra-550b-a55b | 60 of 60 | 20, 20, 20 | 1.2 s | 4.1 s | 374.0 |
| nvidia/nemotron-3-nano-omni-30b-a3b-reasoning | 60 of 60 | 20, 20, 20 | 1.1 s | 3.6 s | 379.0 |
| qwen/qwen4-35b-a3b | 60 of 60 | 20, 20, 20 | 55.5 s | 80.7 s | 458.0 |
| poolside/laguna-xs-2.1 | 60 of 60 | 20, 20, 20 | 1.0 s | 5.5 s | 382.5 |

**Planning alone**

| Model | Right | Each run | Median time | 95% within | Tokens |
|---|---|---|---|---|---|
| nvidia/nemotron-3.5-super-vl-120b-a12b | 30 of 30 | 10, 10, 10 | 3.4 s | 9.6 s | 639.5 |
| nvidia/nemotron-3.5-lightning-30b-a3b | 30 of 30 | 10, 10, 10 | 2.8 s | 5.0 s | 634.0 |
| nvidia/nemotron-3-ultra-550b-a55b | 30 of 30 | 10, 10, 10 | 4.9 s | 11.7 s | 682.5 |
| nvidia/nemotron-3-nano-omni-30b-a3b-reasoning | 23 of 30 | 6, 7, 10 | 2.6 s | 4.8 s | 602.5 |
| qwen/qwen4-35b-a3b | 28 of 30 | 10, 10, 8 | 75.0 s | 280.1 s | 911.0 |
| poolside/laguna-xs-2.1 | 27 of 30 | 9, 9, 9 | 2.7 s | 5.1 s | 577.5 |

Measured 2026-12-23, 3 runs of each variant. Source: `eval/results/lab/models/summary.json`.
<!-- results:end -->

No model put a wrong action in front of a person. When a model failed, it ran out of its budget or handed the case to a
person without need.

## Decision

**Keep the router: Lightning for triage, Super for the rest.** It was right in 24 of 24, and Super alone in 23. That is one
case, so read it as the same quality. The gain is also small, because triage is one short call out of about 18. The router
earns its place by showing where the next saving is: planning, where Lightning was right in 30 of 30 and a little faster.

Lightning everywhere is not good enough. It was right in 16 of 24. In six it used all 40 calls without an answer.

This is what the product does by default, so nothing changes.

## When I would choose the other option

- **Super everywhere:** when one model is simpler to run than two. On our own server a second model needs its own memory.
- **Ultra:** when the explanation matters more than time. It cited the expected policy section in 20 of 24 cases, against 13
  for Super. It was as often right, and about 8 seconds slower at the median.
- **Lightning everywhere:** after giving it narrower tools or training it on closed cases, and only if this test then passes.

## What this test cannot tell us

- **Small differences.** With 24 results, one or two cases more or less mean nothing.
- **Qwen's quality on the whole job.** It was right in triage, but needed about 55 seconds for one short answer. Every whole
  case ran out of time. That is about the hosted service on that day, not about the model.
- **Cost.** The free key has no price for a token. We report tokens instead.

## For an interview

"I tested each step alone and then the whole team, and found that a small model is perfect for triage and fails the whole job.
So we route, and I can say honestly that the saving so far is small and that planning is the next step to move."
