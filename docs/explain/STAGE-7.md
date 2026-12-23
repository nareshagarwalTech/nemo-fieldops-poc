# Stage 7 explained: explain, demo and harden

## What we built

The pages and scripts that let someone else check our choices, and the checks that keep the new services safe.

```
 committed results --> "Why this stack"     each choice, its numbers, and when to choose the other
                   --> "Architecture"       what runs, and what is only designed
                   --> two demo scripts --> rehearsed by a program that presses every button
```

To redraw it: one set of result files at the left. Everything on the right reads them, and nothing is typed twice.

## Why this and not the alternatives

- **The laptop, not a cloud cluster.** The control plane alone costs about 73 dollars a month, over our limit, and shows the same
  behaviour.
- **A recording behind every live step.** The model service is free and shared, so it can be slow on the day.
- **A program for the rehearsal.** It finds buttons that no longer do what the script says. It cannot practise the talking.

## Numbers to remember

| Number | From |
|---|---|
| A live case took 45 seconds from the button to a draft, in the rehearsal | `docs/REHEARSALS.md` |
| 16 browser tests and 278 backend tests | the test run in `docs/PHASE_NOTES.md` |
| 232 locked packages, 2 with an open advisory and no fix | `docs/SECURITY_SCANS.md` |

## What broke and how we found it

- **The script said a button was off, and it was not.** An analyst can press Approve, and the server refuses. That is the better
  demo, because it shows where the rule lives. The rehearsal found it.
- **A made-up test key looked real.** GitHub refused a push with a made-up Databricks token. The test now builds
  the token when it runs.

## Live-change exercise

Add a sixth recorded experiment to the Scale screen. Files: `eval/scale/experiments.py` (`EXPERIMENTS`) and
`frontend/src/domains/supplychain/screens/Scale.tsx` (`ORDER`). What must the file contain for the screen to show it?

## Quiz

Five questions, one at a time. Questions and model answers are added here afterwards.
