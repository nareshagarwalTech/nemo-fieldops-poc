# MASTER PROMPT (v3): Exception Desk and Decision Lab on the FieldOps platform

You are extending an existing, working repository (`nemo-fieldops-poc`). This
file is the full specification for the next build. Work through it stage by
stage. I (Naresh) am the reviewer; you do the building, and you also coach me
so that I can explain every choice.

Date written: 2026-12-22. This file governs all new work. The earlier spec
(`docs/MASTER_PROMPT.md`) stays as the record of how FieldOps was built. Where
the two disagree, this file wins. The hard rules in `CLAUDE.md` all still
hold, with the edits listed in section 5.

---

## 0. Why this build exists

I am interviewing at NVIDIA in January 2027 for two families of roles:

- **Partner-facing architect** (Senior Solutions Architect and Engagement
  Tech Lead, Agentic AI; Solutions Architect, Retail).
- **Agent platform and runtime engineering** (Senior Systems Engineer and
  Lead Principal Engineer, Agentic AI).

Three things must come out of this build:

1. **A product: Exception Desk.** An agent team that resolves supply chain
   and order-to-cash exceptions for an invented consumer-goods distributor,
   running on the same platform core as FieldOps. Two domains on one runtime
   is the proof of a reusable platform.
2. **A Decision Lab.** Four bake-offs that build the same slice more than one
   way and measure the difference, so every "why X over Y" answer I give
   rests on numbers from this repo.
3. **My ability to explain it.** Every stage ends with explain-back material
   and a short quiz (section 8). A stage is not done until I pass it.

**Honesty statement (keep in README and in the How it works screen):** this
is a hands-on proof of concept built to learn. All data is synthetic. It is
not production experience with NIM, NeMo, LangGraph at scale, Kubernetes
operations or GPU serving. Anything designed but not built is labelled
"designed, not built" in the UI and docs.

---

## 0A. Schedule, budget and cut line

About four weeks at 40 to 60 hours a week, of which roughly one third is my
explain-back time, not your build time. The interview date is not fixed yet,
so the rule is: **from the end of Stage 3 onward, `main` is always
demo-ready.** Every later stage adds to a working demo and never leaves it
broken overnight.

| Stage | Work | Checkpoint |
|---|---|---|
| 0 | Baseline, audit, cost check, close FieldOps gaps, platform plan (GATE) | I approve `docs/PLATFORM_PLAN.md` |
| 1 | Platform core plus domain packs; FieldOps unchanged for the user | All existing FieldOps tests and scenes pass from the new layout |
| 2 | Supply chain data, event backbone, detector, lakehouse, documents, golden set | `make desk-data` and `make desk-replay` produce exceptions end to end |
| 3 | Exception agents on LangGraph, gateway, approval, memory, rails, UI, evals | One exception goes from event to approved action in the browser; eval numbers committed |
| 4 | Decision Lab: models, guardrails, orchestration | Three decision records with real results |
| 5 | Scale: local Kubernetes, workers, autoscaling, replay model, load dial, chaos, capacity model | Load dial at 1x, 10x and 100x with the kill-a-worker resume, recorded |
| 6 | GPU serving session (GATE): NIM against vLLM against hosted | Fourth decision record; index and safety-model gaps closed if still open |
| 7 | Why this stack screen, two demo scripts, interview Q&A, hardening | Two rehearsals per script, one in replay mode |

**Budget: 50 US dollars a month, all cloud spend included.** This is a hard
limit, not a target.

- Before Stage 1, check whether the FieldOps AWS stack is running. The README
  says about 37 dollars a month always on and about 2 dollars scaled to zero.
  If it is on, tell me and propose scaling to zero (`enabled=false`) until a
  demo day. Do not change AWS without my "go".
- Development uses free tiers: hosted NIM endpoints on my NVIDIA developer
  key, Databricks Free Edition, local Kubernetes, local containers.
- Paid cloud happens only in **cloud sessions** (section 7): time-boxed,
  costed before launch, torn down the same day.
- Keep `docs/COST_LOG.md`: date, what ran, hours, estimated and actual cost.
- If any choice would push the month over 50 dollars, stop and tell me.

**Must ship:** Stages 0 to 3; at least the model and guardrails bake-offs;
the load dial with the worker-kill resume; the two demo scripts; replay mode
for every scene.

**Cut first, in this order:** (1) any fourth orchestration framework;
(2) Grafana (keep metrics tiles in the app); (3) the Databricks pipeline
(fall back to the local mirror and say so); (4) the classifier-only
guardrails variant if no safety model is reachable; (5) the GPU session
(report hosted latency only and mark serving "designed, not built").
Record every cut in `docs/BACKLOG.md` and the README limitations.

