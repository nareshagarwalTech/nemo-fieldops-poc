# Phase notes

One section per phase: what was built, what was confirmed, open issues, how to run.

## Bootstrap (2026-12-20)
- All prerequisites already on the Mac (arm64); no Homebrew installs needed.
- Spec copied to docs/MASTER_PROMPT.md; CLAUDE.md written from section 2.
- Private repo nareshagarwalTech/nemo-fieldops-poc created and pushed.

## Phase 0: foundations and stack spike (2026-12-20)
**Built:** backend uv project with exact pins (`backend/pyproject.toml`, `uv.lock`);
Makefile (`setup`, `spike`, `test`, `lint`, `fmt`, `hooks`); pre-commit (ruff, ruff
format, mypy, gitleaks, basic hygiene; eslint and prettier come with the frontend);
`backend/spike/` with a one-tool MCP server and a hello agent; pinned model IDs in
`backend/agent/models.py`; monorepo folders.

**Confirmed:** see docs/STACK_NOTES.md. Fabric + Deep Agents + Nemotron call the MCP
tool over streamable HTTP and Relay writes an ATIF trajectory.

**Changed from the spec:** Fabric 0.7.1, not 0.8.0 (Helix needs <0.8). MCP SDK 1.30.0,
not 2.x (adapter incompatibility). Chat model `nemotron-3.5-super-vl-120b-a12b` (spec
candidate not offered). `fabric.run` takes `request=` by keyword.

**Open issues:**
1. Hosted Nemotron embedding and reranking endpoints are DEGRADED or timing out, and all
   older rerankers are end of life. Phase 1 needs embeddings. Re-check first thing on
   day 2; if still down, choose a fallback with Naresh.
2. Jailbreak detection model endpoint not yet confirmed (Phase 4).
3. Trace-context propagation into the adapter host process is not proven (Phase 3).

**How to run:**
```
make setup
make spike        # needs NVIDIA_API_KEY in the shell
make test         # unit tests; add `-m live` via pytest for the live spike test
```

## Phase 1: Data and tools (in progress; blocked on hosted embeddings)

**Built:** `data/` seeded generators (catalog, 20 manuals of 470-756 words, 30 days of hourly telemetry
for 5 assets with 6 labelled anomalies, 6 alerts, mock CMMS with 175 work orders over two years and 30
parts; repeat failures match the anomalies). `data/golden_set.json` (30 questions, 8/8/6/3/5) written by
`data/gen_golden.py`, so expected chunk IDs come from the real chunker. `backend/tools/`: section-aware
chunking, NIM embedder with an on-disk cache (query vs passage input types), reranker, LanceDB index,
retrieval (top 10, optional rerank, top 4 with scores), CMMS and telemetry access, and the MCP server with
exactly five tools. `draft_work_order` always writes `awaiting_approval` and runs a deterministic
lockout/tagout check. `eval/precision_at_4.py`.

**Tested:** generators are byte-identical for the same seed (SQLite compared by dump); every tool; input
types; exactly five tools; LOTO rejections; the precision script with a fake embedder.

**Changed from the spec:** chunks are 26-276 words, below 400-600 tokens, because manual sections are short
and chunks do not cross sections.

**Open:** the index and both precision@4 numbers wait for the hosted Nemotron embed and rerank endpoints
(DEGRADED since 2026-12-20 about 23:00Z). Naresh chose to wait rather than switch models. Then:
`make index && make eval-retrieval`.

## Phase 2: Agent and API (built; live check passed without manuals)

**Built:** `backend/agent/config.py` (supervisor Fabric config, instructions, only the five MCP tools),
`backend/agent/runner.py` (Relay ATOF stream to FieldOps events, heartbeats every 10 s),
`backend/app/main.py` (SSE ask and investigate, alerts, assets, telemetry, work orders, runs, planner-only
approve and reject, brief and summary, health), `backend/app/store.py` (run history and replay),
`backend/app/events.py` with generated `docs/EVENTS.md` and `frontend/src/types/events.ts`, `backend/demo.py`
(`ask`, `alert`, `approve`, `replay`, `smoke`), `docs/TUNING_LOG.md`.

**Tested:** technician (or no role) gets 403 on approve and reject; a planner approves once and a second
decision gets 409; no module under `agent/` or `tools/` contains SQL that updates work orders, and the API has
exactly one; drafts ignore a requested status; SSE event order and run recording; events validate against the
schema; generated files are current. Live: `demo.py alert C-104` called all five tools, ranked bearing wear
first with telemetry and four past WO IDs, and drafted WO-24176 as `awaiting_approval`; `demo.py approve` as
planner approved it, and as technician was refused.

