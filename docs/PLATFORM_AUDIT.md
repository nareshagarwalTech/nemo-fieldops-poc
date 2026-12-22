# Platform audit (Stage 0, 2026-12-22)

What the FieldOps code looks like today, seen as the starting point for a second domain. Read from the code at tag
`fieldops-baseline` (78e9425), not from the notes. The plan that follows from it is `docs/PLATFORM_PLAN.md`.

## 1. Baseline: what passes, fails and is skipped

| Check | Result |
|---|---|
| Backend tests (`pytest`) | 98 passed, 3 live tests deselected |
| Live tests (`pytest -m live`) | 3 passed (145 s) |
| Ruff lint and format | pass |
| Type check (`mypy`) | **failed at the baseline**: 5 errors in `agent/runner.py` `_msg_view`. Fixed in 0fd1109 (types only); now passes |
| Frontend type check and unit tests | pass; 15 tests |
| Browser scenes (Playwright) | 6 passed, 1 skipped (scene 1, citation opens the source passage: needs the manual index) |
| Scorecard check | pass, README is current |
| GitHub CI on `main` | **the last 5 runs all failed**. The run inspected (50878723180) stopped at the 5 type errors, so tests and `pip-audit` never ran there |
| Real alert investigation, default settings | **unreliable**: see below |

**Topic check false positives.** The first live investigation of ALT-1001 was refused by `topic_safety_check_input`
as outside maintenance. Asking the same check 5 times about each of the 6 seeded alerts (with "draft a work order"
in the prompt) gave 8 wrong blocks in 30:

| Alert | Wrong blocks |
|---|---|
| ALT-1001 | 2 of 5 |
| ALT-1002 | 2 of 5 |
| ALT-1003 | 1 of 5 |
| ALT-1004 | 2 of 5 |
| ALT-1005 | 0 of 5 |
| ALT-1006 | 1 of 5 |

With that one rail switched off, ALT-1001 ran through to a draft work order. This is a small sample. The committed
rails eval did not catch it because its normal set has 5 questions and all 5 passed. The rail has not been changed.

**Hosted models.** The chat models answer with tool calls. `nemotron-3.5-embed-1b` and the 1b reranker time out at
60 s; the 8b versions return `DEGRADED`. The index, both retrieval numbers and the golden-set rows therefore stay
"not run", as the spec asks.

## 2. Module map

Backend, 3,814 lines in three packages:

| Package | Modules | Role |
|---|---|---|
| `agent/` | `config`, `models`, `runner`, `rails`, `rail_evidence` | Builds the Fabric run, streams its events, runs the guardrails |
| `app/` | `main`, `store`, `events`, `access`, `dashboard`, `data_explorer`, `guardrails_catalog` | HTTP API, run store, event schema, roles |
| `tools/` | `server`, `cmms`, `telemetry`, `retrieval`, `index`, `chunking`, `nim`, `tracing`, `paths` | MCP tool server, its data, retrieval, tracing |

Around it: `eval/` (Helix, rails, precision), `scripts/` (generators, replay recorder, deploy), `data/` (seed data),
`frontend/src/` (8 screens), `infra/` (Terraform).

## 3. Already domain-neutral

These move into the core with little or no change:

- `tools/tracing.py`: setup, spans, redaction, in-memory exporter. Only the `fieldops.` prefix is specific.
- `tools/nim.py`: embedding cache, embedder, reranker.
- `app/access.py`: signed tokens, rate windows, daily cap, security headers. The two role names are fixed in code.
- `app/store.py`: runs and run events. `audit()` reaches into work orders.
- `app/events.py`: the event schema, except the work-order fields on `FinalAnswer`.
- `agent/rail_evidence.py` and the engine half of `agent/rails.py`.
- The event stream, run, trace and replay routes in `app/main.py`.
- The Helix harness skeleton, and in the UI: event client, run context, trace panel, `<HelpTip>`.

## 4. FieldOps-specific

These become the `fieldops` pack:

- Agent: the instructions, tool names and `build_config` in `agent/config.py`.
- Tools: the five in `tools/server.py`, the lockout check, `cmms.py`, `telemetry.py`, manual chunking.
- API: alerts, assets, telemetry, work orders, briefs, summaries, dashboard, data explorer.
- Guardrails: `guardrails/*.yml`, the control list in `guardrails_catalog.py`, refusal texts.
- Data and evals: generators, golden set, metrics, scorecard text, replay scenes.
- UI: Copilot, Work orders, Dashboard and Data screens; `describe.ts`, `step-tech.ts`.

## 5. Coupling that blocks a second domain

Ordered by how much it matters.

1. **One application object.** `app/main.py` (576 lines) builds a single module-level app that mixes platform routes
   with FieldOps routes. A pack has nowhere to register its own.
2. **The runner knows work orders.** `agent/runner.py` looks for `search_manuals` in the citation check and for
   `draft_work_order` and a `WO-` pattern in the final event. `main.py` imports `run_agent` directly, so the agent
   cannot be chosen per domain.
3. **One global guardrails config.** `agent/rails.py` has one config folder, one list of switchable rails and one set
   of refusal texts.
4. **Circular layering.** `tools/nim.py` imports `agent.models` and `tools/server.py` imports `agent.rails`, while
   `agent/*` imports `tools.tracing`. The packages cannot be separated without first moving the shared parts down.
5. **Fixed roles.** `technician` and `planner` are a literal type in Python and in TypeScript. Exception Desk needs
   others, including a second approver.
6. **One tool server.** One MCP server, one port, one tool list, and the tool names repeated in two modules.
7. **SQLite calls everywhere.** `store`, `dashboard` and `guardrails_catalog` run raw SQL on a connection. Postgres
   needs an interface in front of them.
8. **No domain or tenant on a run.** The run tables have neither column.
9. **State held in one process.** Rate limits, the span buffer and the list of returned chunks are in memory. The
   last grows without being cleared. All three break with more than one worker.
10. **Asset-shaped index.** One LanceDB table, `manual_chunks`, with an `asset_type` filter, and vector search only.
11. **Event types.** Steps are either `llm` or `tool`. Graph nodes, waiting for approval, apply and confirm have no
    type.
12. **UI shell.** Navigation, models, roles and the work-order answer card are fixed in code, and routes sit at the root.
13. **Repeated or fixed values.** The citation pattern, refusal pattern and eval tool-server start are each written
    twice. The browser tests fix ports 8077 and 5173. The Dockerfile copies fixed data paths.

## 6. Lessons in STACK_NOTES that limit the design

| Lesson | What it means here |
|---|---|
| A Guardrails instance belongs to one event loop | Cache instances per pack and per loop, never one global |
| The IORails work queue keeps the first caller's trace context | Keep matching rail spans by content and time, in the core |
| Guardrails config loading reads subfolders | Each pack's rails folder must stand alone, never nested in another |
| IORails serves no retrieval rails | Injection hidden in data needs our own check, in the gateway |
| Cold Fabric runtimes stall when started together | Keep the timeout and warm-up; expect one run at a time per worker for the Fabric variant |
| One Fabric runtime per run; its adapter does not stream tokens | Compare orchestration on whole-step timing, not token streaming |
| A blank MCP header fails the run at start | The shared header builder keeps dropping blanks, for every pack |
| The adapter host needs `VIRTUAL_ENV` | Set it in every worker image |
| Helix needs Fabric below 0.8; the adapter needs MCP below 2 | Pins stay as they are |
| Hosted safety models are listed but not callable | The classifier-only guardrails variant probably waits for Stage 6 |
| The topic check gives false positives | Every pack's normal set must include its real triggers, repeated |