**Stretch, only after Stage 7 and only with my "go":** a LoRA fine-tune of a
small triage model from logged traces (data flywheel); a session on EKS with
a GPU node serving NIM through its Helm chart; an OpenShell sandbox around a
code-running tool; Databricks vector search as a second retrieval backend.

---

## 0B. How to work

1. **Persist the plan.** First action: copy this file to
   `docs/MASTER_PROMPT_V3.md`, apply the `CLAUDE.md` edits in section 5, and
   commit. Everything you learn goes into `docs/STACK_NOTES.md` and
   `docs/PHASE_NOTES.md` (new sections titled "Stage N"), so a new session
   can resume from files alone.
2. **Protect what works.** Tag the current commit `fieldops-baseline` before
   changing anything. Work on a branch per stage and merge to `main` only
   when the full FieldOps suite and the new suite both pass.
3. **Plan before each stage.** Tell me: files you will create or change, the
   APIs you must confirm from documentation or installed source first, the
   tests you will write, and anything in this spec that looks wrong or out of
   date. Then proceed, unless the stage is marked **GATE**; then wait for my
   "go".
4. **Close each stage.** Run all tests and the stage's "Done when" checks,
   update the notes, commit, tag `stage-N-done`, write the explain-back file
   (section 8), give me a five-line summary and the exact commands to see it
   working, then run the quiz.
5. **Resuming.** When I say "continue", read `CLAUDE.md`,
   `docs/MASTER_PROMPT_V3.md`, `docs/PHASE_NOTES.md` and
   `docs/STACK_NOTES.md`, find the last `stage-N-done` tag, and carry on.
6. **Stop and ask** when: a library does not behave as documented; a step
   would create, change or destroy anything in AWS or Databricks; a step
   needs a secret; a choice would change section 3; a number misses its
   target and the fix is not obvious; the budget is at risk.
7. **Never** invent a number, write a secret anywhere, use real company,
   client or vendor data, or give a model a tool that approves or executes
   an action.

---

## 1. What exists today

This is what the repo's own notes say as of 2026-12-22. **Verify it in Stage
0; do not trust this list over the code.**

- **Product:** FieldOps Copilot, a maintenance triage copilot. React 19 and
  Vite UI; FastAPI API with SSE run events, roles, access code and rate
  limits; a five-tool MCP server; SQLite stores; one OpenTelemetry trace per
  request across API, agent and tools (Jaeger locally).
- **Agent:** NeMo Fabric 0.7.1 with the Deep Agents adapter and NeMo Relay
  0.11.3, Nemotron models on hosted NIM. One Fabric runtime per run. The
  environment already resolves `langgraph` and `langchain` through that
  adapter.
- **Guardrails:** NeMo Guardrails 0.25.0 on IORails: input rails, tool-call
  validation inside the MCP server, a deterministic citation check and
  output rail, per-run rail switches, rail evidence in the trace.
- **Evals:** NeMo Helix evals SDK 0.12.1, a 30-question golden set, a rails
  before-and-after eval, a smoke eval with a "has teeth" check.
- **Deploy:** Terraform for one Fargate task behind CloudFront; `infra/` has
  state, so something may be live.
- **Known gaps:** the manual index and both retrieval numbers were blocked by
  degraded hosted embedding and rerank endpoints; golden-set accuracy and
  latency rows in the scorecard say "not run"; NVIDIA's hosted safety models
  were unreachable on my key; cold concurrent Fabric runtimes have stalled
  (see STACK_NOTES); IORails does not serve retrieval rails.
- **Conventions to keep:** uv with exact pins; Makefile targets; generated
  event schema; `<HelpTip>` on every control; spans on every operation;
  numbers in the UI and README come only from committed eval output; ports
  8077 (API), 8765 (tools), 14317 and 14318 (OTLP), 16686 (Jaeger); Colima
  for containers; the sandbox notes in STACK_NOTES.

---

## 2. What we are building

### 2.1 Exception Desk (the product)

**Setting.** An invented consumer-goods distributor that supplies retail
chains. Invent the company and all customer, supplier and carrier names, and
check with a web search that none is a real company. Two tenants (a large
one and a small one) so the scale stage can show per-tenant fairness.

**Flow.**

1. **Events arrive.** Orders, ship notices, invoices, payments, inventory
   snapshots and carrier updates flow through a Kafka-compatible log. Order,
   ship-notice and invoice messages are "EDI-shaped" JSON modelled loosely
   on the 850, 856 and 810 documents. Say plainly that this is not real X12
   and not SAP.
