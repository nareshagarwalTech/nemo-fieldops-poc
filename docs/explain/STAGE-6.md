# Stage 6 explained: serving a model on our own GPU (prepared, not run)

## What we built

Everything for one session of at most three hours on a rented GPU, and nothing that costs money yet. No server has run, so
there are no serving figures in this repository.

```
 laptop --terraform--> one GPU machine (no open port, stops itself after 3 hours)
                          |
                          |-- vLLM --\
                          |           same weights, same 64 recorded prompts
                          |-- NIM  --/   1, 2, 4, 8, 16, 32 at once, three times
                          |
                       results --> storage bucket --> repository --> terraform destroy
```

To redraw it: one machine, two servers that take turns, one set of prompts, one bucket.

## Why this and not the alternatives

- **The small model, not the large one.** The large one needs several cards. The small one fits on a single 48 GB card when
  its weights are stored in four bits, and it is the one we would run ourselves first.
- **NIM against plain vLLM, on the same card with the same weights.** Any other comparison measures the card or the
  weights. NIM often runs vLLM inside, so expect similar speed. What NIM sells is a tested package, a profile for each card
  and support. vLLM wins when you want the newest feature or full control.
- **A hosted service against both.** We compare waiting time only. The free key's limit makes a throughput test unfair.
- **Recorded prompts, not random text.** Our prompts are long and our answers short. A server can be fast on one mix and
  slow on another.
- **Cost for each million tokens depends on being busy.** It is the hourly price divided by the tokens made in that hour.
  An idle card makes it endless.

## Numbers to remember

| Number | From |
|---|---|
| The small model needs 66 GB at full precision and 32 GB in four bits | NVIDIA's support matrix, in `docs/STACK_NOTES.md` |
| The card has 48 GB | the same place |
| $2.24 an hour, about $5 for the session | AWS price list, in `docs/GPU_SESSION.md` |

## What broke and how we found it

- **The first format we chose cannot run on that card as NIM.** The support matrix lists it only for the newer Blackwell
  cards. Reading before renting saved a session.
- **The account may not start any GPU machine.** Its limit is zero, and only its owner can ask for more.

## Live-change exercise

Add 64 requests at once to the test. Files: `eval/lab/serving/measure.sh` and `eval/lab/serving/load.py`. Which figure would
you expect to get worse first, and why?

## Quiz

Five questions, one at a time. Questions and model answers are added here afterwards.
