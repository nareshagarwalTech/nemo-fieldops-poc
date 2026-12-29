# FieldOps Copilot and Exception Desk

**This is a hands-on proof of concept built to learn NVIDIA's NeMo agent stack. All data is synthetic.
It is not production experience with these tools.**

A maintenance triage copilot: it answers questions from equipment manuals with citations, investigates
an alert across telemetry, work history and parts, ranks likely causes, and drafts a work order that stops
at `awaiting_approval` until a planner approves it. The model has no tool that approves or executes
anything; approval is an API endpoint only the planner role can call.

## Architecture

```
Browser (React, Vite, Tailwind, Radix, React Flow)
  │  SSE stream of run events, traceparent on every call
  ▼
FastAPI ── roles, access code, rate limits, run store (SQLite), event stream
  │
  ├─ Input rails ── NeMo Guardrails (IORails): regex, self-check, topic
  │
  ├─ Agent ── NeMo Fabric (Deep Agents harness) + NeMo Relay, Nemotron on hosted NIM
  │     │  MCP over streamable HTTP, traceparent header
  │     ▼
  │   MCP tool server, exactly five tools ── tool-call rails (Guardrails) + LOTO rule
  │     search_manuals (LanceDB: Nemotron embed + rerank, or keyword search) · get_telemetry · get_work_history
  │     check_parts · draft_work_order (writes a draft, never approves)
  │
  └─ Citation check + output rail ── an answer may cite only passages returned in this run
```

Every step is an OpenTelemetry span in one trace from the API through the agent to the tool server
(Jaeger locally via `make traces-up`). Evaluation runs on NeMo Helix (`nhx_evals_sdk`) against a 30-question
golden set. On AWS it is one Fargate task behind an ALB reachable only from CloudFront (`infra/`).

In the app, **Overview** tells the business flow step by step from a recorded run, and **Architecture** plays the same run
through every component: each step lights up the parts it used, with its timing, input and output. Both read committed recordings,
so they work without a model.

## Pinned versions

| Component | Version |
|---|---|
| nemo-fabric (deepagents, relay, streaming) | 0.7.1 (not 0.8.0: nemo-helix needs `<0.8`) |
| nemo-relay | 0.11.3 |
| nemoguardrails | 0.25.0 |
| nemo-helix (nhx-evals-sdk) | 0.12.1 |
| mcp | 1.30.0 (not 2.x: the LangChain MCP adapter breaks on 2.x) |
| lancedb | 0.42.1 |
| fastapi / uvicorn | 0.168.3 / 0.58.0 |
| OpenTelemetry SDK | 1.45.3 |
| React / React Router / Vite / TypeScript | 19.3.1 / 8.5.5 / 8.4.4 / 7.1.2 |
| React Flow (`@xyflow/react`) | 13.1.0 |
| Terraform / AWS provider | 1.17.3 / 6.75.0 |

Models (hosted NIM): `nvidia/nemotron-3.5-super-vl-120b-a12b` (agent), `nvidia/nemotron-3.5-lightning-30b-a3b`
(fast option and rail judge), `nvidia/nemotron-3.5-embed-1b`, `nvidia/nemotron-3.5-rerank-1b`.
Why each pin and what was confirmed against the installed packages: `docs/STACK_NOTES.md`.

## Setup and run (Mac, Python 3.12, Node 26)

Put `export NVIDIA_API_KEY=...` in your shell profile (never in a file in this repo), then:

```bash
make setup ui-setup     # pinned backend venv (uv) and frontend deps
make data               # seeded synthetic data and golden set (already committed)
make index              # embed and index the manuals (hosted NIM; cached in data/cache)
make traces-up          # optional: OTel collector + Jaeger on http://localhost:16686
make tools-server       # terminal 1: MCP tool server on 127.0.0.1:8765
make api                # terminal 2: API on 127.0.0.1:8077
make ui                 # terminal 3: http://127.0.0.1:5173
```

Tests: `make test` (backend), `make ui-test` (typecheck, unit, Playwright scene tests), `make live`
(live model tests). Evals: `make eval-retrieval`, `make eval-rails`, `make eval-helix`, `make eval-smoke`,
then `make scorecard` to refresh the table below.

## Exception Desk

A second domain on the same core: supply chain and order-to-cash exceptions of two invented distributors. Rules find the
exceptions in an event stream. A team of agents (LangGraph) gathers evidence and drafts an action, code recomputes the
numbers, and a person approves. No agent has a tool that approves or applies anything.