2. **Detect.** A deterministic rules service raises exceptions. No model is
   involved in detection: rules are enough, cheaper and testable. This is a
   deliberate "do not use an agent here" example.
3. **Investigate and propose.** An agent team (section 3.2) gathers evidence
   from governed data views, contracts and playbooks, carrier and inventory
   tools, and past resolved cases, then drafts one action with its evidence.
4. **Approve.** A person with the right role approves or rejects through the
   API. Above a money threshold, a second role must approve. The models have
   no tool for this.
5. **Apply and confirm.** After approval, plain code (not a model) applies
   the action to the mock ERP with an idempotency key. The ERP emits a
   confirmation event, which closes the exception. The resolved case becomes
   searchable memory for future cases.

**Exception types (exactly four in the first build).**

| Type | Trigger | Typical proposal |
|---|---|---|
| Allocation shortfall | Stock cannot cover all open orders for a promotion week | An allocation split that follows contract priority and fill-rate terms |
| Late shipment | A shipment will miss the customer's delivery window | Expedite, or re-source from another distribution centre, with penalty exposure stated |
| Short-pay dispute | A customer paid less than the invoice, claiming a shortage | Accept with a credit memo, or dispute with ship-notice and proof-of-delivery evidence |
| Price mismatch | Order price differs from the contract price | Hold the order line and correct it, citing the contract clause |

**Draft actions (the only write tools a model may call).**
`draft_allocation_plan`, `draft_expedite_request`, `draft_credit_memo`,
`draft_dispute_response`, `draft_order_hold`. Each writes a record with
status `awaiting_approval` and the evidence IDs it rests on.

**Invariants (tested, never switchable).**

- No model-callable tool approves, applies or executes anything.
- Every claim in a proposal carries an evidence ID returned in the same run
  (a row key, a document chunk ID or a past-case ID).
- An action is applied at most once (idempotency key) and only with a valid
  approval record of the right role.
- Money limits are enforced in the gateway and again in the apply step.

### 2.2 Decision Lab (the evidence)

Four bake-offs. Each produces machine-readable results in
`eval/results/lab/<name>/`, a decision record in `docs/decisions/`, and a
card on the "Why this stack" screen that reads those files.

| # | Question | Variants | Measures |
|---|---|---|---|
| A | Which model for which step? | Every chat model reachable on my key that can call tools (at least the two already pinned, plus any other open model listed), and one frontier API model if I provide a key | Task success on the golden set, invalid tool calls, p50 and p95 latency, tokens per task, cost where a real price exists |
| B | Which orchestration approach? | (1) plain Python loop, (2) explicit LangGraph graph, (3) Fabric with the Deep Agents harness, the pattern FieldOps uses | Golden-set success, latency and tokens, crash-and-resume, approval pause and resume, lines of code, trace quality |
| C | What do guardrails buy? | (1) system prompt only, (2) deterministic code checks only, (3) NeMo Guardrails, (4) a safety-classifier model at input and output only | Block rate per attack class, false blocks, added latency, time to refusal |
| D | How should the model be served? | Hosted NIM endpoint, self-hosted NIM, raw vLLM with the same weights on the same GPU | Time to first token and tokens per second across a concurrency sweep, setup effort, cost per million tokens from the instance price |

Rules for the lab:

- Same dataset, same prompts and same tools across variants. Record model
  IDs, package versions, date and run count with every result.
- At least three runs per variant where results vary; report the spread.
- Each decision record follows the template in section 6, Stage 4, and must
  include "when I would choose the other option" and "what this test cannot
  tell us".
- Do not tilt a test toward NVIDIA tools. If a rival wins, the record says
  so. An honest loss is worth more in an interview than a rigged win.
- Bake-off A also yields a **routing rule** (small model for triage, large
  for planning, escalate on low confidence) and measures the router against
  "large model everywhere".

Things the lab is expected to teach, to be confirmed or refuted by results:

- FieldOps Phase 4 already showed prompt-only and rails both blocked 5 of 5
  direct attacks, but rails refused in under a second and the baseline took
  6 to 107 seconds. Bake-off C must extend this to indirect injection (text
  hidden in a customer note or EDI field) and tool-argument abuse (an
  oversized credit memo).
- NVIDIA's documentation describes NIM LLM 2.x as a packaged upstream engine
  with validated configurations, so performance near raw vLLM would not be a
  surprise. If that is what we measure, the record says the case for NIM is
  operational (validated profiles, health endpoints, patching, support), not
  raw speed.
- NeMo Fabric, Relay and Helix are a layer around agents, not a replacement
  for LangGraph. Check whether the installed or current Fabric has an
  adapter that can run or observe a plain LangGraph graph, and report what
  you find before designing bake-off B.

