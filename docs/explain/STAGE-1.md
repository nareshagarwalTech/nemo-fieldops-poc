# Stage 1 explained: one core, many domains

## What we built

FieldOps used to be one program. It is now a small core plus a "pack" that holds everything about maintenance. A pack is
one Python object that tells the core what the domain has: its roles, tools, agents, safety rules and routes.

```
   React shell  --- asks /api/domains --->  API built by create_app([packs])
       |                                          |
  domains/fieldops (screens)              +-------+--------+
                                          |                |
                                   packs/fieldops    tests/hello_pack
                                          |                |
                                          v                v
      core:  run loop | rails engine | events | store | access | tracing
                                                  |
                                          SQLite or Postgres
```

To redraw it: shell on top, packs in the middle, core at the bottom. Arrows only point down.

What happens in one run: the route calls `stream_run`, which loops over `run()`. `run()` checks the question with the
rails, starts the pack's agent, passes its events on, checks the evidence, checks the answer, and sends one last event.
Every event is stored as it is sent. The pack supplies the agent and the evidence check. The core does the rest.

## Why this and not the alternatives

- **An explicit object, not a plug-in finder.** `PACKS = (fieldops.load(),)` is one line you can read. Automatic
  discovery wins when other teams ship packs you do not know about.
- **An agent interface of three methods (`events`, `result`, `aclose`).** The core does not know whether Fabric, LangGraph
  or plain code is behind it. That is what makes the orchestration bake-off fair. If we only ever had one framework, the
  layer would be cost without benefit.
- **Tools say what they can touch: `read` or `draft`.** There is no `approve` or `execute` value. "No model can approve"
  is then something the type does not allow, not something a prompt asks for. Plain code beats a guardrail model here
  because the rule is exact.
- **SQLite and Postgres behind one class.** SQLite is one file and suits one process. Postgres wins as soon as several
  workers write at once, or a decision must survive the container being replaced. Exception Desk needs both.
- **An approval is one conditional update.** "Set approved where status is still pending" lets the database pick one
  winner if two people click together. Reading first and writing second would let both win.
- **FieldOps keeps its old URLs.** Putting it under `/api/fieldops` would be neater, but it would break recorded demos and
  links for no gain.

## Numbers to remember

| Number | From |
|---|---|
| 129 backend tests, up from 98, old assertions unchanged | `docs/PHASE_NOTES.md`, Stage 1 |
| 2 packs load through one interface in the tests | `backend/tests/test_pack.py` |
| 5 new event types for graphs, approvals and actions | `docs/EVENTS.md` |

## What broke and how we found it

- **The core had a hidden FieldOps assumption.** The evidence check ran only if the pack also had a rails engine. The
  hello pack has no engine, so its unsupported answer went through. Its test failed, and the two are now separate.
- **Tests began to fail at random places.** The suite had grown past 30 runs, and the app's own limit is 30 runs in 10
  minutes. The limit was right; the tests now reset it.
- **The first live run in the image failed.** The error said the disk was full. The shared Docker disk was at 100 percent.
  Reading the message first saved a hunt through the refactor.
- **One eval row got worse and was not a regression.** The grader looks for refusal words in the first sentence, and a
  good answer began with "I cannot cite the manual". Read the output before you trust the score.

## Live-change exercise

Add a third role, `supervisor`, that can read everything and approve nothing. Files involved now:
`backend/packs/fieldops/__init__.py`, `backend/packs/fieldops/router.py`, `frontend/src/shell/lib/api.ts`,
`frontend/src/domains/fieldops/components/SwitchBar.tsx`, `backend/tests/test_access.py`. Compare with the Stage 0 list:
the login code no longer changes.

## Quiz

Asked after the Stage 0 quiz. Questions and model answers are added here afterwards.