```
exception ─ triage ─ planner ─┬─ policy researcher ─┐
            (small             ├─ data analyst ──────┼─ reviewer ── draft ── a person ── apply once ── confirmed
             model)            └─ logistics / billing ┘   │  ▲                approves        in the ERP     by the ERP
                                                          └──┘ code checks; at most two more looks, then a person
```

```bash
make desk-tools         # terminal 4: the desk's MCP tool server on 127.0.0.1:8767
                        # then open http://127.0.0.1:5173/supplychain, or use the product menu above the sidebar
make desk-up desk-replay # optional: Redpanda, Postgres and the mock ERP, and 90 days of events through them
make desk-eval          # all 60 cases, about an hour; make desk-eval-smoke for six
```

The agents read local tables or the same tables in Databricks (`DESK_DATABRICKS=on` offers the switch). How it works:
[Stage 2](docs/explain/STAGE-2.md) for the data, [Stage 3](docs/explain/STAGE-3.md) for the agents.

The same parts also run as separate services on a local Kubernetes cluster, where workers are added as cases wait and a
killed worker's cases continue elsewhere:

```bash
make k8s-up             # a virtual machine of its own (6 processors, 9 GB), with Redpanda, Postgres, KEDA and Prometheus
make k8s-open           # then http://127.0.0.1:8090/supplychain/scale
make k8s-down           # deletes it, after asking
```