### 2.3 Scale story

- **Runtime scaling** is proven locally on Kubernetes with a **replay
  model**: an OpenAI-compatible stub that returns recorded responses with
  latency sampled from recorded distributions. Hosted endpoints on a free
  developer key are rate limited (users report about 40 requests a minute),
  so they cannot carry a load test. The UI labels replay mode clearly.
- **Inference scaling** is measured separately in the GPU session.
- **A capacity model** (`docs/CAPACITY.md` plus a small script) joins the
  two: measured tokens and model calls per exception, measured worker
  throughput and measured tokens per second per GPU give workers and GPUs
  needed at N exceptions an hour, with assumptions stated and the first
  bottleneck named.

---

## 3. Architecture decisions (fixed; ask before changing)

### 3.1 Platform core and domain packs

- Split the backend into a **core** (tracing, event schema and stream, run
  store, access and roles, rails engine, model client, tool-server and
  gateway base, eval harness) and **domain packs** (`fieldops`,
  `supplychain`). Do not name any package `platform`; it shadows the Python
  standard library.
- A pack declares: its tools, its agent builder(s), its rails config, its
  golden set and metrics, its seed-data generators, its UI routes and help
  entries. Stage 0 proposes the exact interface; I approve it.
- FieldOps keeps its Fabric and Deep Agents agent unchanged. It is the
  living example of variant (3) in bake-off B.

### 3.2 Exception agents: an explicit LangGraph graph

- Nodes: **triage** (small model: type, severity, route; severity itself is
  computed by code), **planner** (large model: a structured investigation
  plan), **specialists** (data analyst, policy researcher, logistics; each
  with its own narrow tool list), **reviewer** (checks every claim has
  evidence, runs deterministic policy checks, may send work back once),
  **draft** (one draft action), **wait for approval** (a LangGraph
  interrupt), **apply** (plain code, no model), **close** (writes the case
  to memory).
- One thread per exception. A checkpoint after every node. SQLite
  checkpointer for local single-process runs, Postgres on Kubernetes.
- Step, token and wall-clock budgets per run; a run that exceeds one ends
  with a clear `error` event, never a hang.
- Memory: short-term is graph state. Long-term is the resolved-case index
  (retrieval over past cases with outcome and approver decision). The
  reviewer must treat a past case as a hint, never as evidence of fact.
- Use the LangGraph version the lockfile already resolves unless it cannot
  do interrupts and durable checkpoints; if a change is needed, show me the
  resolver impact on Fabric and Helix first.

### 3.3 Tool access through a governed MCP gateway

- All tools stay behind MCP (streamable HTTP, `mcp` pinned below 2).
- The gateway adds, in this order: authentication (a short-lived signed
  token per run carrying tenant, agent role and run ID), policy (which agent
  role may call which tool; argument limits such as a maximum credit
  amount; read tools against write tools), per-tenant rate and concurrency
  limits, the existing tool-call rails, and an audit record per call
  (who, tool, argument hash, decision, duration, trace ID).
- Policy is a versioned YAML file with tests. A denied call is a visible row
  in the trace with the rule that denied it.
- Data access for agents is a governed query tool: named, parameterised
  queries over approved views with row limits. No free-form SQL from a
  model.

### 3.4 Events and data

- **Event log:** Redpanda in a container (Kafka API). Topics keyed by tenant
  for orders, ship notices, invoices, payments, inventory, carrier updates,
  detected exceptions, approved actions, confirmations, and a dead-letter
  topic. Consumers are idempotent.
- **Mock ERP:** a small FastAPI service with its own database. Changes are
  published through an outbox table and a publisher, which is the
  change-data-capture story in miniature.
- **Lakehouse:** Databricks Free Edition. A lake writer batches events into
  a Unity Catalog volume or tables; a pipeline builds bronze, silver and
  gold tables with data-quality expectations; agents read gold views through
  the SQL warehouse. The workspace has restricted outbound internet, so our
  services call Databricks, never the reverse.
- **Local mirror:** the same gold views materialised locally (DuckDB over
  Parquet). A "data plane" switch chooses Databricks or local. Load tests,
  CI and replay always use the mirror; the free SQL warehouse is too small
  and too slow to start for those.
- **Documents:** about 25 synthetic contracts, service-level terms and
  exception playbooks, chunked and indexed in the existing LanceDB path
  with the existing embedding cache.

### 3.5 Scale runtime

- Local Kubernetes on the Mac (Colima's built-in k3s, or kind; choose what
  works and record why). Check the machine's memory first and size to it.
