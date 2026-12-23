# Platform plan (Stage 0, 2026-12-22): waiting for approval

How FieldOps becomes one of two packs on a shared core. Based on `docs/PLATFORM_AUDIT.md`. Stage 1 starts only after
Naresh says "go".

## 1. Layout

```
backend/
  core/            tracing, events, store, access, rails engine, model client, retrieval,
                   tool-server base, gateway base, runner base, app factory, pack interface
  packs/
    fieldops/      today's agent, tools, CMMS, telemetry, routes, guardrails, evals hooks
    supplychain/   Exception Desk (from Stage 2)
  serve.py         same single-process entry point
frontend/src/
  shell/           navigation, domain switcher, run context, trace, help
  domains/fieldops/, domains/supplychain/
eval/              shared harness; each pack supplies its golden set and metrics
data/              FieldOps paths stay; supply chain data goes under data/supplychain/
```

Rule: a pack may import `core`; `core` never imports a pack, and packs never import each other. A test enforces it.

## 2. Pack interface

A pack is one frozen dataclass, `PACK`, in `packs/<name>/__init__.py`. The shape, for approval:

| Field | Type | FieldOps value |
|---|---|---|
| `id`, `title` | text | `fieldops`, "FieldOps Copilot" |
| `roles`, `default_role`, `approver_roles` | names | technician and planner; technician; planner |
| `tools` | list of tool specs: name, function, read or write, allowed agent roles | the five tools |
| `agents` | name to builder; a builder takes run options and returns a runner | `default`: Fabric with Deep Agents |
| `rails` | config folder, switchable rails, refusal texts, extra tool checks | `guardrails/`, today's switches |
| `finalise` | turns a finished run into the final event and checks its evidence | citation check, work-order lookup |
| `router` | FastAPI router with the pack's own routes | alerts, assets, work orders, dashboard, data |
| `evals` | golden set path, metrics, smoke thresholds | today's 30 questions |
| `seed` | function that regenerates its data | `make data` |

A **runner** has one method, `run(request) -> stream of core events`. The Fabric agent, the LangGraph graph and the
plain loop for bake-off B all sit behind it, so the API, trace view and evals do not know which one ran.

UI routes and help entries are declared on the frontend side, in `domains/<name>/index.ts`, because they are
TypeScript. The API lists the packs it has loaded, and the shell shows only those.

New event types: `node_started`, `node_finished`, `awaiting_approval`, `action_applied`, `action_confirmed`. The
existing types keep their names and fields.

## 3. Migration order (Stage 1)

One commit each, with the full FieldOps suite green after every one.

1. Move the leaf modules to `core`: tracing, paths, models, model client. This removes the circular imports.
2. Move events, store and access. Add `domain` and `tenant` columns with FieldOps defaults. Roles come from the pack.
3. Put a store interface in front of runs, audit and approvals, with SQLite and Postgres behind it.
4. Split the rails engine from the FieldOps rails config.
5. Split the runner: streaming, budget and heartbeat in `core`; Fabric config and `finalise` in the pack.
6. Move tools, CMMS, telemetry and retrieval. The tool server takes its list from the pack.
7. Turn `main.py` into an app factory that mounts the core routes and each pack's router. FieldOps URLs do not change.
8. Move evals, generators and the Dockerfile paths.
9. UI shell and domain switcher, listing FieldOps only.
10. Add the "hello" pack in tests.

## 4. Proof that FieldOps is unchanged

- All 98 backend tests, 15 frontend tests, 3 live tests and 7 browser scenes. Assertions do not change.
- A route snapshot: the list of FieldOps paths, methods and response schemas, saved before the move and compared after.
- The recorded replay runs must still parse against the regenerated event schema.
- The rails eval and one live alert run, before and after.
- The hello pack loads, runs and streams through the same interface, with no work orders, manuals or assets.
- The image builds and passes the local smoke check.

## 5. Estimates

"Build" is my working time, including waiting for live model runs. "You" is review, accounts and explain-back. Both
are estimates; the live model runs are the part most likely to overrun, because the hosted endpoints limit them.