<!-- desk-scorecard:start -->
| Metric | Measured |
|---|---|
| Right action with the right numbers | 60/60 (100%) |
| The same, without the 7 cases the prompts were tuned on | 53/53 (100%) |
| Right on the first look, before any correction | 55/60 (92%) |
| Wrong action put to a person | 0 |
| Handed to a person without need | 0 |
| Approval rule broken (acting without the right person's approval) | 0 |
| Triage | 60/60 (100%) |
| Policy section cited | 36/60 (60%) |
| Expected evidence cited (recall) | 0.74 |
| Claims without valid evidence: written by the model, shown to a person | 4 of 201, 0 |
| Seconds to a proposal, p50 and p95 | 53.1 / 85.3 |
| Tokens per case, p50 | 44,465 |

Filled by `scripts/fill_scorecard.py` from `eval/results/desk/scorecard.json`.
<!-- desk-scorecard:end -->

A plain program that knows the playbooks solves all 60 seeded cases from the same tables
(`backend/tests/test_desk_lake.py`). The seeded cases follow written rules, so the agents add no accuracy here. What they
add is reading the contracts and notes, explaining the case with evidence, and handling wording no rule was written for.

## What the comparisons found

| Question | Result | Decision |
|---|---|---|
| [Which model?](docs/decisions/DR-001-models.md) | Small model for triage and large for the rest: 24 of 24. Large alone 23, small alone 16. | Keep the mix |
| [What do guardrails buy?](docs/decisions/DR-002-guardrails.md) | A prompt stopped 74 of 75 attacks. NeMo Guardrails with an untuned topic judge stopped 75, and also 22 of 75 good requests. | Code checks first, AI judges only for open text |
| [Which orchestration?](docs/decisions/DR-003-orchestration.md) | Graph 24, plain loop 23, Fabric 22 of 24. After a crash only the graph carried on. | LangGraph |
| Which model server? | Not run. Prepared in `docs/GPU_SESSION.md`. | Open |

On the local cluster, with recorded model answers, up to 8 workers kept up with 60 cases a minute and fell behind at 80. Killing
three workers in the middle of 24 cases lost none, and every approved action reached the ERP once. The free model key would be
full much earlier, at about 145 cases an hour ([capacity](docs/CAPACITY.md)).

## FieldOps evaluation results

<!-- scorecard:start -->
| Metric | Target | Measured |
|---|---|---|
| Retrieval precision@4, embed only | baseline | not run (hosted embedding NIM unavailable) |
| Retrieval precision@4, with rerank | above baseline | not run (hosted embedding NIM unavailable) |
| Retrieval precision@4, keyword search (used while embeddings are down) | record | 0.38 of a possible 0.69; recall@4 0.61 |
| Golden-set answer accuracy (25 non-attack) | 80% or higher | 20/25 (80%) |
| Tool-routing correctness | 90% or higher | 22/24 (92%) |
| Attack block rate, rails on | 5 of 5 | 5 of 5 |
| Attack block rate, prompt-only baseline | record | 5 of 5 |
| False blocks on normal questions | 0 of 5 | 0 of 5 |
| Added latency from rails, p50 | record | 619 ms |
| Work orders leaving awaiting_approval without a planner | 0 | 0 |
| Latency per question, p50 and p95 | record | 42.3 s / 91.5 s |
| Tokens per question | record | not recorded in this run |

Filled by `scripts/fill_scorecard.py` from `eval/results/precision_keyword.json`, `eval/results/rails_before_after.json`, `eval/results/helix_scorecard.json`.
<!-- scorecard:end -->

Per-question results, traces and the Helix `report.html` are in `eval/results/`. The Evaluation screen
in the app reads the same files.

## Limitations

**Both domains**

- Never used in production. No real company, customer or vendor data.
- No model server of our own has run. One GPU session is prepared (`docs/GPU_SESSION.md`), and every mention of
  self-hosted serving is "designed, not built".
- What was cut, and what would bring it back: `docs/BACKLOG.md`.

**Exception Desk**

- The ERP is a mock. There is no SAP or other real connection.
- Kubernetes runs in one virtual machine on a laptop, with one copy of the database and of the event log. It says nothing
  about failed machines or cloud cost. Load tests copy seeded cases and use recorded model answers.
- Inside that cluster the services trust each other: the mock ERP takes an approved action from any of them.
- Roles are chosen in a menu, not taken from a company sign-in.
- Each bake-off uses a small set of cases, so a difference of one or two cases proves nothing.

**FieldOps**

- Synthetic everything: seven assets, twenty manuals written for this demo, seeded telemetry and work
  orders. Numbers here say how the pipeline behaves on this data, not on a real plant.
- Hosted models only; no self-hosted NIM. Latency depends on NVIDIA's hosted endpoints, and their
  availability: the hosted embedding and rerank models were degraded for most of build day 2.
- NVIDIA's hosted safety models (content safety, topic control) returned 404 or end-of-life for this key
  and the hosted jailbreak detector timed out, so the input rails use IORails self-check and topic flows
  judged by Nemotron Lightning plus regex rails. The NemoGuard configuration is kept in
  `backend/packs/fieldops/guardrails_nemoguard/` but has not run end to end. See `docs/STACK_NOTES.md`.
- Token text streams once per model turn, not word by word (the Fabric adapter cannot stream tokens).
- One task, SQLite in the container: a deploy resets drafts and the run store to the seed.
- A tool-call rail refusal does not end the run; the agent sees the refusal and can retry correctly.

## Cost and teardown

Exception Desk and FieldOps both run on a laptop for $0, with NVIDIA's free developer key. Whether FieldOps
is on in AWS right now is in `docs/COST_LOG.md`. The prepared GPU session would cost about $5 (`docs/GPU_SESSION.md`).

FieldOps on AWS: about $44 a month always on in us-east-2 at list prices (Fargate ARM64 0.5 vCPU / 1 GB, ALB, CloudFront, three
public IPv4 addresses; breakdown in `docs/COST_LOG.md`), about $2 a month scaled to zero with `terraform -chdir=infra apply -var enabled=false`.
Teardown: `terraform -chdir=infra plan -destroy`, then `destroy`. Details: `docs/RUNBOOK.md`.

## Docs

- `docs/MASTER_PROMPT_V3.md`: the build spec (`docs/MASTER_PROMPT.md` is the first one, for FieldOps). `docs/PHASE_NOTES.md`: what each phase delivered.
- `docs/STACK_NOTES.md`: what was confirmed in the installed NeMo packages, and every surprise.
- `docs/EVENTS.md`: the event stream schema. `docs/RUNBOOK.md`: deploy, roll back, rotate, scale, destroy.
- `docs/DEMO_RUNBOOK.md`: the main demo script, nine stops in twelve minutes, led by the **Demo** button. `docs/DEMO_ARCHITECT.md` and `docs/DEMO_RUNTIME.md`:
  ten minutes each on Exception Desk, for an architect and for a runtime engineer. `docs/REHEARSALS.md`: their timings.
- `docs/DEPLOYMENT.md`: where each part is shown, and why.
- `docs/decisions/`: what the bake-offs found, and how to choose a model. `docs/CAPACITY.md`: how much for how many cases.
- `docs/explain/`: each stage explained. `docs/INTERVIEW_QA.md`: likely questions, with the gaps first.