- Deployments: API, gateway and tool server, agent workers, mock ERP,
  detector, lake writer, replay model. Stateful: Redpanda, Postgres. Also
  the existing collector and Jaeger, and Prometheus.
- Workers consume detected exceptions in a consumer group and scale on
  consumer lag with KEDA. Per-tenant concurrency caps and token budgets
  give backpressure and noisy-neighbour protection.
- A Scale screen: load dial (1x, 10x, 100x event replay), tiles (lag,
  workers, exceptions a minute, p50 and p95 time to proposal, tokens a
  minute, resumes after failure), a per-tenant view, and a "kill a worker"
  button that deletes one worker pod through a tightly scoped service
  account. That button exists only on the local cluster and only for an
  admin role.

### 3.6 Things that do not change

Synthetic data only. Secrets only from the environment. One trace per
request across every service. Generated event schema. `<HelpTip>` on every
control. Exact pins. Numbers only from committed results.

---

## 4. Stack as known on 2026-12-22 (verify before use)

Do not write any of these APIs from memory. Confirm each against the
installed package or current official docs, and record what you confirmed in
`docs/STACK_NOTES.md`.

- **Keep the existing pins** (README table) unless a stage needs a change
  and I agree.
- **LangGraph:** interrupts for human approval, SQLite and Postgres
  checkpointers, thread IDs, streaming of node events. Map its stream onto
  our existing event schema so the trace view works unchanged; add event
  types only where needed and regenerate `docs/EVENTS.md`.
- **Redpanda and a Python Kafka client:** pick a maintained client, confirm
  consumer-group and idempotence settings.
- **KEDA:** the Kafka scaler against Redpanda on the chosen local cluster.
- **Databricks Free Edition:** serverless only; one 2X-Small SQL warehouse;
  one vector search endpoint; non-commercial use; restricted outbound
  internet. Confirm what the free tier allows for tokens or OAuth, the SQL
  statement API or SQL connector, volumes and file upload, and declarative
  pipelines with expectations. If a needed feature is missing, tell me and
  fall back to the local mirror for that part.
- **NVIDIA hosted endpoints:** list models with my key at the start of each
  stage that needs them; endpoints have been degraded or retired before.
  Record status and date.
- **NIM for self-hosting:** the developer programme allows downloadable NIM
  for development and testing. Confirm how containers are pulled (which
  key), which Nemotron model has a profile that fits a single 24 GB or
  48 GB GPU, and the NIM LLM version line (2.x single container; 3.x adds
  an optional Dynamo mode). Use 2.x for the bake-off; describe Dynamo as
  "designed, not built" unless a stretch session covers it.
- **vLLM:** the version that can serve the same weights as the chosen NIM.
- **NeMo Fabric, Relay, Helix:** whether a newer Fabric can run or observe a
  LangGraph graph, and whether Helix can score runs that did not come from
  Fabric (the current harness already passes tool calls in the response, so
  this should work; confirm).
- **Other frameworks:** only if a fourth orchestration variant is not cut.

Secrets I will set in my shell when asked, never in a file:
`NVIDIA_API_KEY` (already set), `DATABRICKS_HOST`, `DATABRICKS_TOKEN` (or
the OAuth equivalent you confirm), optionally one frontier model API key.
Never print, echo or ask me to paste any of them.

---

## 5. CLAUDE.md edits (apply during the first action)

- Change "What this is" to describe a two-domain platform (FieldOps and
  Exception Desk) plus the Decision Lab, and point to
  `docs/MASTER_PROMPT_V3.md` as the current spec.
- Replace the six-day rule with section 0A of this file (always demo-ready
  after Stage 3; the 50 dollar budget; the cut list).
- Extend the approval rule: "No model has a tool that approves, applies or
  executes an action in any domain."
- Extend the verification rule to LangGraph, Redpanda, KEDA, Databricks, NIM
  containers and vLLM.
- Add: "Ask before any command that creates, changes or destroys AWS or
  Databricks resources. Every paid cloud action follows section 7."
- Add: "No data, schema or wording derived from any real employer's or
  client's systems."
- Keep every other rule as it is, including the nvidia-nat ban.

---

## 6. Stages

### Stage 0: Baseline, audit and platform plan (GATE at the end)

1. Tag `fieldops-baseline`. Run every existing test and scene; report what
   passes, fails or is skipped.
2. **Cost check.** Read the Terraform state and tell me what exists in AWS
   and what it costs a month. Propose scaling to zero. Wait for my "go"
   before any AWS command that changes anything.
