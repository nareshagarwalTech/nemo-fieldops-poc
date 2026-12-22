# Stage 0 explained: baseline, audit and plan

## What we did

We checked what really works before changing it, then drew the line between the part every domain needs and the part
only maintenance needs.

```
              React shell  (domain switcher)
                     |
                  API (core)
        +------------+-------------+
        |                          |
  fieldops pack             supplychain pack
  Fabric + Deep Agents      LangGraph graph
        |                          |
        +-----> tool server / gateway <-----+
                     |
      core: tracing, events, store, roles, rails engine, evals
```

To redraw it: one shell, one API, two packs, one core. Packs point down at the core. The core never points up.

## Why this and not the alternatives

- **Core and packs, not a second repository.** A copy would be faster this week, but every fix to tracing or
  guardrails would then be made twice. Separate repositories win when different teams release on different dates.
- **Core and packs, not one app with `if domain ==` checks.** Checks spread to every file. The hello pack in the
  tests exists to catch the core quietly depending on maintenance.
- **A runner interface, not one framework everywhere.** An agent framework is a way to run a loop in which a model
  picks the next step. FieldOps lets the harness decide the steps, which suits open questions. Exception Desk needs
  fixed steps, a pause for a person and a restart after a crash, which suits an explicit graph. One interface lets us
  measure both.
- **Fabric is a layer, not a rival to LangGraph.** Fabric starts, configures and observes an agent; LangGraph defines
  what the agent does. NVIDIA's own example runs a LangGraph graph inside Fabric.

## Numbers to remember

| Number | From |
|---|---|
| 98 backend tests, 6 of 7 browser scenes passing (1 skipped) | `docs/PLATFORM_AUDIT.md` |
| 8 wrong blocks in 30 topic checks on real alerts | `docs/PLATFORM_AUDIT.md` |
| About $44 a month for FieldOps always on | `docs/COST_LOG.md` |

## What broke and how we found it

- **CI had been red for at least five runs.** Five type errors stopped the job before the tests, so nobody saw a test
  result there. Local tests passed, which hid it. Reading the CI log, not only the local result, showed it.
- **A guardrail refused the main demo.** Running the real alert, not the recorded one, showed it. Repeating the check
  showed it was chance on each call rather than a fixed rule: a model used as a judge can answer differently each time.
- **The cost estimate was low.** Counting real public addresses in the account gave three, not one.

## Live-change exercise

Add a third role, `supervisor`, that can read everything and approve nothing. Files involved today:
`backend/app/access.py`, `backend/app/main.py`, `frontend/src/lib/api.ts`, `frontend/src/components/SwitchBar.tsx`,
`backend/tests/test_access.py`. After Stage 1 it should be a change in one pack; compare the two.

## Quiz

Five questions, asked one at a time after the plan is approved. Questions and model answers are added here afterwards.