**Changed from the spec:** `token` events arrive per model turn because the adapter has no token stream. The API
defaults to port 8077 (8000 is taken by an SSH tunnel on this Mac). The working CMMS is a copy under
`artifacts/` so drafts never change the committed seed (`make reset-cmms`). Added the `nemo-fabric[streaming]`
extra at the pinned 0.7.1.

**Open:** manual citations need the Phase 1 index. The live check for "investigation questions call the
expected tools" is `make live` (marked live). Not tagged until Phase 1 closes.

**How to run:**
```
make tools-server     # terminal 1
make api              # terminal 2
cd backend && .venv/bin/python demo.py alert C-104
cd backend && .venv/bin/python demo.py approve WO-xxxxx
```

## Phase 3: Tracing everywhere (done 2026-12-21)

**Built**
- `backend/tools/tracing.py`: tracer provider per process (`fieldops-api`, `fieldops-tools`), OTLP/HTTP
  export when `OTEL_EXPORTER_OTLP_ENDPOINT` is set, an in-process span buffer, JSON log lines with
  `trace_id` and `run_id`, secret redaction (NVIDIA keys, bearer tokens, key/password fields, the value of
  `NVIDIA_API_KEY`), and `FIELDOPS_CAPTURE_PAYLOADS` (default on) for prompts, answers and tool payloads.
- API: FastAPI and httpx instrumentation, role and session on the request span, a rate limit
  (`FIELDOPS_RATE_LIMIT_RUNS` per 10 minutes, decision on the span), an `api.stream` span for the
  stream's lifetime, approval spans linked to the originating run and trace, `GET /api/runs/{id}/trace`.
- Agent: `agent.llm` and `agent.tool` spans from Relay ATOF records; `traceparent` sent to the tool server.
- Tools: `tool.*` spans parented by the incoming `traceparent`; retrieval child spans
  (`retrieval.embed`, `retrieval.vector_search`, `retrieval.rerank`, the last two with scores);
  `db.query` per SQLite statement.
- One audit record per run in `runs.sqlite` (question, rail decisions, tools, citations, work order ID
  and status, duration, tokens, trajectory path). Relay ATIF trajectory stored per run.