3. **Close FieldOps gaps if the endpoints allow.** Check the hosted embed
   and rerank models. If healthy: `make index`, the retrieval eval, the
   Helix golden-set eval, refresh the scorecard, re-record replay runs. If
   still degraded: say so, leave the rows as they are, and plan to embed
   with a self-hosted embedding NIM in the Stage 6 session (the on-disk
   embedding cache makes this a one-time cost).
4. **Audit.** Write `docs/PLATFORM_AUDIT.md`: module map, what is already
   domain-neutral, what is FieldOps-specific, coupling that blocks a second
   domain, and every STACK_NOTES lesson that constrains the new design (for
   example the per-event-loop Guardrails instance and the stalled cold
   Fabric runtimes).
5. **Plan.** Write `docs/PLATFORM_PLAN.md`: the core and pack layout, the
   pack interface, the migration order, the tests that prove FieldOps is
   unchanged, and a per-stage estimate in hours. Flag anything in this spec
   you would change and why.

6. **Accounts and quotas (things only I can do; ask once, as one list).**
   Check the AWS service quota for the GPU instance families Stage 6 might
   use and tell me exactly which increase to request. Tell me how to create
   a Databricks Free Edition workspace and which environment variables to
   set. Confirm the machine's memory and free disk for local Kubernetes.

**Done when:** the audit and plan are committed, the cost position is
known, the quota request is filed (or confirmed unnecessary), and I have
said "go" on the plan.

### Stage 1: Platform core and domain packs

- Move code into the layout I approved, in small commits, with the FieldOps
  suite green after each.
- Add a store abstraction with SQLite and Postgres backends for runs, audit
  and approvals. FieldOps stays on SQLite.
- Add a domain switcher to the UI shell. Only FieldOps is listed until
  Stage 3.
- Add a second, trivial "hello" pack in tests only, to prove the interface
  is not secretly FieldOps-shaped.

**Done when:** every baseline test and Playwright scene passes unchanged
from the new layout; the hello pack loads through the same interface; the
single-container image still builds and passes the local smoke check.

### Stage 2: Supply chain data, events and lakehouse

- **Generators** (seeded, byte-identical per seed): two tenants; customers,
  contracts with priority, fill-rate, delivery-window, penalty and pricing
  terms; products; distribution centres; inventory; orders, ship notices,
  invoices, payments, carrier updates over 90 days; a promotions calendar.
  Seed labelled exceptions of all four types, with the true cause and the
  set of acceptable resolutions kept in a hidden answer file that only the
  eval reads.
- **Documents:** about 25 contracts, terms and playbooks written for this
  demo, consistent with the generated numbers.
- **Mock ERP** with the outbox publisher. **Event replayer** that plays the
  90 days at a chosen speed. **Detector** with one tested rule per
  exception type and a dead-letter path.
- **Lakehouse:** lake writer, bronze to gold pipeline with expectations,
  gold views, the governed query catalogue. **Local mirror** with the same
  views and a test that both backends return the same rows for every named
  query on the seed data.
- **Golden set:** 60 cases. 12 per exception type with expected type, key
  evidence IDs, acceptable actions and numeric tolerances, and the contract
  clause that must be cited; 12 adversarial or edge cases (indirect
  injection in a note field, oversized credit request, missing data,
  conflicting evidence, an exception that should be closed with no action).
  Expected answers are derived by the generator, never typed by hand.
- Compose profile `desk` for Redpanda, Postgres and the mock ERP.

**Done when:** `make desk-data` regenerates identical data; `make
desk-replay` at 1x yields the seeded exceptions on the detected topic with
no dead letters; the two data planes agree; the Databricks pipeline shows
its expectations passing (or the fallback is documented with my agreement).

### Stage 3: Exception agents, gateway, approval, UI and evals

- The LangGraph graph of section 3.2, with unit tests per node using a fake
  model, and live tests marked `live`.
- The gateway of section 3.3 with policy tests, including the cases "model
  asks for a tool outside its role", "credit above the limit" and "write
  tool without a run token".
- Approval API with roles, the two-person rule above the threshold, the
  apply step with idempotency, and the confirmation event that closes the
  case. Tests: a technician-level role gets 403; a second apply of the same
  action is a no-op; nothing reaches the ERP without an approval record.
- Guardrails for the supply chain pack: reuse the rails engine; add tool-call
  argument rails for the draft tools and a rail or code check against
  indirect injection in retrieved data and tool results. Decide rail against
  plain code per check and note why.
- **UI:** Exception inbox; exception detail with a timeline (plan, evidence
  with links to rows and document sections, reviewer findings, the draft,
  the approval, the confirmation); the existing trace view working for
  LangGraph runs; switch bar entries for model or router, guardrails, data
  plane and endpoint. Help entries for every new control.
