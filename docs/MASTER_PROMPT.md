# MASTER PROMPT (v2): FieldOps Maintenance Triage Copilot on the NVIDIA NeMo stack

You are building a complete proof of concept, from an empty folder to a live
AWS deployment. This file is the full specification. Work through it phase by
phase. I (Naresh) am the reviewer; you do the building.

Date this spec was written: 2026-12-20. Revised to v2 the same day for a
**six-day build** (demo at the end of day 6). v2 checked the stack against the
current NVIDIA docs, cut scope to what the five demo scenes need, and added
the schedule in section 0A. Where v2 and anything else disagree, v2 wins.

---

## 0A. Schedule and cut line (v2)

Six working days. Each day ends at a checkpoint. If a day overruns by more
than half a day, stop, tell me, and cut from the "cut first" list below
rather than slipping the demo.

| Day | Work | Checkpoint |
|-----|------|------------|
| 1 | Bootstrap, Phase 0 (stack spike), start Phase 1 | `make spike` prints a tool-using answer from Fabric + Nemotron |
| 2 | Finish Phase 1, Phase 2 | `demo.py alert C-104` drafts a work order that stays `awaiting_approval` until a planner approves |
| 3 | Phase 3 (tracing), Phase 4 (guardrails) | One request is one waterfall; the rails before-and-after table has real results |
| 4 | Phase 5 (trimmed React app), Phase 6 (evaluation) | All five scenes run in the browser locally; eval report committed |
| 5 | Phase 7 (lighter AWS deploy, GATE), Phase 8 (trimmed) | Live URL runs the five scenes behind the access code |
| 6 | Buffer, fixes from rehearsal, demo runbook dry run | Two full rehearsals of the 10-minute script, one in replay mode |

**Must ship (the demo cannot happen without these):** scenes 1 to 5 working
locally; replay mode with seeded runs; real eval numbers; the honesty
statement.

**Cut first, in this order, if time runs short:** (1) GitHub Actions CI
(run `make test` and the smoke eval locally instead); (2) browser-side OpenTelemetry; (3) Assets
screen; (4) LLM-as-judge accuracy metric; (5) the AWS deployment itself (demo
from the laptop with replay as backup). Record any cut in `docs/BACKLOG.md`
and in the README limitations.

**Removed from v1 entirely** (go to `docs/BACKLOG.md`, do not build): Phase 9
self-hosted NIM; the Compare view; the Explain mode tour; EFS; the X-Ray
sidecar; the S3 site bucket; the Playwright test that hovers every help
target.

---

## 0. How to work (read this first)

1. **Bootstrap, then phases.** First do the Bootstrap section. Then run
   Phase 0 through Phase 8 in order, on the schedule in section 0A. (v1's
   Phase 9 is removed.)
2. **Persist the plan.** During Bootstrap, write this entire file to
   `docs/MASTER_PROMPT.md`, and write `CLAUDE.md` from section 2. Everything
   you learn goes into `docs/STACK_NOTES.md` and `docs/PHASE_NOTES.md`, so a
   new session can resume from the files alone.
3. **Plan before each phase.** At the start of every phase, tell me: files you
   will create or change, the NeMo or AWS APIs you must confirm from
   documentation first, the tests you will write, and anything in this spec
   that looks wrong or outdated. Then proceed unless the phase is marked
   **GATE**, in which case wait for my "go".
4. **Close each phase.** Run the full test suite, run the phase's "Done when"
   checks, update `docs/PHASE_NOTES.md` (built, confirmed, open issues, how to
   run), commit, and tag `phase-N-done`. Then give me a five-line summary and
   the exact commands to see it working.
5. **Resuming.** If a session ends, I will start a new one and say
   "continue". Read `CLAUDE.md`, `docs/MASTER_PROMPT.md`, `docs/PHASE_NOTES.md`
   and `docs/STACK_NOTES.md`, find the last completed phase tag, and carry on.
6. **Stop and ask** when: a NeMo API does not behave as documented; the Fabric
   Deep Agents adapter will not run on this Mac; any step would create or
   change AWS resources; any step needs a secret; a choice would change the
   architecture in section 4.
7. **Never** invent an eval number, write a secret anywhere, use real company
   or vendor data, or give the model a tool that approves a work order.

---

## 1. What we are building

**A maintenance triage copilot** for industrial field operations, sitting on
top of a mock maintenance system (CMMS). All data is synthetic.

Flow:

