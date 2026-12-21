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