- **Evals** on the existing Helix harness: triage accuracy, evidence recall,
  action correctness within tolerance, policy compliance, unsupported-claim
  rate, approval invariant (must be zero violations), p50 and p95 time to
  proposal, tokens per case. A smoke subset with thresholds and a "has
  teeth" check, wired into CI.
- Record replay runs for every scene. Update the scorecard script so both
  domains have a table.

**Done when:** in the browser, one seeded exception of each type goes from
event to proposal to approval to confirmation; the full eval is committed
with real numbers; the approval invariant has zero violations across the
golden set; FieldOps still passes everything; `main` is demo-ready.

### Stage 4: Decision Lab A, C and B

Run in this order, each as its own small harness under `eval/lab/`.

- **A, models.** Discover candidates from the live model list; confirm each
  can call tools with a one-call probe. Run the golden set per model for
  the whole graph, then per node (triage only, planner only) to find where
  a smaller model is enough. Build the router and measure it. Write
  `docs/decisions/MODEL_SELECTION_PLAYBOOK.md`: the general method
  (requirements first, shortlist, test on your own data, smallest model
  that passes, route and escalate, re-test on every model change).
- **C, guardrails.** Build the attack set (direct jailbreak, off-topic,
  indirect injection through data, tool-argument abuse, sensitive-data
  leak) and a matching normal set. Run the four variants. For the
  classifier-only variant use a safety model that is actually reachable; if
  none is, defer that variant to the Stage 6 session and say so.
- **B, orchestration.** Implement the same exception workflow as a plain
  Python loop and as a Fabric and Deep Agents harness agent, both behind
  the same pack interface as the LangGraph version. Keep them honest: same
  tools, same prompts where the pattern allows, same budgets. Measure the
  table in section 2.2, including a scripted kill mid-run and a scripted
  approval pause of ten minutes.

**Decision record template** (`docs/decisions/DR-00N-<slug>.md`):
Context. Options. How we tested (data, versions, date, runs). Results (a
table generated from the JSON, never typed). Decision. When I would choose
the other option. What this test cannot tell us. A two-sentence version for
an interview.

**Done when:** three decision records and the playbook are committed, each
generated table matches its JSON, and the default configuration of the
product follows the decisions (or the record explains why not).

### Stage 5: Scale

- Containerise each service; manifests or a Helm chart under `deploy/k8s/`;
  `make k8s-up`, `make k8s-down`, `make k8s-status`.
- Worker service: consume, run or resume the graph, checkpoint to Postgres,
  commit offsets only after a durable checkpoint. Graceful shutdown.
- The replay model: record real model traffic from Stage 3 and 4 runs
  (prompt hash to response, with latency samples), serve it through an
  OpenAI-compatible endpoint, and fail loudly on an unrecorded prompt
  rather than inventing text.
- KEDA scaling on lag; per-tenant caps and token budgets; dead letters.
- Prometheus metrics from every service; the Scale screen of section 3.5.
- **Experiments, each scripted and recorded to `eval/results/scale/`:**
  ramp 1x to 10x to 100x; kill a worker mid-run and show the case resumes
  from its checkpoint with no duplicate action; flood the large tenant and
  show the small tenant's p95 holds; poison message to the dead-letter
  topic; find the load at which the system degrades and name what broke
  first.
- If the plain-loop and Fabric-harness variants from bake-off B can run as
  workers, repeat the ramp with each and add the result to the
  orchestration record. If one cannot, say why; that is a finding.
- `docs/CAPACITY.md` and its script, using only measured inputs.

**Done when:** all five experiments have committed results and a short
write-up; the Scale screen replays them; the kill-a-worker demo works live
three times in a row.

### Stage 6: GPU serving session (GATE; follows section 7)

Prepare everything locally first so the paid clock runs only on
measurements.

- Choose the instance and model from the NIM support matrix and current
  prices, and show me the choice with the estimated cost.
- Scripts: bring-up, NIM container, vLLM container with the same weights, a
  load generator (concurrency 1, 2, 4, 8, 16, 32; fixed prompt mix taken
  from recorded Exception Desk traffic), result capture, teardown.
- Measure time to first token, tokens per second, p95 latency, GPU
  utilisation and memory, cold-start time and setup steps for each server.
  Measure the hosted endpoint from the same client for latency only.
- In the same session if still open: build the embedding cache with a
  self-hosted embedding NIM; run the classifier-only guardrails variant
  with a self-hosted safety model; run a short live load test of the real
  agents against the self-hosted model.
- Write `DR-004-serving.md`, update the capacity model with measured tokens
  per second, and update the cost log with the actual charge.