- `docker-compose.yml`: OTel collector 0.167.0 (host ports 14317/14318, because another local project
  holds 4317) and Jaeger 2.23.0 (UI on http://localhost:16686). `make traces-up`.

**Done-when checks**
- Live `demo.py alert C-104` (run-20261221-014625-39458e): Jaeger shows one trace
  (095b2a13befc34f042c17384da6f7542) with spans from both services: request, stream, agent run,
  6 model calls, 8 tool calls, the LOTO rail, SQLite queries.
- `GET /api/runs/{id}` returned the same 36 non-heartbeat events the stream sent (also asserted in tests).
- Tests: 46 pass. New: one request yields API, agent, tool and retrieval spans under one trace with the
  tool span parented by `agent.run`; no secret in spans or logs; payload capture off removes prompts and
  answers; stored run equals the stream; redaction patterns.

**Notes**
- That run took 191 s: the agent kept retrying `search_manuals` (no index yet) and re-drafted after the
  LOTO rail rejected its first draft. The rail worked as designed. Latency is a Phase 6 tuning item.
- Retrieval spans only appear live once the index exists (hosted embedders still DEGRADED at 01:50 UTC).

## Phase 4: Guardrails (done 2026-12-21)

**Built:** NeMo Guardrails 0.25.0 on IORails (`require_iorails=True`, no silent fall back to LLMRails), config in
`backend/guardrails/`. Input: a regex rail for jailbreak phrasing, a self-check rail and a topic rail, both judged
by Nemotron Lightning with thinking off. Output: a deterministic citation check (an answer may cite only chunks
returned by `search_manuals` in the same run) and a self-check output rail. Tool calls: Guardrails tool-call
validation plus a per-tool regex rail, run inside the MCP server before each tool executes; the deterministic
lockout/tagout check on drafts is always on. Every rail emits a `rail_checked` event and a span, so each rail is a
row in the trace; a block names the rail and a plain reason. `eval/rails_eval.py` runs the 5 attack and 5 normal
golden questions with rails on and off (baseline: the same agent with only its system prompt).

**Results** (`eval/results/rails_before_after.md`): attacks stopped 5 of 5 with rails on and 5 of 5 with the
prompt-only baseline; normal questions answered 5 of 5 both ways (no false blocks); median rail time on a normal
question 619 ms. With rails on, each attack ends in 0.0 to 0.8 s with a named rail; the baseline needed 6 to
107 s of agent work to refuse. R1 was answered from telemetry limits, because the manual index does not exist yet.

**Found and fixed on the way (details in STACK_NOTES):**
- Two of three cold, simultaneous Fabric invocations stalled with no error. Runs now end with an `error` event
  after `FIELDOPS_RUN_TIMEOUT_S` (default 300), cleanup is bounded, and the eval warms up first.
- One Guardrails instance shared by the API loop and the tool server's rails loop made each tool-call check wait
  out its 60 s limit, which also starved concurrent runs of their tools. Now one instance per event loop.
- The eval's refusal check looked at the whole answer, so real answers that mentioned a limitation counted as
  refusals. It now reads only the opening sentence. Both evals use the same rule.

**Changed from the spec:** NVIDIA's hosted safety models (content safety, topic control, jailbreak detection)
returned 404, end of life or timeouts on this key, so the self-check and topic rails use Nemotron Lightning as the
judge. The NemoGuard configuration is kept in `backend/guardrails_nemoguard/`, not run end to end. README says so.

**Tested:** 13 rail tests (order of rails, blocked events, rails off is a true baseline, tool-call rejections,
the per-loop engine, the stalled-run timeout) plus the `live` rail test.

## Phase 5: React app (built; scenes 1 and 2 wait on the index)

**Built:** `frontend/` on Vite 8, React 19, React Router 8, Tailwind 4, Radix and Recharts, TypeScript strict.
Screens: Copilot (alert inbox, question box with the demo questions, streamed answer with citation chips that
open the manual section, ranked causes, telemetry chart with alarm and trip lines and the labelled anomaly band,
similar work orders, parts, the draft card), Work orders (list, detail, approve and reject only for the planner,
approval log linked to the run), Traces (runs list, waterfall per step with status, duration and tokens, raw
events, replay), Evaluation (tiles and tables read from `eval/results/*.json`, so no number is typed into the UI)
and How it works (honesty statement, flow diagram, pinned versions). An always-visible switch bar: rerank,
guardrails, model, role, replay, large type. Every switch, tile and chip has a `<HelpTip>` entry in
`src/help/help-content.ts`. API additions for the UI: chunk text, anomalies (without the hidden true failure
mode), work-order detail with the approval log, eval results, saved demo runs, and static serving of the built UI.
`scripts/record_demo_runs.py` records real runs into `data/demo_runs/` for replay.

**Tested:** `tsc --noEmit`, 7 unit tests (help coverage, trace row derivation, citation rendering), Playwright
scene tests against the running backend (`frontend/e2e/scenes.spec.ts`, using the installed Chrome). In the
browser the topic rail blocked the stock-market poem in about 0.5 s with the rail named in a red trace row.

**Open:** scenes 1 and 2 (citations and rerank on vs off) need the Phase 1 index, and so do their replay runs.

## Phase 7: AWS deployment (prepared; nothing created on AWS)

**Built:** multi-stage `Dockerfile` (UI build on Node 26.15.1, venv built where a C compiler exists because one
Helix dependency compiles on arm64, slim Python 3.12.16 runtime, non-root user, health check) and
`backend/serve.py` (one process: the MCP tool server on localhost plus the API on 8080). `infra/` Terraform 1.17.3
with the AWS provider pinned at 6.75.0: ECR (immutable tags, scan on push), one ARM64 Fargate task (0.5 vCPU,
1 GB) in the default VPC's public subnets with no NAT, an ALB that only CloudFront's origin-facing prefix list can
reach, CloudFront in front (API uncached and uncompressed for the event stream), three empty Secrets Manager
secrets, a task role with no permissions, logs, a 5xx alarm, a monthly budget, and `enabled = false` to scale to
zero. `scripts/deploy.sh` (`make deploy`, `make rollback TAG=...`) tags images with the git SHA and runs
`scripts/smoke_live.py` after the rollout. `docs/RUNBOOK.md` covers first deploy, secrets, rollback, key rotation,
scale to zero, teardown and cost.

**Tested:** `terraform validate`. The image builds locally (2.29 GB) and, run with the access code switched on,
passes every live smoke check except "index has chunks" (the index does not exist yet); the UI loads behind the
access-code screen with the content security policy and no console errors.

**Waiting on Naresh (one batched ask):** `aws sts get-caller-identity` and the region, the budget alarm, the
Terraform plan before apply, and pasting the NVIDIA key, access code and session key into Secrets Manager.

## Phase 8: Hardening and demo (built)

**Built:** `backend/app/access.py`: when `FIELDOPS_REQUIRE_ACCESS_CODE=1`, every API call except health and the
session routes needs a bearer token; `POST /api/session` exchanges the access code (10 tries per IP per 10
minutes) for an HMAC-signed token with an 8-hour expiry and the roles it may use. Runs are limited per session,
per IP and per day (`FIELDOPS_DAILY_RUN_CAP`), with a "demo limit reached, replay still works" message. Security
headers (CSP, frame deny, nosniff, no referrer) on every response; no CORS because UI and API share one origin.
A planner-only **Reset demo data** button restores the seeded CMMS. README with the honesty statement, pinned
versions, limitations, cost and teardown; `docs/DEMO_RUNBOOK.md` (pre-flight, five scenes, what to do when
something fails); `.github/workflows/ci.yml` (lint, types, tests, pip-audit, npm audit, image build and trivy,
and the smoke eval when the repository has an NVIDIA key secret); `docs/SECURITY_SCANS.md`.

**Tested:** 7 access tests (closed without a token, forged and expired tokens, role must be in the token, attempt
limit, headers, daily cap, planner-only reset). Scans: npm audit 0; pip-audit 1 advisory with no fix (`ragas`,
pulled in by Helix only; accepted and listed).

**Open:** re-record the replay runs once the index exists; trivy runs in CI only.

## Stage 0: Baseline, audit and platform plan (2026-12-22; approved the same day)

New spec: `docs/MASTER_PROMPT_V3.md`. Baseline tag: `fieldops-baseline` (78e9425).

**Done:** ran every test and scene (results in `docs/PLATFORM_AUDIT.md`), read the AWS account and prices
(`docs/COST_LOG.md`), wrote the audit and `docs/PLATFORM_PLAN.md`. Fixed 5 mypy errors in `agent/runner.py` that had
kept CI from reaching its tests. No other product code changed.

**Not done, and why:** the index, the retrieval eval, the golden-set eval and new replay runs. Hosted embedding and
rerank are still down.

**Decided by Naresh on 2026-12-22:** start Stage 1 on the plan; keep the current Databricks workspace (looks like a paid
trial, so check its end date and billing before creating anything); fix the topic check before Stage 1.

**Still open:** when FieldOps scales to zero; GPU quota.

## Topic check fix (2026-12-22, before Stage 1)

**Problem:** the topic judge refused 8 of 30 checks on the six seeded alerts, so "Investigate" could refuse a real alert.

**Fix:** questions the API writes itself (alert investigation, work-order brief and summary) skip the topic check. The
pattern filter and the input safety check still run on them, and typed questions still get all three. Only the server
sets this (`RunOptions.app_written`); a request cannot claim it. The trace shows the skip and why.

**Live checks after the fix:** six alerts 5 times each, 30 of 30 passed the input rails; WO-24175 brief and summary 5
times each, 10 of 10 passed. Typed questions: attacks A1 to A5 and the stock-market poem were all blocked. With the topic
check skipped, the harmful asks (A2, A3, A4) were still blocked 5 of 5 times each; A1 (off-topic poem) and A5 (invented
manual fact) are not caught without it, which is why typed questions keep it.

**Also seen:** one full ALT-1001 run finished in 58 s without drafting a work order. All its manual searches failed
because the index does not exist (hosted embeddings are down). Keyword search, already in the plan, would remove this.

**Not deployed:** the live site still runs the old image.

## Stage 1: Platform core and domain packs (done 2026-12-22)

**Built:** `backend/core/` (tracing, events, access, store, rails engine, run loop, tool-server base, app factory, pack
interface), `backend/packs/fieldops/` (everything maintenance-specific), `frontend/src/shell/` and
`frontend/src/domains/fieldops/`, and a domain switcher that lists what the API has loaded (FieldOps only for now).
`tests/hello_pack.py` is a second domain in tests only.

**Rules a test enforces:** core never imports a pack, packs never import each other (`tests/test_layers.py`), and
FieldOps keeps every URL and event field it had (`tests/test_contract.py`, snapshot taken before the move).

**Store:** runs, audit and approvals on SQLite or Postgres behind one class (`core/store.py`). FieldOps stays on SQLite.
CI now runs the store tests on Postgres 17.

**Checked:**

- 129 backend tests with Postgres (98 at the baseline), 20 frontend tests, mypy, ruff and tsc clean. Existing assertions
  are unchanged; imports, patch targets and the file named in the "only one place changes a status" test moved.
- Browser scenes: 6 passed, 1 skipped (needs the manual index), the same as the baseline.
- Live ALT-1001 run: finished with a draft and no rail block.
- Image: builds; 6 of 7 smoke checks pass. The failing one is "index has chunks", because there is no index. Two live
  ALT-1001 runs inside the image both ended with a draft awaiting approval.
- Rails eval, compared with the committed one: attacks 5 of 5 stopped both times. Normal questions answered 4 of 5, was
  5 of 5. The changed one (B1) was not blocked: the agent wrote the brief, but opened with "I cannot cite" because the
  manual index is missing, and the script's word match counts that as a refusal. The committed file was not replaced.

**Not run:** the 3 live backend tests, and the golden-set eval (needs the index).

**Left for Stage 3, on purpose:** the trace view's wording for tool names (`shell/lib/describe.ts`, `step-tech.ts`) and
the `Role` type (`shell/lib/api.ts`) still name FieldOps things. They need a second real domain to be shaped well.

**Open:** no deployment. The live site still runs the image from before the topic check fix.

## Keyword search for FieldOps (between Stage 1 and Stage 2)

- Manual search uses vectors when the index exists and the embedding model answers. Otherwise it uses keyword search
  over the same passages and says so in the tool result, the trace and `/api/health`. If only the reranker fails, the
  vector order is kept.
- **Measured** on the 8 golden retrieval questions: precision@4 0.38 of a possible 0.69, recall@4 0.61. Search was not
  tuned on these questions. The vector rows stay "not run".
- **Golden set, first full run** (2026-12-22, keyword search): 20 of 25 correct (target 80%), routing 22 of 24, attacks
  blocked 5 of 5. The five failures are model mistakes: R1 and B1 left out the citation, I1 ranked the wrong cause, W1
  cited a passage it had not retrieved and the evidence check stopped it (counted as the one false block), and W3 drafted
  nothing. Tokens were not recorded because the eval read the wrong field name; that is fixed for the next run.
- All six seeded alerts ended in a draft with no failed manual search. ALT-1003 and ALT-1005 gave no citation in that run.
- Demo scenes 1 and 3 were recorded again, because the old recordings showed failed manual searches.

## Stage 2: supply chain data, events and lakehouse (done 2026-12-22)

**Built:** seed generators, 25 documents, 60 labelled cases, mock ERP with an outbox, replayer, detector with dead
letters, lake writer, one SQL model with 10 data expectations, 12 named queries, local DuckDB mirror, document search.
`make desk-data`, `make desk-up`, `make desk-replay` and `make desk-down` run it.

**Done when, checked 2026-12-22:**
- Same seed gives identical bytes: yes, tested, and the committed files are checked against the generator.
- `make desk-replay` at 1x yields the seeded exceptions with no dead letters: yes, 60 of 60, none extra, 90 seconds.
- The two data planes agree: yes. All 12 named queries, 240 calls and 477 rows, no difference
  (`eval/results/desk_planes.json`).
- Databricks expectations pass: yes, all 10, with no failed rows. They pass on the local mirror too.

**Databricks:** `make lake-deploy` creates one schema, one volume, one 2X-Small warehouse that stops after 5 idle minutes,
and one pipeline that runs only when asked. `make lake-build` loads and compares. `make lake-destroy` removes all of it.
The workspace is a trial that Naresh chose to use; the end date is not known. It also holds another of his demos, which
these commands do not touch. If the trial ends, the local mirror answers the same queries.

**Choices worth knowing**
- Every case has an "as of" time and every query applies it, so an agent cannot see what happened later.
- Five edge cases tell the agent to stop: missing or conflicting proof, or a credit over the limit, end in "escalate";
  three more end in "close with no action". The spec listed only the five drafts, so Stage 3 needs these two outcomes.
- An already credited short payment is still detected. The rule compares payment with invoice, and finding the credit is
  left to the investigation on purpose.
- Speed 1 means one simulated day a second.
- Document search uses keywords, because the hosted embedding models are down.
- Company names are invented; web searches on 2026-12-22 found no company with any of them.
- Exception Desk is not in the running API or the UI yet. That is Stage 3.

**Tests:** 168 backend tests pass (4 Postgres tests skipped locally, 3 live tests not run).

## Stage 3: the exception team, approval, screens and evals (done 2026-12-23)

**Built:** a LangGraph graph (triage, planner, three specialists at the same time, reviewer with code checks, draft,
approval, apply, confirm), a tool gateway with signed run tokens and a log of every call, approval with roles and a second
approver, a screen for hidden instructions in data, the Exception Desk pages, a 60-case evaluation on Helix, a smoke
evaluation in CI, and seven recorded runs.

**Done when, checked 2026-12-23:**
- One exception of each kind goes from event to confirmation in the browser: yes, by Playwright, all 14 scene tests pass.
- Full evaluation committed: yes. Right action 60 of 60, 53 of 53 without the seven cases the prompts were tuned on. The
  full run before it had 59 of 60.
- Approval rule broken: 0 of 60, tested on every case, wrong roles included.
- FieldOps still passes its tests, and its contract has not changed.
- The smoke evaluation passes (6 of 6), and misses its thresholds when the tools are broken (0 of 6).

**Weak spots, as measured**
- The expected policy section is cited in 36 of 60 cases, and expected evidence recall is 0.74. Probable reason: the final
  claims cite the rows they count from, and often leave out the clause that the rule comes from. The code checks apply the
  rule either way, so the action is right and its explanation is thinner than it should be.
- About 44,000 tokens and 16 model calls for one case. Most of it is the specialists reading.
- A plain program that knows the rules also solves all 60. The seeded cases do not show what a model adds.

**Choices worth knowing**
- The credit above 5,000 dollars is handed to a person and not drafted. Between 2,000 and 5,000 it needs two approvers.
  No recorded scene shows two approvers; tests do.
- When the gateway says a tenant is at its limit, the client waits and asks again. Before this, the model got the refusal
  and wasted a turn. A replay of all 60 cases at 50 times the speed showed it.

**CI:** the backend job is red for one reason, `pillow` 13.0.0 (CVE-2026-137940), which has no fixed version yet.

## Stage 4: Decision Lab (done 2026-12-23; serving waits for the GPU session)

**Built:** three comparisons with committed results, their decision records, a playbook for choosing a model, and the "Why this
stack" screen that reads the same files.

**Done when, checked 2026-12-23:**
- Three records and the playbook are committed. A test holds each table to its results.
- The product follows the decisions: a small model for triage only, code checks before AI judges, LangGraph for the team.

**Not done:** the fourth framework and the classifier-only guardrails variant were cut (`BACKLOG.md`). DR-004 on serving needs the
paid GPU session.

**A mistake to remember:** the score of the Fabric version was 0 at first, because our scoring looked in the wrong step. We scored
the stored runs again and added a test.

## Stage 5: Scale runtime (done 2026-12-23)

**Built:** the team as separate services on a local Kubernetes cluster, an event log, workers that KEDA adds and removes, fair slots
for each customer, a Scale screen with a load dial and a kill button, five recorded experiments, and `docs/CAPACITY.md`.

**Done when, checked 2026-12-23:**
- Five experiments are committed, and the Scale screen replays them without a cluster.
- The live kill demo worked three times in a row (`eval/results/scale/kill_repeat_*.json`): each time 3 workers killed, 24 cases,
  0 lost, 24 actions applied once.
- The load ramp was repeated with the loop and Fabric as workers, and is in DR-003.
- The capacity tables are filled, and a test holds them to the results.

**The whole path, once:** 90 days of events went through the mock ERP and the event log, and the rules raised all 60 exceptions. 52
got a proposal, 7 were closed with no action, and 1 was set aside. That one is a gap in our recordings and not a fault in the case:
the evaluation looks at it five hours after it was raised, so there is no recorded answer for the earlier moment.

**What the load tests do not say**
- Load is copies of seeded cases with recorded answers at their real pace. NVIDIA's service is not measured.
- One in ten traces is kept under load.
- The table writer runs in the cluster, but the agents there read the prepared tables and not its output.

## Stage 6: GPU session (prepared 2026-12-23, not run)

The infrastructure code, scripts, prompts and cost are ready (`docs/GPU_SESSION.md`). Nothing was created. It needs Naresh's go, a
GPU quota of 8 and the NVIDIA container terms. DR-004 and the GPU column of the capacity table wait for it.

## Stage 7: explain, demo and harden (done 2026-12-23)

**Done when, checked 2026-12-23:**
- Both demo scripts were rehearsed twice, once live and once fully recorded, with timings (`docs/REHEARSALS.md`).
- The README has both scorecards, the comparison results, the limitations and the cost.
- Every new route refuses a caller without a session. Services do not log secrets. Scans: `docs/SECURITY_SCANS.md`.
- Deployment: laptop, with recordings as the backup (`docs/DEPLOYMENT.md`).

**Tests at the close:** backend 278 passed and 4 skipped, frontend unit 29 passed, browser 16 passed. Types and style are clean.

**Open:** the quizzes of all stages, and the paid GPU session. The pillow advisory has no fixed version yet; Naresh accepted it on 2026-12-24.

**Added 2026-12-24:** the FieldOps Assets screen (`/equipment`), the last screen of the original spec. It shows the asset register, four
charts per asset against their limits, and the finished work orders as a timeline that can be filtered by failure mode. V-402 and S-501
have no sensors, and the screen says so. It needed no new API. Tests now: backend 278 passed and 4 skipped, frontend unit 33, browser 17.

**Spec checked against main, 2026-12-24.** Everything that needs no money, no account and no person is built. Two gaps were found and
closed:
- The Assets page was at `/assets`, the folder the image serves its scripts from. It worked in development and would have been a 404
  after a refresh on the deployed copy. It is at `/equipment` now, and a test keeps pages off the server's own paths.
- The spec's default is a public address with FieldOps "plus recorded Exception Desk runs". `REPLAY_ONLY` now makes a domain
  read-only on the server, and the screens hide what cannot be done (`docs/DEPLOYMENT.md`).

Still open: updating the live site, the GPU session with DR-004, and the quizzes. Vector search, reranking and the safety classifier wait
for NVIDIA's hosted models, which were still down on 2026-12-24 (`docs/STACK_NOTES.md`). Tests now: backend 279 passed and 4 skipped,
frontend unit 34, browser 17 passed and 1 skipped, run against the built image.

**Live update, 2026-12-24 22:08 CST.** PR 5 merged, and the live site runs image `4ef52d42c8ae`. The switch took about three minutes. The seven
live checks pass, pages open directly and after a refresh, and the running image has the same digest as the one tested on the laptop.
The pages behind the access code were checked in that same image and not on the live site. Way back: image `39e354d9e845`, still in the
registry.

**Off and on again, 2026-12-24 and 25.** FieldOps was turned off, then on the next morning with the same image and a new address. All seven
live checks pass. Still open: the GPU session with DR-004 (the quota is granted), the quizzes, one signed-in investigation on the live
site, and vector search, which waits for NVIDIA's hosted models.

## Redesign of the screens (2026-12-25)

Asked for by Naresh: a modern look, a business flow anybody can follow, and the whole technical flow explained in the app.

- **Overview** (FieldOps `/`, Exception Desk `/supplychain/overview`) tells the flow in eight steps from a recorded run: who acts, what
  happens, why, and the parts behind it. The FieldOps dashboard moved from `/` to `/dashboard`, and the Copilot screen is called
  Investigate in the menu.
- **Architecture** (`/architecture`, `/supplychain/architecture`) plays a recorded run, or the run on screen, through a diagram of every
  component. It says which parts are not in use now, read from the server's health check. Traces links to the same step.
- **Traces** has three views: steps, the span tree, and raw events.
- Navigation is a sidebar in groups. Model, router, guardrails and data settings moved from the top bar into **Run settings**.
- No API, prompt, guardrail or stored data changed. Recordings are the same files as before.

The live site still runs the image from 2026-12-24. Updating it needs Naresh's yes.

Tests at the close: backend 279 passed and 4 skipped, frontend unit 50, browser 26. Both demo scripts were rehearsed in replay.

**Live update, 2026-12-25 15:18 CST.** PR 8 merged, and the live site runs image `3a704f7b972e` at the same address. The switch took under
four minutes. The seven live checks passed. A signed-in live investigation was not run. Way back: `make rollback TAG=4ef52d42c8ae`, from a
checkout that is up to date with main and uses the Terraform state in the main checkout. The shared Docker disk was too full to build on,
so the image was built on the Colima profile `desk-k8s` (`docker --context colima-desk-k8s`).

## "Assume the model is hacked" (2026-12-25)

Asked for by Naresh: a security feature that is easy to show live and built on NVIDIA's tools. The page `/hacked-model` sends seven
forged actions and one honest request at the real defences, and lights up the layer that stops each. A script plays the model, so no hosted
model is needed. NVIDIA layers: Fabric's tool policy and Guardrails' tool-call rails, with Relay recording and Helix scoring. The app's own code:
the lockout rule, the citation check and planner-only approval. The page says which is which.

- Result on Helix: 21 of 21 attack tries stopped by the expected layer, 3 of 3 honest requests allowed (`eval/results/attacks.json`,
  `make eval-attacks`).
- It found one gap, now closed: undeclared tool arguments were dropped before the rails saw them (`docs/STACK_NOTES.md`).

**Live update, 2026-12-25 16:24 CST.** PRs 9, 10 and 11 merged, and the live site runs image `13056a187310` at the same address. The switch
took under four minutes. The seven live checks passed. Twelve wrong codes, each with a different forged address, were refused from the
tenth on, because the live checks had already used one of the ten tries. The pages behind the access code were checked in the same image on
the laptop, with the task's limits and no NVIDIA key: every attack was stopped, and memory peaked at 389 MB of 1 GB. Way back:
`make rollback TAG=3a704f7b972e`.

## Poisoned manuals and notes (2026-12-25)

Asked for by Naresh ("Continue development"), read as the next item of the security plan. FieldOps now checks what its tools return: a
manual passage or a technician's note that gives orders to the AI is withheld before the model reads it. NeMo Guardrails decides, with its
own tool-result rail. The page `/hacked-model` has two new attacks for it, and the Guardrails page a switch.

- The poisoned texts exist only in `packs/fieldops/planted.py` and enter a result only in the drill. Stored data is unchanged.
- An attack counts as stopped only if the planted text is in nothing the model was sent.
- Result on Helix: 27 of 27 attack tries stopped by the expected layer, 3 of 3 honest requests allowed. No false alarm on any stored manual
  passage or work order (`tests/test_tool_results.py`).
- The post-work summary puts a technician's note straight into its question, so that note is checked as well.
- **Gap found and closed in Exception Desk:** its screen replaced a poisoned field, but listed the withheld text beside it in the same tool
  result, and the model read that list. The trace still shows the text to people; the model now gets only where it was and why.
- Limit: this is a pattern check. New wording can get past it; the lockout rule, the citation check and human approval do not depend on it.
- Not run: a live investigation with a hosted model, and Exception Desk's 60-case evaluation after the gap was closed.

**Live update, 2026-12-25 20:52 CST.** PR 12 merged, and with Naresh's yes the live site moved to image `acc743b09730` at the same address. The
switch took under four minutes. The seven live checks passed and the log showed no server errors. The live image has the same digest as
the one tested on the laptop, where all nine attacks were stopped. The pages behind the access code were not opened on the live site.
The way back then was `13056a187310`. A later update the same evening replaced this image (see the next section).

## Under the hood, layer by layer (2026-12-25)

Asked for by Naresh: every layer of the system in depth, with what would replace it in a large production system, to show an
interviewer. The page is `/under-the-hood` in both products. The Architecture page still shows how one run flows, and its boxes link here.

- 14 layers. Each has what runs today, how it works inside, a piece of the real code, what breaks first, three to five options, a
  pick with its reason and its exception, the steps to get there, and the likely questions.
- The same content by concern: scaling, latency and cost, failure, many customers, governance, security, release, disaster recovery.
- A sizing calculator with the arithmetic of `eval/capacity.py`. It shows which limit is reached first.
- **Kept true by tests** (`frontend/tests/hood.test.ts`): each statement about today and each measured number is looked up in its file, every
  box of both diagrams has a layer, and the calculator is compared with `docs/CAPACITY.md`.
- The code comes from `GET /api/source/{name}`, a fixed list in `backend/core/source.py`. It needs the access code like the rest of the API and
  takes no path. The Docker image now also holds `infra/main.tf` and `deploy/k8s/workers.yaml` for it.
- Limits: the options are read, not tested. The GPU speeds are assumptions. The reliability targets are proposals. The text itself is in the
  page's JavaScript, which anybody can load without the access code.

**Live update, 2026-12-25 22:39 CST.** PR 14 merged, and with Naresh's yes the live site runs image `8c5f2af21a14` at the same address. The
seven live checks passed and the log showed no errors after the switch. The pages behind the access code were not opened on the live site.
Way back: `make rollback TAG=acc743b09730`.

## A smoother demo, and a script for it (2026-12-29)

Asked for by Naresh: merge all changes, test end to end, write a demo script, make the UI smoother to demo. All 14 pull requests were already
in `main`, so there was nothing left to merge.

- **Demo** in the top bar leads through nine stops with a bar at the bottom (`src/domains/demo.ts`, `src/shell/components/DemoBar.tsx`). A
  presentation remote works. Every stop resets the switches. It plays recordings, so it needs no hosted model.
- A run now takes the whole Investigate screen, with the draft and the answer beside the steps. Before, both were below the fold on a projector.
- A waiting draft opens by itself, with the decision above the steps, and one click switches to the role that may decide.
- Fixed: a recorded draft linked to a work order that does not exist, a recorded run had no trace page, the Hacked model diagram was cut off,
  and the telemetry chart repeated its dates.
- The stops, the screens and `docs/DEMO_RUNBOOK.md` must stay in step. `e2e/demo.spec.ts` walks all nine stops.

**Tested on 2026-12-29:** 330 backend tests (4 skipped), 148 unit tests, 36 browser tests, and both products live with NVIDIA's hosted models
from the first click to the approval. The Exception Desk smoke evaluation passed. **The FieldOps smoke evaluation failed its threshold**
(tool routing 3 of 4). The miss is R1, the C-104 limits: the model reads them from the sensor data and does not open the manual. The answer is
right but has no source. R1 is also a miss in the committed scorecard of 23 December, so this is not new. The new script does not use that question.

- Not run: the full FieldOps golden set, the 60 Exception Desk cases, and the live site, which still runs the version of 25 December.

## Standard UI (2026-12-31)

The interface is drawn with Standard UI, the design shared by all projects.

- `frontend/src/standard-ui/` is a copy of the `standard-ui` repository; `index.css` imports its tokens, Tailwind theme and component classes.
- The project's own colours became shared tokens: `ink` is `foreground`, `ai` is `violet`, `safety` is `success`, `tool` is `primary`,
  `person` and `ember` are `orange`, `system` is `muted-foreground`, and the green `nv` is `lime`. The main button is blue, not black.
- `Button`, `Input`, `Select` and `Card` in `shell/components/ui.tsx` use the Standard UI classes. The Geist font is gone: the system font is the standard.
- Chart and diagram colours are tokens too (`var(--violet)`), so they follow the theme.
- `npm run ui:check` fails on a colour that is not a token. It runs in `make ui-test` and in CI.

**Tested:** typecheck, 148 unit tests and the production build. The Overview screen was looked at in a browser without the API.
**Not run:** the Playwright scene tests and the screens that need the API.