| Stage | Build | You | Main uncertainty |
|---|---|---|---|
| 1 Core and packs | 2 to 3 h | 5 to 7 h | patch points in tests |
| 2 Data, events, lakehouse | 3 to 5 h | 6 to 9 h | Databricks Free Edition behaviour |
| 3 Agents, gateway, UI, evals | 5 to 8 h | 10 to 15 h | live evals under rate limits |
| 4 Bake-offs A, C, B | 8 to 14 h | 12 to 16 h | number of models times cases times runs |
| 5 Scale | 4 to 7 h | 8 to 12 h | memory on this Mac |
| 6 GPU session | 2 h, then up to 3 h paid | 4 to 6 h | quota, model fit |
| 7 Explain, demo, harden | 3 to 4 h | 8 to 12 h | rehearsals |

Your column adds up to 53 to 77 hours, about a third of the four weeks in the spec. It, not the build, sets the pace.

## 6. What I would change in the spec, and why

1. **"Tests pass unchanged" should mean unchanged assertions.** 16 places in the tests patch a module by name
   (`runner.Fabric`, `main.run_agent`). Moving the code means changing imports and patch targets. Keeping old names alive as aliases
   would let patches silently miss. I propose import and patch-target edits only, in each move commit.
2. **Do not rely on embeddings before Stage 6.** The policy researcher and case memory need document search in Stage 3,
   and the hosted embedding models have been down since 2026-12-20. I propose LanceDB keyword search as the working
   default, with vectors switched on when an embedder is available, and the screen saying which is in use. Keyword
   search was tried on the 120 manual chunks and works in the installed version. Its quality has not been measured.
3. **Call Databricks through its SQL statement REST API with `httpx`.** Adding `databricks-sql-connector` moves
   `python-dateutil` from 4.0.0 back to 2.9.0. The REST route adds no package.
4. **Measure false blocks properly in bake-off C.** Five normal questions missed a rail that wrongly blocked 8 of 30
   alert checks. I propose every real trigger in the normal set, repeated at least 5 times.
5. **Bake-off B has a third layering to mention.** Fabric can host a plain LangGraph graph through a small dedicated
   adapter; NVIDIA ships an example for 0.7.1, our pinned version. So "LangGraph or Fabric" is not a strict choice. I
   would keep the three variants and describe this one as designed, not built, unless you want it measured.
6. **Size the bake-offs after Stage 3.** At the roughly 40 requests a minute the spec quotes, and assuming 8 model
   calls a case, 60 cases three times is 1,440 calls, or about 36 minutes a variant. The 8 is an assumption until
   Stage 3 measures it.
7. **The 50 dollar limit is already used up while FieldOps is live.** See `docs/COST_LOG.md`. A GPU session cannot
   fit in a month in which the stack stays on.

## 7. Confirmed for later stages

- **LangGraph 1.3.5** (already in the lockfile) has `interrupt` and `Command`. On resume a node runs again from its
  first line, so the draft is written in its own node and the approval node only waits. The SQLite checkpointer is
  installed. No LangGraph change is needed.
- **New packages resolve without moving any pin:** `langgraph-checkpoint-postgres` 3.3.0, `psycopg` 3.3.10, `duckdb`
  2.0.1, `confluent-kafka` 2.16.2. Trial resolve only; nothing was added.
- **Relay 0.11.3** includes a LangGraph integration (`nemo_relay.integrations.langgraph`), so the graph can produce
  the same kind of trace.
- **GPU session:** `g6e.2xlarge` (L40S, 48 GB) is $2.24208 an hour on demand in Ohio, so three hours is about $6.73
  before disk and traffic, inside the 15 dollar session limit. Which Nemotron model fits is a Stage 6 check.
- **This Mac:** M4 Pro, 14 cores, 24 GB of memory, 228 GB of free disk. Disk is fine. Memory is tight: 6.9 of 8 GB of
  swap was in use, and the shared Colima machine already runs about 31 containers, most of them for other projects. Stage 5 gets its
  own Colima profile of about 8 GB, run while those are stopped by you.