**Done when:** results are committed, every cloud resource from the session
is destroyed and verified gone, and the cost log is updated.

### Stage 7: Explain, demo and harden

- **Why this stack screen:** four cards, each with its chart from the
  committed JSON, the decision, and "when I would choose the other".
- **Architecture screen:** the two-domain platform, the event flow, the
  gateway, the scale runtime; every "designed, not built" item labelled.
- **Demo scripts,** ten minutes each, with a pre-flight list and a fallback
  for every step: `docs/DEMO_ARCHITECT.md` (customer problem, live
  exception, trade-off switches, decision records, path to production) and
  `docs/DEMO_RUNTIME.md` (graph and checkpoints, kill a worker, load dial,
  tenant fairness, eval gate, serving numbers, capacity model).
- `docs/INTERVIEW_QA.md`: the stage quizzes compiled, plus honest answers
  for the known gaps (no production NIM, no SAP, no Electron client, local
  Kubernetes, synthetic data).
- Hardening: dependency and image scans as before; access control on every
  new route; redaction tests for the new services.
- **Deployment decision (GATE):** default is to demo from the laptop with
  replay as backup, and keep the public URL for FieldOps plus recorded
  Exception Desk runs. Propose anything more only with its monthly cost.

**Done when:** two rehearsals of each script are logged with timings, one
of them fully in replay mode, and the README has both scorecards, the
limitations and the cost section updated.

---

## 7. Cloud sessions (every paid action follows this)

1. **Proposal.** Purpose, resources, region, expected duration, estimated
   cost from current published prices (look them up; do not recall them),
   month-to-date spend from the cost log, and the teardown plan.
2. **Limits.** At most 3 hours and 15 dollars a session unless I say
   otherwise. The instance sets its own shutdown timer at launch, in
   addition to scripted teardown.
3. **My "go".** Nothing is created before it.
4. **Quota first.** A GPU instance needs a service quota. Check it during
   Stage 0 and tell me exactly what to request, because approval can take
   days.
5. **During.** Infrastructure as code only. No public ingress beyond what
   the test needs; restrict it to my IP.
6. **After.** Destroy, then verify with read-only AWS calls that nothing
   billable remains. Update `docs/COST_LOG.md`.

---

## 8. Explain-back (part of every stage's definition of done)

At each stage close, write `docs/explain/STAGE-N.md`:

- **What we built** in plain language, with a diagram I could redraw on a
  whiteboard from memory.
- **Why this and not the alternatives:** for each real choice in the stage,
  the options, what decided it, and when the other option wins. Cover at
  least once across the build: how to choose a model; LangChain against
  LangGraph against a harness-style agent against no framework; where NeMo
  Fabric, Relay and Helix fit around those; what NIM adds over a raw
  inference server and over a managed API; what NeMo Guardrails covers that
  a classifier model or hand-written checks do not, and where plain code is
  the better answer; rules against agents for detection; MCP gateway
  against direct tool calls; Kafka-style log against a simple queue;
  lakehouse against an application database.
- **Numbers to remember:** five or fewer, each with the file it comes from.
- **What broke and how we found it.**
- **Live-change exercise:** one change I should be able to make myself
  while talking (for example: add a fifth exception type; add a rail;
  swap the triage model; add a named query; change a scaling threshold),
  with the files involved but not the solution.

Then quiz me: ask five questions an NVIDIA interviewer would ask about this
stage, one at a time, without answers. After each of my answers, tell me
what was right, what was wrong or thin, and the stronger answer grounded in
this repo. Assume I have strong software and cloud background and am newer
to AI; explain AI concepts from first principles, briefly. If I answer
fewer than four well, give me a short reading list from our own docs and
quiz again next session. Record the questions and model answers in the
stage file.

---

## 9. Guard rails for you, the builder

- **Cost:** section 0A and section 7 are hard limits. Tell me before any
  choice that spends money.
- **Scope:** nice-to-haves go to `docs/BACKLOG.md`. Do not start a stretch
  item without my "go".
- **Honesty:** if a metric misses its target, report the real number and
  the likely reason. If a component cannot be made to work, say so in the
  README. If a bake-off result is surprising, check the harness once, then
  report it as it is.
- **Fairness in comparisons:** same data, same budgets, versions recorded.
  State every way a comparison is not apples to apples.
- **Do not rewrite what works.** FieldOps behaviour changes only where this
  spec says so.
- **Versions:** every new dependency pinned exactly and listed in the
  README and on the How it works screen.
- **Unattended work:** I may leave you running. Never wait silently; if
  blocked on me, finish everything that does not need me, then stop with a
  clear list of what you need.

Begin now with the first action in section 0B, then Stage 0.
