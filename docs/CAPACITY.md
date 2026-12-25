# Capacity: how much for how many exceptions?

This joins two measurements. The evaluation says what one case needs from the model. The local cluster says how many cases
one worker finishes. `make capacity` fills the tables from the committed results, and a test compares them.

<!-- capacity:start -->
| Measured input | Value | From |
|---|---|---|
| Model calls for one case | 16.5 | `eval/results/desk/scorecard.json` |
| Tokens for one case, in and out | 44,559 and 3,812 | the same file |
| Cases one worker finishes in a minute | 9.03 (63.2 a minute with 7 workers) | `eval/results/scale/limit.json` |
| Processor use of one worker | 53 thousandths of a core | the same file |
| Output tokens a second from one GPU | not measured | the GPU session (`docs/GPU_SESSION.md`) |

| Exceptions an hour | Workers | Model requests a minute | Tokens in and out a minute | GPUs | Times the free key |
|---|---|---|---|---|---|
| 60 | 1 | 16.5 | 44,559 and 3,812 | not measured | 0.4 |
| 600 | 2 | 165.0 | 445,590 and 38,120 | not measured | 4.1 |
| 6,000 | 16 | 1,650.0 | 4,455,900 and 381,200 | not measured | 41.2 |

**What gives first:** the model's request limit. At about 40 requests a minute, the free key is full at 145 exceptions an hour, which 1 worker(s) can carry.
<!-- capacity:end -->

## What is assumed

- The next month's cases look like the 60 seeded ones, in the same proportions.
- We plan to use 70% of what was measured, so that a peak or a lost worker fits.
- A worker's speed was measured with recorded model answers at their recorded pace. A slower model means fewer cases for
  each worker, because a worker mostly waits.
- The free key's limit of about 40 requests a minute is what its users report. We did not measure it.
- Load is spread evenly over the hour. If a day's cases arrive in one hour, plan for that hour.

## What this cannot tell you

- **GPUs.** No server of our own has run, so the column stays empty until the GPU session.
- **The large model.** The GPU session covers the small one. The large one needs more than one card.
- **The database and the event log at cloud size.** Both ran as one copy on a laptop.