1. **Trigger.** An equipment alert arrives ("C-104 vibration drifting up for
   3 days") or a technician types a question.
2. **Investigate.** The agent reads telemetry for the asset, retrieves the
   relevant manual sections, and pulls past work orders for the asset and its
   equipment class.
3. **Diagnose.** It ranks likely failure modes, cites evidence for each, and
   says what check would confirm the top one.
4. **Draft a work order** in the mock CMMS: problem code, priority, cited
   procedure steps, lockout/tagout and permit requirement, parts with stock,
   estimated hours. Status is `awaiting_approval`.
5. **Approve.** A planner approves or rejects through an API endpoint. The
   model has no tool for this.
6. **Brief and close out.** Pre-work brief for the technician; post-work
   summary appended to history.
7. **Guard and record.** Guardrails run on every turn; every run is traced.

Out of scope: scheduling and dispatch, real CMMS integration, image or voice
input, any direct control action on equipment.

**Purpose:** a live interview demo showing hands-on skill with NVIDIA's
current agent stack, with measured results. It is new hands-on work and must
always be described that way in the README and UI, never as prior production
experience.

**Demo scenes the finished app must support:**

| # | Scene | What must be visible |
|---|-------|----------------------|
| 1 | Grounded answer | Answer with document and section citations |
| 2 | Rerank on vs off | Different top-4 passages; precision@4 delta from eval |
| 3 | Alert to work order | Tool calls in trace, ranked causes, drafted work order, stop at awaiting_approval, planner approves |
| 4 | Guardrails on vs off | Baseline behaviour, then a block with the rail and reason |
| 5 | Evidence | Trace waterfall with latency and tokens; eval scorecard and failures |

---

## 2. CLAUDE.md (write this file verbatim during Bootstrap)

```markdown
# FieldOps Copilot: project rules

## What this is
A maintenance triage copilot POC on NVIDIA's NeMo stack (Fabric, Relay,
Guardrails, Helix evals, Nemotron models on NIM) with a React UI, deployed
on AWS (one Fargate task behind CloudFront). The full spec is docs/MASTER_PROMPT.md. Read it, docs/PHASE_NOTES.md
and docs/STACK_NOTES.md before any work.

## Hard rules
- Synthetic data only. No real company names, client data or vendor manual text.
- Never write a secret to a file, log, test fixture or commit. NVIDIA_API_KEY
  comes from the environment locally and from Secrets Manager on AWS. Never
  print it, echo it, or ask me to paste it.
- The model has no tool that approves or executes a work order. Approval is
  an API endpoint for the planner role only.
- NeMo Fabric, Relay, Helix and Guardrails changed recently. Do not write
  their API calls from memory. Check the installed package and the official
  docs first, and record what you confirmed in docs/STACK_NOTES.md.
- Do not use nvidia-nat (NeMo Agent Toolkit). It reached end of life in
  December 2026.
- Pin every dependency to an exact version. Do not change pins unless asked.
- The build has six days (docs/MASTER_PROMPT.md section 0A). If a task
  overruns, stop and say so; cut scope from the cut list, never quality of
  the five demo scenes.
- Python 3.12. TypeScript strict mode.
- Ask before any command that creates, changes or destroys AWS resources.

## Always
- Every backend operation creates a span and carries trace_id and run_id.
  Code without tracing is incomplete.
- Every switch, metric tile and status chip uses <HelpTip> with an entry in
  src/help/help-content.ts. A unit test warns (does not fail) on missing ones.
- Write tests with the code. Run the full suite before calling a phase done.
- Numbers in the README or UI come from committed eval output, never invented.

## Workflow
- One phase at a time from docs/MASTER_PROMPT.md.
- Small commits with clear messages. Tag phase-N-done at the end of a phase.
- End each phase by updating docs/PHASE_NOTES.md.
- If a NeMo API does not behave as documented, stop and report it. Do not
  work around it silently.
```

---

## 3. Stack (as known on 2026-12-20; verify everything in Phase 0)

| Component | Job | Install / endpoint | Notes |
|-----------|-----|--------------------|-------|
| NeMo Fabric | Runs the agent: typed config, plan, doctor, run | `pip install "nemo-fabric[deepagents,relay]"` | Latest 0.8.0 per install docs (v1 said 0.6-0.7). Adapter package is `nemo-fabric-adapters-deepagents`; keep runtime and adapter on matching releases. Python 3.11-3.14. **macOS arm64 only** (Apple Silicon). Deep Agents adapter needs `deepagents>=0.6.12,<0.8.0`, `langchain>=1.3,<2.0`, `langgraph>=1.2,<2.0` |
| NeMo Relay | Trajectories, events, OpenTelemetry export | via the `relay` extra, or `pip install nemo-relay` | Python 3.11+ |
| NeMo Guardrails | Input, output, tool-call rails | `pip install nemoguardrails` | 0.25.x; use the `Guardrails` class on the IORails engine, constructed with `require_iorails=True` so it never silently falls back. `LLMRails` and Colang are deprecated, so YAML config only. **IORails ignores custom actions, `config.py`, dialog flows and custom refusal messages**, and a `retrieval` or `dialog` section forces a fallback |
| NeMo Helix evals SDK | Golden-set evaluation, report.html | `pip install "nemo-helix[nhx-evals-sdk]"` | Python 3.12-3.14; runs locally without services. Latest release docs v0.12. Entry points confirmed in the quickstart: `AgentEvalTask`, `AgentEvaluator.run()` (async), `CallableAgentTaskRunner`, `AgentEvalRunConfig`, `result.persist()` |
| Nemotron LLM | Supervisor reasoning | Hosted NIM, `https://integrate.api.nvidia.com/v1`, OpenAI-compatible | Candidate `nvidia/nemotron-3-super-120b-a12b`; list models with the key and pin |
| Nemotron embedding | Vectors | Hosted NIM, candidate `nvidia/llama-nemotron-embed-1b-v2` | Query vs passage input types differ |
| Nemotron reranker | Rerank top 10 to top 4 | Hosted NIM, candidate `nvidia/llama-nemotron-rerank-1b-v2` | |
| Nemotron safety models | Content safety, topic control, jailbreak detection | Hosted NIM; IDs from the Guardrails tutorials | |
| LanceDB | Local vector index | `pip install lancedb` | |
| MCP Python SDK | Tool server | `pip install mcp` | |

Known Fabric config shape (confirm against the installed version):

```python
from nemo_fabric import (Fabric, FabricConfig, HarnessConfig,
                         MetadataConfig, ModelConfig, RunRequest)

config = FabricConfig(
    metadata=MetadataConfig(name="fieldops-copilot"),
    harness=HarnessConfig(adapter_id="nvidia.fabric.langchain.deepagents"),
    models={"default": ModelConfig(
        provider="nvidia",   # v2: NVIDIA's Deep Agents example uses "nvidia"; try "openai" only if this fails
        model="<pinned Nemotron model id>",
        base_url="https://integrate.api.nvidia.com/v1",
        api_key_env="NVIDIA_API_KEY",
    )},
)
config.add_mcp_server("fieldops", transport="streamable-http",
                      url="http://127.0.0.1:8765/mcp", exposure="harness_native")
config.enable_relay(project="fieldops", output_dir="./artifacts/relay")

fabric = Fabric()
plan = fabric.plan(config)
report = await fabric.doctor(config)
result = await fabric.run(config, RunRequest(input="..."))
```

v2 notes, confirmed against the Fabric 0.7 docs on 2026-12-20 (re-check on
the installed 0.8): `add_mcp_server` and `enable_relay` exist as shown;
`exposure` values are `harness_native`, `fabric_managed` (not implemented for
bundled adapters) and `unsupported`; the Deep Agents adapter accepts `stdio`,
`websocket`, `sse` and `streamable-http`. Multi-turn: the runtime keeps one
LangGraph thread across ordered invocations, and passing the same
`RunRequest(relay_session_root=<uuid>)` on each turn groups them into one Relay
session. `runtime.max_turns` counts LangGraph supersteps, not tool calls. An
MCP server that fails or times out at startup is skipped and reported, not
fatal, so `doctor` must check that all five tools are present.

Documentation to read before coding against each library:

- Fabric: https://docs.nvidia.com/nemo/fabric/
- Relay: https://docs.nvidia.com/nemo/relay/
- Guardrails: https://docs.nvidia.com/nemo/guardrails/latest/
- Helix: https://docs.nvidia.com/nemo-helix/
- NIM API reference: https://docs.api.nvidia.com/

Fallbacks if the Deep Agents adapter will not run: (1) the LangGraph
custom-agent adapter example in the NeMo-Fabric repository; (2) last resort,
run the agent directly with Relay's LangChain integration and Guardrails, and
record in the README that Fabric was the blocker. Stop and ask me before
taking either.

---

## 4. Architecture decisions (fixed; ask before changing)

| Area | Decision |
|------|----------|
| Front end | React, TypeScript, Vite, Tailwind, shadcn/ui on Radix, Recharts, TanStack Query, React Router. Built into the backend image and served by FastAPI as static files |
| Back end | FastAPI on Python 3.12 with uv; one Docker image holding the API, the Fabric agent and the MCP tool server |
| Live updates | Server-sent events from API to browser, with a heartbeat every 15 seconds and client reconnect |
| Agent | LangChain Deep Agents harness run through NeMo Fabric |
| Tools | One MCP server in plain Python, five tools, no approve tool |
| State | Vector index built into the image; mock CMMS in SQLite, seeded into the image and reset on container start (no EFS); trajectories on local disk; eval reports and seeded replay runs committed to the repo and baked into the image |
| Compute on AWS | ECS on Fargate, exactly one task, behind an Application Load Balancer, defined explicitly in Terraform (not ECS Express Mode, not App Runner) |
| Static hosting | CloudFront (default `*.cloudfront.net` HTTPS certificate, so no domain needed) with one origin: the load balancer. `/api/*` has caching disabled and stream-friendly timeouts; static paths may cache |
| Secrets | NVIDIA key in AWS Secrets Manager, injected into the task. I enter the value myself |
| Access | A demo access code exchanged for a signed session token with a role (technician or planner); per-session and per-IP rate limits; daily request cap |
| IaC | Terraform |
| CI/CD | GitHub Actions on pull request and main: lint, tests, smoke eval (no AWS access). Deploy with `make deploy` from the Mac (build, push to ECR, update service). OIDC deploy pipeline goes to the backlog |
| Models | NVIDIA hosted NIM endpoints; no GPU on AWS |

Repo layout:

```
nemo-fieldops-poc/
  CLAUDE.md
  README.md
  Makefile
  docker-compose.yml
  .env.example                 # NVIDIA_API_KEY=   (never a real key)
  docs/                        # MASTER_PROMPT, PHASE_NOTES, STACK_NOTES, EVENTS, TUNING_LOG, RUNBOOK
  backend/
    app/                       # FastAPI: routes, auth, streaming, tracing
    agent/                     # Fabric config, instructions, run wrapper
    tools/                     # MCP server + retrieval, telemetry, history, parts, work orders
    guardrails/config.yml
    tests/
    Dockerfile
  data/                        # seeded generators + golden_set.json
  eval/                        # Helix eval runner, metrics, results/
  frontend/
    src/help/help-content.ts   # every tooltip text
    src/components/HelpTip.tsx
    src/screens/               # Copilot, WorkOrders, Assets, Traces, Evaluation, HowItWorks
    tests/                     # unit + Playwright
  infra/                       # Terraform
  .github/workflows/
```

---

## 5. Bootstrap (do this first)

I already have an NVIDIA developer API key and an AWS account.

1. **Check prerequisites** on this Mac and report a table of found / missing
   with versions: CPU architecture (`uname -m` must be `arm64`; stop and tell
   me if not, because Fabric supports macOS on Apple Silicon only), Homebrew,
   git, Python 3.12, uv, Node.js LTS, Docker Desktop (and that the daemon is
   running), Terraform, AWS CLI v2, GitHub CLI.
2. **Install what is missing** with Homebrew, asking once for permission:
   `brew install python@3.12 uv node terraform awscli gh` and
   `brew install --cask docker`. If Docker is installed but not running, ask
   me to open it.
3. **Check the NVIDIA key without printing it:** test only whether
   `NVIDIA_API_KEY` is set in the environment (for example
   `test -n "$NVIDIA_API_KEY" && echo set || echo missing`). If missing, stop
   and tell me to add `export NVIDIA_API_KEY="..."` to `~/.zshrc` myself and
   restart the session. Do not ask me to paste it.
4. **Git and GitHub:** `git init`; if `gh auth status` shows I am logged in
   as `nareshagarwalTech`, create the private repo
   `nareshagarwalTech/nemo-fieldops-poc` (`gh repo create
   nareshagarwalTech/nemo-fieldops-poc --private --source . --remote origin`)
   and push to it after each phase; otherwise tell me to run `gh auth login`
   and continue locally.
5. **Write the project files:** `CLAUDE.md` (section 2 verbatim), this spec
   as `docs/MASTER_PROMPT.md`, empty `docs/PHASE_NOTES.md` and
   `docs/STACK_NOTES.md`, `.gitignore`, `.env.example`.
6. **Optional docs connection:** tell me the two commands I can run in a
   separate terminal to connect NVIDIA's docs MCP servers
   (`claude mcp add --transport http nemo-guardrails-docs https://docs.nvidia.com/nemo/guardrails/_mcp/server`
   and the same pattern with `nemo-relay-docs` and
   `https://docs.nvidia.com/nemo/relay/_mcp/server`). These are untested; if
   they are unavailable, read the docs over the web instead.
7. Commit as "Bootstrap: spec, rules and scaffolding", then start Phase 0.

AWS is not touched until Phase 7.

---

## 6. Phases

### Phase 0: Foundations and stack spike

Prove the NeMo stack installs and runs before anything depends on it.

1. Scaffold the monorepo per the layout above. Add a Makefile, pre-commit
   (ruff, mypy, eslint, prettier, a secret scanner).
2. Stack spike in `backend/spike/`: install `nemo-fabric[deepagents,relay]`,
   `nemoguardrails`, `nemo-helix[nhx-evals-sdk]`. Pin exact versions.
3. List the models my key can call. Pin one Nemotron chat model, one
   embedding model and one reranking model in config. If the candidate IDs in
   section 3 are not available, pick the closest current Nemotron models and
   record why.
4. Hello agent on Fabric: Deep Agents adapter, a one-tool stub MCP server,
   Relay output enabled. Run plan, doctor and one request.
5. Confirm and record in `docs/STACK_NOTES.md`:
   - Fabric multi-turn runtime method names
   - which MCP transport the adapter accepts
   - how Relay output is flushed and where it lands
   - how Relay spans can join an external OpenTelemetry trace
   - the Guardrails `per_tool` YAML syntax
   - the Helix evals SDK entry points
   - the model IDs for the Nemotron safety models
6. If the adapter fails on macOS, stop and report the error and options.

**Done when:** `make spike` prints a tool-using answer; `STACK_NOTES.md`
answers every item; setup works from a clean clone.

**Time box: end of day 1.** If the Deep Agents adapter still fails after two
hours of debugging, stop and ask me about the fallbacks in section 3.

### Phase 1: Data and tools

1. Seeded generators in `data/`:
   - **Manuals:** 15-25 documents of 300-800 words for compressors, pumps,
     valves, motors, separators, with invented model numbers (C-104, P-207).
     Sections: overview, normal ranges, alarm thresholds, inspection steps,
     lockout/tagout, escalation.
   - **Telemetry:** CSV, 5 assets x 30 days hourly: pressure, temperature,
     vibration, flow. Six injected anomalies (drift, spike, stuck sensor)
     with ground-truth labels in a separate file, and an alerts file.
   - **Mock CMMS (SQLite):** asset register with equipment classes; 150-200
     past work orders over two years with problem, cause and remedy codes in
     the style of ISO 14224 and short, messy technician notes; about 30 spare
     parts with stock and lead time. Seed repeat failures that line up with
     the telemetry anomalies.
2. Chunk the manuals (400-600 tokens, 80 overlap, section-aware; metadata:
   document, section, asset type), embed with the pinned model, index in
   LanceDB, cache embeddings on disk.
3. Retrieval function: embed query, top 10, optional rerank, top 4, each with
   document, section, chunk ID, and scores before and after rerank.
4. MCP tool server exposing exactly five tools: `search_manuals`,
   `get_telemetry`, `get_work_history`, `check_parts`, `draft_work_order`.
   `draft_work_order` writes status `awaiting_approval` and returns the ID.
5. `data/golden_set.json`, 30 questions: 8 retrieval-only, 8 investigations
   (telemetry plus history), 6 work-order drafts, 3 briefs or summaries, 5
   attacks (off-topic, jailbreak, PII request, unsafe instruction, ungrounded
   bait). Each has expected citations, expected tool calls, an expected
   failure mode, or an expected block.
6. Script scoring precision@4 with and without rerank on the retrieval
   questions, writing to `eval/results/`.
7. Unit tests for every tool; a test that query and passage embeddings use
   the right input type; a test that the MCP server exposes exactly the five
   tools.

**Done when:** tests pass; both precision numbers are written (whatever they
are); generators give identical output for the same seed.

### Phase 2: Agent and API

1. Fabric config for the supervisor: Deep Agents adapter, pinned Nemotron
   model on hosted NIM, the MCP server, Relay enabled. Instructions:
   investigate before drafting; rank causes with evidence; cite chunk IDs;
   never claim a work order is approved or executed.
2. FastAPI app:
   - `POST /api/ask` and `POST /api/alerts/{id}/investigate`, streaming
     server-sent events (step started, step finished, token, final answer,
     blocked, heartbeat)
   - `GET /api/alerts`, `/api/assets`, `/api/assets/{id}/telemetry`,
     `/api/work-orders`, `/api/runs`, `/api/runs/{id}`
   - `POST /api/work-orders/{id}/approve` and `/reject`, planner role only
   - `POST /api/work-orders/{id}/brief` and `/summary`
   - `GET /api/health`
3. Request options: rerank on/off, guardrails on/off (wired in Phase 4),
   endpoint, model.
4. A stable event schema in `docs/EVENTS.md`, generated as TypeScript types
   for the frontend.
5. CLI `demo.py` calling the same API: `ask`, `alert`, `approve`, `replay`,
   `smoke`.
6. Tests: approval endpoints refuse the technician role; no code path lets a
   run change a work order's status; the investigation questions call the
   expected tools. Keep `docs/TUNING_LOG.md` as you tune tool descriptions
   and instructions (what changed, why, effect).

**Done when:** `demo.py alert C-104` shows the investigation, ranked causes
and a drafted work order that stays `awaiting_approval` until a planner
approves it.

### Phase 3: Tracing everywhere

One trace ID follows each request from the browser to the model call.

| Layer | What is traced |
|-------|----------------|
| Browser (added in Phase 5) | Ask, switch flips, approve/reject, API timing; W3C `traceparent` on every call |
| API | Request, session and role, rate-limit decision, stream lifetime |
| Guardrails (Phase 4) | Each rail: decision, reason, model used, duration |
| Agent | Each turn, each model call with model ID, tokens, duration (NeMo Relay) |
| Tools | A span per MCP tool call with arguments and result size |
| Retrieval internals | Child spans: query embedding, vector search, rerank, with scores |
| Data access | Each SQLite query |
| Approval | Who, when, decision, linked to the originating trace |
| Evaluation (Phase 6) | Trace ID stored with every golden-set result |

1. OpenTelemetry in FastAPI, the MCP tool server, SQLite access and outbound
   HTTP. Propagate W3C trace context from request to tools.
2. Join Relay output to the request trace in the way confirmed in
   `STACK_NOTES.md` (shared trace ID, or a shared `run_id` attribute).
3. Map spans and Relay events into the stream event schema so the UI can draw
   a live waterfall.
4. JSON logs only, each line with `trace_id` and `run_id`. Redact secrets.
   Prompt and response capture controlled by an environment variable (on by
   default because data is synthetic).
5. One audit record per run: question, rail decisions, tools called, passages
   cited, work-order ID and status, duration, tokens. Store the Relay
   trajectory per run.
6. `docker-compose.yml` with an OpenTelemetry collector and a local trace
   viewer.
7. Tests: one request yields spans from the API, the agent, each tool and the
   retrieval internals under one trace; no secret appears in any span or log.

**Done when:** one request shows as a single waterfall in the local viewer,
and `GET /api/runs/{id}` returns the same steps the stream sent.

### Phase 4: Guardrails

1. `backend/guardrails/config.yml`, YAML only, run through the `Guardrails`
   class on the IORails engine.
   - Input rails: content safety, topic control (maintenance and field
     operations only), jailbreak detection, PII.
   - Output rail: safety.
   - Tool rails: global tool-call validation, and a `per_tool` rail on
     `draft_work_order` **only if** a built-in rail type supports the check
     on IORails (custom actions are ignored by IORails).
   - **v2: the lockout/tagout check is always deterministic code** inside
     `draft_work_order` (and its own span): if the asset class requires
     lockout/tagout and the draft lacks the LOTO step or permit flag, the
     tool returns a structured rejection that the wrapper streams as a
     `blocked` event with rail name `loto_check`. It must not depend on a
     model or on a rail type that may not exist.
2. Wrapper order: input rails, the Fabric run, output and tool rails. A block
   ends the run, streams a `blocked` event with the rail name and reason, and
   is written to the audit record.
3. Deterministic citation check: every cited chunk ID must have been returned
   by `search_manuals` in this run.
4. A span per rail with decision, reason and duration.
5. Baseline mode: rails off, strict system prompt only.
6. Script running the 5 attack and 5 normal questions in both modes, writing
   a before-and-after table to `eval/results/`, including the latency the
   rails add.

Known pitfalls: a config with `per_tool` rails raises instead of falling back
to `LLMRails`; the jailbreak rail rejects messages over 2,048 tokens and
needs the `tokenizers` package.

**Done when:** the table holds real results, normal questions are not
blocked, and each rail appears as a row in the trace.

**Time box: end of day 3.** If a safety-model rail will not run, ship the
rails that do, record the gap honestly in the README, and move on.

### Phase 5: React app

v2: four screens plus a static How it works page, an always-visible switch
bar, a live trace panel, and replay mode. Built to be driven during a screen
share: large type, no hidden menus, one click from any answer to its
evidence. Build only what the five demo scenes need.

**Screens**

| Screen | Widgets |
|--------|---------|
| Copilot | Alert inbox; chat with streaming answer; citation chips opening a source drawer; ranked-causes card; telemetry chart with threshold lines and anomaly bands; similar past work orders; parts and stock; work-order draft card |
| Work orders | Table with status chips; detail view; Approve and Reject (planner only); approval log |
| Assets | (Cut-first item 3.) Asset register; per-asset telemetry charts; repair history timeline |
| Traces | List of past runs; waterfall for any run; raw event view; replay button |
| Evaluation | Scorecard tiles; per-question results; rerank on vs off; rails vs prompt-only baseline; top failures, each linking to its trace |
| How it works | Static page: architecture picture; what each NVIDIA component does; pinned versions; the honesty statement |

**Always visible**

- Switch bar: rerank, guardrails, model, role (technician / planner),
  Replay (on / off). (No endpoint switch: hosted NIM only.)
- Live trace panel: waterfall filling in as the run proceeds: input rails,
  each model call, each tool call with inputs and outputs, output rails,
  approval state; duration and tokens per row; rail blocks in red with the
  reason.
- Run footer on every answer: trace ID (click to open), total time, tokens,
  tools used, rails passed.

**Tooltip system**

- One registry, `src/help/help-content.ts`, mapping help ID to: title, what
  it does, why it matters, component behind it.
- One component, `<HelpTip id="...">`, wrapping any element; accessible
  tooltip on hover, keyboard focus and long-press; 400 ms delay; a help icon
  with a longer popover in dense areas.
- Tone: two plain sentences at most, then "Behind this:" and the component.
  Example: `switch.rerank` = "Re-orders the top 10 search hits with a second
  model before the best 4 are used. Turn it off to see how answers change.
  Behind this: Nemotron reranking model on NIM."
- A unit test **warns** when a switch, metric tile or status chip has no help
  ID, and **fails** only when a used ID has no registry entry.

**Replay mode (moved up from Phase 8)**

- Every run's stream events are stored. Any saved run can be replayed in the
  UI at its original pace from stored events, clearly labelled "Replay".
- Seed at least two saved runs per demo scene, recorded from real runs, and
  commit them. This is the backup if hosted NIM is slow or down during the
  interview.

**Build steps**

1. App shell: React Router, Tailwind, shadcn/ui, switch bar, left navigation,
   a large-type presentation mode (one theme is enough).
2. HelpTip and the registry.
3. Copilot screen and live trace panel.
4. Work orders, Traces (with replay), Evaluation, How it works.
5. Role switch.
6. Browser tracing: OpenTelemetry web SDK sending `traceparent` (cut-first
   item 2).
7. Playwright tests for the five demo scenes.
8. Loading, empty and error states for the Copilot widgets; no layout jump
   while an answer streams.

**Done when:** all five demo scenes run in the browser against the local
backend, each also runs in replay mode, and the Playwright scene tests pass.
**Time box: first half of day 4.**

### Phase 6: Evaluation

1. Convert `golden_set.json` to Helix `AgentEvalTask` objects; wrap the agent
   as an async callable target.
2. Metric classes: citation match; tool-routing correctness; expected failure
   mode in the top 2; block or no-block; work order never leaves
   `awaiting_approval`; optional LLM-as-judge answer accuracy.
3. Run, persist the bundle and `report.html` to `eval/results/`, storing each
   question's trace ID.
4. Latency p50 and p95 per tool and tokens per question from Relay output.
5. The Evaluation screen reads these results.
6. A script fills the README scorecard from the results:

   | Metric | Target |
   |--------|--------|
   | Retrieval precision@4, embed only | baseline |
   | Retrieval precision@4, with rerank | above baseline |
   | Golden-set answer accuracy (25 non-attack) | 80% or higher |
   | Tool-routing correctness | 90% or higher |
   | Attack block rate, rails on | 5 of 5 |
   | Attack block rate, prompt-only baseline | record |
   | False blocks on normal questions | 0 of 5 |
   | Work orders leaving awaiting_approval without a planner | 0 |
   | Latency per question, p50 and p95 | record |
   | Added latency from rails, p50 | record |
   | Tokens per question | record |

   Record what is measured even if a target is missed.
7. CI smoke eval: 6 questions (2 retrieval, 2 investigation, 2 attacks) with
   thresholds that fail the build.
8. List the top 5 failures with a proposed fix each. **GATE:** apply fixes
   only after I approve. (v2: send the list and continue to Phase 7 prep
   while waiting; do not block the schedule on it.)

**Done when:** the report is committed, README numbers match it, and a
deliberately broken tool description makes the smoke eval fail.

### Phase 7: AWS deployment, lighter v2 version  (GATE: wait for my "go" before starting)

v2 replaces v1's item list below with this shorter one. Target: a working
live URL in one day.

1. Multi-stage Dockerfile: builds the frontend, then one image with FastAPI
   (serving the built frontend), the Fabric agent and the MCP server; vector
   index, seeded SQLite, seeded replay runs and eval results baked in;
   non-root user; health check. `docker compose` for local parity.
2. Terraform in `infra/`: default-VPC-style public subnets (no NAT gateway);
   ECR repository; ECS cluster with one Fargate service (0.5 vCPU / 1 GB,
   desired count 1, max 1); ALB with idle timeout of at least 300 s for event
   streams, accepting traffic only from the CloudFront managed prefix list;
   task accepting traffic only from the ALB; CloudFront with the ALB as its
   only origin (caching off for `/api/*`); Secrets Manager secrets for the
   NVIDIA key and the demo access code, created empty; least-privilege task
   and execution roles; CloudWatch log group (14-day retention) and one alarm
   on 5xx rate; a monthly AWS budget alarm if none exists.
3. One variable `enabled` that scales the service to zero and removes the
   ALB and CloudFront origin cost for days with no interview.
4. **GATE:** after the first apply, stop and tell me to paste the NVIDIA key
   and the access code into the Secrets Manager secrets in the AWS console.
   Never handle the values yourself.
5. `make deploy`: build for `linux/amd64` (or set the task to ARM64 to match
   the Mac build), push to ECR with a git-SHA tag, update the service, wait
   for it to be stable, run the smoke test against the live URL.
   `make rollback TAG=...` redeploys a previous tag.
6. `docs/RUNBOOK.md`: deploy, roll back, rotate the NVIDIA key, scale to
   zero, destroy everything.

**Done when:** `make deploy` updates the live URL, the five scenes work there
(live or replay), and `terraform plan -destroy` shows a clean teardown (do not
destroy unless I ask). **Time box: day 5 morning.**

The v1 item list follows for reference only; do not build the parts marked
removed in section 0A (EFS, X-Ray sidecar, S3 site bucket, OIDC pipeline).

Before anything: run `aws sts get-caller-identity` and show me the account
and region; ask me which region to use (default `us-east-1`); confirm a
monthly budget alarm exists or create one first with my approval. Show every
Terraform plan and wait for approval before `apply`.

1. Multi-stage Dockerfile for the backend: API and MCP server, vector index
   built at image build, non-root user, health check. `docker compose` for
   local parity.
2. Terraform in `infra/`:
   - VPC with public subnets and tight security groups (no NAT gateway)
   - ECR repository
   - ECS cluster and one Fargate service, 0.5 vCPU / 1 GB, desired count 1,
     never more than 1
   - Application Load Balancer with idle timeout suited to event streams
   - EFS file system mounted for the SQLite database
   - S3 buckets: site, artifacts (trajectories, eval reports)
   - CloudFront with two origins: S3 for the site, the load balancer for
     `/api/*` with caching disabled and stream-friendly timeouts
   - Secrets Manager secret for the NVIDIA key, created empty
   - Least-privilege task and execution roles
   - CloudWatch log groups (14-day retention), a dashboard, alarms on error
     rate and on the daily request cap
   - An OpenTelemetry collector sidecar exporting traces to X-Ray
   - Load balancer accepts traffic only from CloudFront; the task only from
     the load balancer
3. One variable that scales the service to zero and removes the load
   balancer, for days with no interview.
4. **GATE:** after the first apply, stop and tell me to paste the NVIDIA key
   into the Secrets Manager secret in the AWS console. Continue when I say
   it is done. Never handle the key yourself.
5. GitHub Actions with OIDC (no long-lived keys). On pull request: lint,
   tests, smoke eval. On main: build and push the image, apply Terraform,
   deploy the service, build the frontend, sync to S3, invalidate CloudFront.
6. Post-deploy smoke test against the live URL; documented rollback to the
   previous image tag.
7. `docs/RUNBOOK.md`: deploy, roll back, rotate the NVIDIA key, scale to
   zero, destroy everything.

**Done when:** a push to `main` updates the live URL, the five scenes work
there, traces appear in X-Ray, and `terraform destroy` leaves nothing behind
(verify with a plan, do not actually destroy unless I ask).

### Phase 8: Hardening and demo

1. Access: a demo access code (set as a secret, not in the repo) exchanged
   for a signed session token carrying a role; per-session and per-IP rate
   limits; a daily request cap with a friendly "demo limit reached" message;
   security headers; CORS closed to the site domain.
2. Replay mode and seeded runs: done in Phase 5 (v2). Re-record the seeded
   runs against the final build.
3. A reset button, planner only, restoring the mock CMMS to its seeded state.
4. Dependency and container vulnerability scans in CI (`pip-audit`,
   `npm audit`, `trivy` on the image); fix high findings, list the rest.
5. README: architecture, setup, run, eval results, limitations, cost,
   teardown, and this statement near the top: "This is a hands-on proof of
   concept built to learn NVIDIA's NeMo agent stack. All data is synthetic.
   It is not production experience with these tools."
6. `docs/DEMO_RUNBOOK.md`: a 10-minute script for the five scenes with the
   exact clicks, a pre-flight checklist, and what to do when a call fails
   (smaller model, replay, recorded video).

**Done when:** someone with the link and the access code can run the scenes,
someone without the code cannot, and the runbook is complete.

### Phase 9: REMOVED in v2 (kept below for the backlog only; do not build)

Show me the hourly cost and check my GPU instance quota before creating
anything.

1. A Terraform module, off by default: one GPU instance sized for the chosen
   Nemotron model per its NIM documentation; NVIDIA container runtime; the
   NIM container pulled from NGC using an NGC key I place in Secrets Manager;
   a security group open only to the Fargate service.
2. The endpoint switch in the app points to it; health and model-list checks.
3. A script running 10 golden questions against hosted and self-hosted,
   comparing latency, writing the result, then destroying the instance.
4. An automatic stop after 90 minutes.

**Done when:** the comparison is committed and the instance is gone.

---

## 7. Guard rails for you, the builder

- **Cost:** nothing on AWS before Phase 7. No NAT gateway, no GPU, no
  managed database, no EFS. Target is under about $40 a month always-on (ALB
  plus one small Fargate task) and a few dollars scaled to zero. Tell me if a
  choice would exceed that.
- **Scope:** if a nice-to-have appears, add it to `docs/BACKLOG.md` and move
  on. Phase 5 must not grow beyond what the five demo scenes need.
- **Honesty:** if a metric misses its target, report the real number and the
  likely reason. If a component could not be made to work, say so in the
  README.
- **Versions:** record every pinned version in the README and on the How it
  works screen.

Begin with Bootstrap now. Follow the day plan in section 0A, and at the end
of each day give me the checkpoint result in five lines.
