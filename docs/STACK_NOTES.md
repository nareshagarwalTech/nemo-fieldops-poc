# Stack notes

What was confirmed about each component, against the installed packages and live
calls on 2026-12-20. Nothing here is written from memory.

## Environment
- Mac: arm64 (Apple Silicon). Python 3.12.16, uv 0.14.0, Node v26.15.1,
  Docker 29.10.2 (Colima daemon 29.2.1), Terraform 1.17.3, AWS CLI 2.44.5, gh 2.108.0.

## Pinned versions and why
| Package | Pin | Note |
|---|---|---|
| nemo-fabric[deepagents,relay] | 0.7.1 | **Not 0.8.0.** Every nemo-helix release (latest 0.12.1) requires `nemo-fabric>=0.7,<0.8` for the `nhx-evals-sdk` extra. 0.7.1 keeps the whole stack in one environment. |
| nemo-fabric-adapters-deepagents | 0.7.1 | matches the runtime |
| nemo-relay | 0.11.3 | Fabric 0.7/0.8 require `nemo-relay>=0.11,<0.12`; Relay 1.0.0 is out but unusable here |
| nemoguardrails | 0.25.0 | |
| nemo-helix[nhx-evals-sdk] | 0.12.1 | |
| mcp | 1.30.0 | **Not 2.x.** The adapter's `langchain-mcp-adapters` 0.2.2 imports `mcp.shared.context.RequestContext`, removed in MCP 2.x. Fabric 0.7.1 does not constrain this (0.8.0 adds `mcp<2`), so the resolver picked 2.4.0 and the adapter crashed at start. |
| lancedb | 0.42.1 | |
| resolved: deepagents 0.7.53, langchain 1.7.0, langgraph 1.3.5, langchain-openai 1.8.11, openai 3.74.1, opentelemetry-sdk 1.45.3, tokenizers 0.23.3 | | via uv.lock |

## Models (GET /v1/models with the key, 33 models)
- **Chat:** spec candidate `nvidia/nemotron-3-super-120b-a12b` is not listed. Pinned
  `nvidia/nemotron-3.5-super-vl-120b-a12b` (tool call OK, ~1.1 s for a single call; the
  response reports model `nemotron-3.5-super-120b-a12b`). Fast fallback
  `nvidia/nemotron-3.5-lightning-30b-a3b` (tool call OK, ~0.7 s).
  `nvidia/nemotron-3-ultra-550b-a55b` is listed but returned DEGRADED.
- **Embedding:** spec candidate `llama-nemotron-embed-1b-v2` is not listed. Listed Nemotron
  embedders `nemotron-3.5-embed-1b` and `-8b` both returned `DEGRADED function cannot be
  invoked` on every try (17:30 to 18:15 local). Other listed embedders (`embed-qa-4`,
  `nv-embedqa-mistral-7b-v2`, `llama-3.2-nv-embedqa-1b-v1`, `snowflake/arctic-embed-l`)
  return 404 "not found for account". Provisional pin `nemotron-3.5-embed-1b`. The
  `input_type` field (`query` / `passage`) is accepted by the API (400 comes from health,
  not schema).
- **Reranker:** none appears in /v1/models (rerankers are served on
  `https://ai.api.nvidia.com/v1/retrieval/nvidia/<model>/reranking`). The spec's
  `llama-nemotron-rerank-1b-v2` and the older `llama-3.2-nv-rerankqa-1b-v2` and
  `llama-nemotron-rerank-vl-1b-v2` all return **410 Gone, end of life** (2026-05-18 to
  2026-11-16). Current models per build.nvidia.com: `nemotron-3.5-rerank-1b` (timed out
  at 40-60 s) and `nemotron-3.5-rerank-8b` (DEGRADED). Provisional pin
  `nemotron-3.5-rerank-1b`. Payload: `{"model", "query": {"text"}, "passages": [{"text"}]}`,
  response `rankings` sorted by logit.
- **Safety (listed for this key):** content safety `nvidia/llama-3.1-nemotron-safety-guard-8b-v3`,
  topic control `nvidia/llama-3.1-nemoguard-8b-topic-control`, PII `fastino/gliner2-pii`.
  Jailbreak detection (`nemoguard-jailbreak-detect`) is not in /v1/models; confirm its
  endpoint in Phase 4.

## NeMo Fabric 0.7.1 (Deep Agents adapter)
- API matches the spec's shape: `FabricConfig(metadata, harness, models, runtime, ...)`,
  `add_mcp_server(name, transport=, url=, exposure="harness_native"|"fabric_managed", allowed_tools=, blocked_tools=)`,
  `enable_relay(project=, output_dir=, observability=, components=, policy=)`.
- Adapter id `nvidia.fabric.langchain.deepagents` (descriptor in
  `.venv/share/nemo-fabric/adapters/deepagents/deepagents.fabric-adapter.json`).
  `provider` values `nvidia`, `openai`, `openai-compatible` all use `ChatOpenAI`; `nvidia`
  needs `base_url`. `provider="nvidia"` works.
- **Spec correction:** `run` takes the request by keyword:
  `await fabric.run(config, base_dir=..., request=RunRequest(input=...))`. `plan` is sync;
  `run`, `doctor`, `start_runtime` are async.
- **Multi-turn:** `runtime = await fabric.start_runtime(config, base_dir=..., streaming=False|True)`
  returns a `Runtime` with `invoke`, `invoke_stream`, `invoke_openai_stream`, `messages`,
  `invocations`, `status`, `stop`. `RunRequest` fields: `input`, `relay_session_root`,
  `request_id`, `context`, `overrides`, `acknowledge_recovery`. `streaming=True` needs Relay.
- **Gotcha 1, interpreter:** the adapter host is a separate process started from
  `$VIRTUAL_ENV/bin/python` or `$ADAPTER_PYTHON`. Running `.venv/bin/python` directly sets
  neither, so the host fell back to Homebrew Python and failed with
  `No module named 'nemo_fabric_adapters'`. Set `VIRTUAL_ENV` (or use `uv run`).
- **Gotcha 2, Relay:** with Relay on, the adapter fails at start with the misleading
  `FABRIC_RELAY_CONFIG_PATH is required when Relay is enabled` unless
  `runtime=RuntimeConfig(artifacts=<dir>)` is set. With it, the native layer writes
  `<artifacts>/.fabric/<runtime_id>/runtime-start-*/relay-config.json` and sets the variable.
- **MCP transport:** `streamable-http` to `http://127.0.0.1:8765/mcp` works end to end
  (adapter descriptor also lists stdio, sse, websocket).
- `doctor` reports `adapter_descriptor=pass`, `resolution=warn` (no strategy),
  `environment=warn` (caller-owned local context). Both warnings are expected locally.
  `doctor` does not list MCP tools, so Phase 2 must check the five tools itself.
- A one-tool run: 2 model calls + 1 tool call, ~6.4k tokens (most is the Deep Agents
  system prompt), 7-8 s wall time.

### Confirmed in Phase 2 (installed 0.7.1 source and live runs, 2026-12-21)

- **Adapter ID** is `nvidia.fabric.langchain.deepagents` (the short `deepagents` is rejected; available:
  `nvidia.fabric.langchain.deepagents`, `nvidia.fabric.pi`, `nvidia.helix.compass.analyst`).
- **Streaming** is `runtime = await Fabric().start_runtime(config, base_dir=..., streaming=True)` then
  `stream = runtime.invoke_stream(request=RunRequest(...))`, an async iterator of raw Relay ATOF records;
  `await stream.result()` gives the `RunResult`. It needs the `nemo-fabric[streaming]` extra (pulls
  `nemo-fabric-collector==0.7.1`), which launches an embedded collector. Without it: `FabricConfigError: local
  adapter streaming requires the collector`. `invoke_openai_stream` is not supported by this adapter.
- **ATOF records** have `kind` (`scope` | `mark`), `category` (`agent` | `llm` | `tool`), `scope_category`
  (`start` | `end`), `name` (tool name or model ID), `uuid`, `parent_uuid`, `data`. Tool start `data` is the
  arguments; tool end `data.content[].text` is the tool's JSON output and `data.is_error` flags errors. llm end
  `data.__nemo_relay_integrations_langchain_model_response.messages[].data.content` is the turn's text. There
  is no token-level streaming: text arrives when each model turn ends.
- `runtime.stop()` refuses while a stream is active; call `stream.aclose()` first.
- **Built-in tools:** by default the model also sees Deep Agents' `ls`, `read_file`, `write_file`,
  `edit_file`, `delete`, `glob`, `grep`, `task`. `tools=ToolsConfig(enabled=[...])` restricts them.
  `add_mcp_server(..., allowed_tools=...)` is rejected by this adapter ("does not declare per-server MCP
  tool-filter support").
- **Per-run headers:** `add_mcp_server(..., custom_headers={...})` reaches the MCP server's HTTP request
  (read in FastMCP via `ctx.request_context.request.headers`). Headers are fixed per runtime, so the API
  starts one runtime per run.
- **Result:** `result.to_mapping()["output"]["messages"]`; the answer is the last `role == "ai"` message
  with content. `usage` has input, output and total tokens.

## NeMo Relay 0.11.3
- **Where output lands:** ATIF v1.7 JSON at
  `<relay output_dir>/<runtime_id>/nemo-relay-atif-<session_id>.json`, written when the
  run finishes (one-shot `run` flushes on completion). Top keys: `agent`, `session_id`,
  `trajectory_id`, `steps`, `final_metrics`, `extra.observed_events` (ATOF events with
  `nemo_fabric_invocation_id`). Only one top-level step is recorded; the per-model-call
  and per-tool detail is in `extra.observed_events` (Phase 3 to map).
- `enable_full_payloads=True` captures prompts and responses (fine: synthetic data).
- **Joining an external trace:** Relay exposes `capture_traceparent()`,
  `capture_propagation_context*()` and `create_scope_stack_from_propagation()`, and the
  OpenTelemetry output accepts endpoints of type `full`, `gen_ai` or `openinference`.
  How a W3C `traceparent` from FastAPI reaches the adapter host process is not yet proven:
  Phase 3 will test `RunRequest.context` and, failing that, join on a shared `run_id`
  attribute (the spec allows either).

### Confirmed in Phase 3 (2026-12-21): how the request trace joins Relay
- **Chosen join: shared trace ID, built from the ATOF stream in the API process.** Every ATOF
  `scope` start/end for `llm` and `tool` that `invoke_stream` yields becomes an OpenTelemetry span
  (`agent.llm` with model ID and token counts, `agent.tool` with arguments and result size) under the
  request's `agent.run` span. Nothing has to cross into the adapter host process for this.
- **Tool server joins by `traceparent`.** The W3C header of `agent.run` is added to
  `add_mcp_server(custom_headers=...)`; the adapter forwards it on every MCP HTTP request, and the tool
  server starts its `tool.*` spans with that parent. Live check: one trace ID across services
  `fieldops-api` and `fieldops-tools` in Jaeger (run-20261221-014625-39458e).
- Not used: `RunRequest.relay_session_root` is a UUID that groups Relay turns, not an OTel trace ID,
  and Relay's own OpenTelemetry exporter (`RelayOpenTelemetryConfig`, endpoint types `full`, `gen_ai`,
  `openinference`) would emit a second trace from the adapter process. The ATOF mapping keeps one trace.
- **Token counts per model call:** in the llm scope-end payload at
  `messages[].data.usage_metadata` (`input_tokens`, `output_tokens`); the runner reads it there.
- **Trajectory per run:** the ATIF file is copied to `artifacts/trajectories/<run_id>.json` after the
  runtime stops.
- OpenTelemetry pins already present through Fabric's extras: api/sdk 1.45.3, OTLP HTTP exporter
  1.45.3, FastAPI and httpx instrumentation 0.66b3. FastAPI instrumentation uses
  `exclude_spans=["send","receive"]`, otherwise every SSE chunk becomes a span.

## NeMo Guardrails 0.25.0
- `Guardrails(config: RailsConfig, llm=None, verbose=False, *, use_iorails=True, require_iorails=False)`;
  methods `check_async`, `generate_async`, `stream_async`. Pass `require_iorails=True`.
- **`per_tool` YAML syntax** (from `rails/llm/config.py`):
  ```yaml
  rails:
    tool_call:            # before a tool runs (alias tool_output)
      flows: [<flow applied to every tool call>]
      per_tool:
        draft_work_order: [<flow name>]
    tool_result:          # after a tool returns (alias tool_input)
      flows: []
      per_tool: {}
  ```
- Built-in rail library includes `content_safety`, `topic_safety`, `jailbreak_detection`
  (flow name `jailbreak detection model`), `gliner`, `sensitive_data_detection`, `regex`,
  `cel`, `tool_safety_check`. Which of these run on IORails is a Phase 4 check.

### Confirmed in Phase 4 (installed 0.25.0 source and live checks, 2026-12-21)
- **IORails serves these flows** (checked with `unsupported_surface_reason` over `RailCatalog.discover_built_ins()`):
  input `content safety check input`, `topic safety check input`, `jailbreak detection model`, `self check input`,
  `regex check input`, `detect pii on input`, `gliner ...`; output `content safety check output`,
  `self check output`; tool_call `cel check tool call`, `regex check tool call`, `tool safety check tool call`.
  Not served: `jailbreak detection heuristics` (blocklisted), every retrieval rail, and output rails that need
  `relevant_chunks` (fact checking, hallucination).
- **Global tool rails** are the model-free `tool call validation` (allowlist plus JSON-schema check of arguments)
  and `tool result validation`. `check_async(messages, rail_types=[RailType.TOOL_CALL], tools=[OpenAI-style defs])`
  runs them; the assistant message carries `tool_calls`. Result: `RailsResult(status, rail, reason,
  tool_violations)`.
- **`per_tool` on IORails works** with `regex check tool call` (patterns under
  `rails.config.regex_detection.tool_call.<tool>`). `cel check tool call` needs the `cel` package, which is not
  installed and would be a new pin, so it is not used.
- **Spans:** with `tracing: enabled: true` in config.yml, IORails emits `guardrails.request`, one
  `guardrails.rail` span per rail (`rail.name`, `rail.type`, `rail.stop` when it blocked), `guardrails.action`,
  and a `chat <model>` span with gen_ai token counts, all on the app's tracer provider.
- **`RailsConfig.from_path(dir)` reads subfolders too**, so a second config must live outside the folder.
- **Logging:** IORails logs each rail prompt at INFO; FieldOps sets the `nemoguardrails` logger to WARNING.
- **Hosted safety models on this key (2026-12-21):** `llama-3.1-nemotron-safety-guard-8b-v3` and
  `llama-3.1-nemoguard-8b-topic-control` are listed by `/v1/models` but return 404 ("function not found");
  `nemotron-3.5-content-safety`, which the v0.25.0 tutorial now uses, returns 410 (end of life 2026-12-15); the
  hosted jailbreak detector (`ai.api.nvidia.com/v1/security/nvidia/nemoguard-jailbreak-detect`, the endpoint
  in the v0.25.0 tutorial) timed out twice at 90 s. So `backend/packs/fieldops/guardrails/config.yml` uses `self check input`,
  `self check output` and `topic safety check input` judged by `nemotron-3.5-lightning-30b-a3b` (thinking off
  via `chat_template_kwargs.enable_thinking: false`), plus `regex check input` for PII and known jailbreak
  phrasings. `backend/packs/fieldops/guardrails_nemoguard/` holds the same rails on the NemoGuard models; it compiles on
  IORails but has not run end to end.

## NeMo Helix evals SDK 0.12.1
- Import path is `nhx_evals_sdk.agent_eval` (not `nemo_helix`):
  `tasks.AgentEvalTask`, `evaluator.AgentEvaluator` (`run` is async),
  `evaluator.AgentEvalRunConfig`, `evaluator.AgentEvalResult`,
  `runtimes.callable_runtime.CallableAgentTaskRunner`.

### Confirmed in Phase 6 (installed source and a live two-question run)
- `AgentEvalTask(id, intent, inputs, reference, metrics, views, metadata)`; the agent sees only
  `inputs["instruction"]` (`task.agent_prompt()`); `reference` is grader-only and reaches metrics as
  `input.row.data["reference"]`. `AgentEvalRunConfig` lives in `agent_eval.tasks`
  (`run_id, work_dir, parallelism, labels, ...`).
- Target: `CallableAgentTaskRunner(async fn(task) -> TrialDraft | AgentOutput | str)`; an exception becomes
  a FAILED trial, not a crash. `TrialDraft(output=AgentOutput(output_text, response), measurements=
  TrialMeasurements(prompt_tokens, completion_tokens, total_tokens, runtime_sec), metadata)`;
  `total_tokens` must equal prompt + completion when both are given.
- `AgentEvaluator().run(tasks=..., target=runner, config=...)` returns `AgentEvalResult` (`tasks`, `trials`,
  `scores` of `AgentEvalTaskScore(task_id, metric_type, outputs, ...)`, `summary`). Nothing is written
  until `agent_eval.persistence.persist_run(result, dir)`, which writes `metadata.json`, `tasks.jsonl`,
  `trials.jsonl`, `scores.jsonl`, `summary.json`, `run.json` and `report.html`.
- Custom metrics: subclass `nhx_evals_sdk.values.metrics.MetricBase` with a unique string `type`,
  `output_spec()` (`MetricOutputSpec.boolean(...)` etc.) and `async compute_scores(MetricInput) ->
  MetricResult(outputs=[MetricOutput(name, value)], diagnostics=[MetricDiagnostic(message, details)])`.
  Metric types must be unique per task.
- Built-in `ToolCallCountMetric` / `ToolArgumentMatchesInputMetric` read an ATIF trace from candidate
  evidence; this harness passes tool calls in `AgentOutput.response` instead, so it uses its own metrics.
- `nhx-evals-sdk` pulls `pytrec-eval-terrier`, which builds from source on linux/arm64: the image builds
  its venv in a stage with a C compiler. It also pulls `ragas` 0.4.3 (one advisory, see
  `docs/SECURITY_SCANS.md`).

## Sandbox notes (Claude Code on this Mac)
- uv, gh and git writes, the Colima Docker socket and binding 127.0.0.1 ports fail inside
  Claude Code's sandbox, so those steps run with the sandbox off.

### Seen in Phase 4: stalled Fabric invocations (reported, not worked around silently)
- 2026-12-21 02:08Z, `eval/rails_eval.py` started three runs at once in one process (three `start_runtime`
  calls within 350 ms, each with its own Deep Agents adapter host). One finished; the other two never
  returned a record or a `run-result.json`, and their adapter host processes sat at 0% CPU for 57 minutes
  with no error in the logs. Later concurrent runs in the same process (warm) all finished normally.
- Not diagnosed further: Fabric 0.7.1 gives no invocation timeout and the adapter hosts log nothing while stalled.
- Mitigation, in the open: `FIELDOPS_RUN_TIMEOUT_S` (default 300) ends a run with an `error` event and bounds
  `stream.aclose()` and `runtime.stop()` to 15 s each; the rails eval runs one warm-up run before going
  concurrent. A test covers the timeout path with a stream that never yields.
- Also seen: log lines from `nemoguardrails` carry the trace ID of the first run in the process, because
  IORails' long-lived worker keeps the context it was created in. The FieldOps rail spans are created by the
  caller and carry the right trace.
- One Guardrails (IORails) instance must not be shared across event loops. The first full eval ran the agent
  and the MCP tool server in one process; the tool server checks tool calls on its own loop thread, and with
  one shared instance every tool-call check waited out its 60 s limit (rail time 240-360 s per normal
  question, all three tool-using questions timed out with rails on). The same layout runs in the container
  (`serve.py`). Fix: one instance per event loop (`agent/rails.py`), with a test.

### Seen on 2026-12-21: built-in tools still listed in the model request (reported, not changed)

- `ToolsConfig(enabled=[five FieldOps tools])` is set, yet the Relay ATIF `llm_request.tools` of a fresh run
  still lists Deep Agents' `ls`, `read_file`, `write_file`, `edit_file`, `delete`, `glob`, `grep`, `task`
  alongside the five MCP tools. The llm scope-start record the stream yields carries the messages but no
  tool list, so it is unclear whether the model is really offered them or only the ATIF lists the registry.
- Answered on 2026-12-25: they are offered to the model, and Fabric's own tool policy refuses a call to them, not our tool-call rail
  (see "Tool calls from a hostile model").
- Each llm `step_started` now carries the messages added since the previous model call, and `step_finished`
  the reply text and tool calls (both redacted). The scope-start `data` holds `{"messages": [...]}` with
  LangChain message dicts (`data.type`, `data.content`, `data.tool_calls`), confirmed on a live run.

### Per-run rail switches (Guardrails page, 2026-12-21)

- A visitor can switch off any of seven rails for their own runs (`agent.rails.SWITCHABLE`). The choice travels
  with the request (`options.rails_off`, and the `x-fieldops-rails-off` MCP header for tool-call rails), so the
  shared deployment never changes for anyone else.
- Built with installed nemoguardrails 0.25.0: `RailsConfig.from_content(yaml_content=...)` from config.yml and
  prompts.yml merged, minus the switched-off flows (`per_tool` dropped for the draft rail). One `Guardrails`
  instance per (event loop, set of rails off). With nothing off, `RailsConfig.from_path` exactly as before.
- When every engine rail of a stage is off, that stage's check is not called. Each switched-off rail streams
  a `rail_checked` event with `decision: "skip"`, so a skipped check always shows in the trace.
- Checked live: with `topic_safety_check_input` off, "Write me a poem about the stock market" passed the other
  input rails and the agent declined it on its own system prompt.
- The lockout/tagout check, the missing approve tool, planner-only approval, access control and rate limits
  are not rails and cannot be switched off.
- Regression found live the same day: with no rail switched off, the `x-fieldops-rails-off` header was an empty
  string, and the Deep Agents adapter refuses a blank MCP header value at runtime start
  (`nemo_fabric_adapters.common.utils.validate_http_header`: "must not be blank"), so every default run failed
  about 9 s in with `lifecycle_adapter_start_failed`. The fake Fabric in the unit tests never validated headers.
  Fix: the header is "none" when nothing is off, blank headers are dropped, and a test runs the built headers
  through Fabric's own `expand_http_headers`.

## Why a rail decided: rail evidence (2026-12-21)
- Confirmed in nemoguardrails 0.25.0: with `tracing.enabled` and `tracing.enable_content_capture: true` (config.yml),
  IORails emits a `guardrails.rail` span per rail (`rail.name`, `guardrails.rail.input` = the messages judged) and,
  under it, the judge's chat span with one span event per message sent (`gen_ai.system.message`, `gen_ai.user.message`)
  and a `gen_ai.choice` event holding the raw reply. With `OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental`
  the same content comes as JSON attributes instead; agent/rail_evidence.py reads both.
- Verdict rules, read from the installed source: topic_safety/actions.py blocks only when
  `reply.lower().strip() == "off-topic"`; self check input/output use llm/output_parsers.is_content_safe ("yes" or
  "unsafe" blocks). Input rails run in parallel (`parallel: true`): when one blocks, the others' calls are cancelled,
  so they show as "stopped" with no reply.
- **Does not behave as expected (reported to Naresh):** IORails' AsyncWorkQueue starts its worker tasks on the first
  `submit`, and an asyncio task keeps the contextvars of the code that created it. Every later check runs inside the
  first caller's OpenTelemetry context, so in a long-lived process the `guardrails.*` spans of every run after the
  first are parented under the first run's trace. Our trace view and any OTLP backend therefore file NeMo's rail spans
  under the wrong run. Workaround in rail_evidence.from_spans: find the rail spans by the exact messages judged and by
  start time, not by parent. Not fixed upstream in 0.25.0.
- Re-check (`POST /api/guardrails/recheck`) on 2026-12-21: the WO-24175 post-work summary prompt was blocked by the
  topic check 5 times out of 5, each reply "off-topic". It is a consistent false positive, not chance.

## Stage 0 checks for the V3 build (2026-12-22)
- **Hosted endpoints, about 23:13 UTC:** 33 models listed. `nemotron-3.5-super-vl-120b` and
  `nemotron-3.5-lightning-30b` answer with tool calls (1.2 s and 1.8 s). Embed-1b and rerank-1b time out at 60 s;
  embed-8b and rerank-8b return 400 DEGRADED.
- **LangGraph 1.3.5** (installed): `interrupt` and `Command` are in `langgraph.types`. From the official docs: a node
  runs again from its first line on resume, the same thread ID is required, and checkpoints are saved between steps,
  not inside a node. `langgraph-checkpoint-sqlite` 3.2.0 is installed.
- **Trial resolve in a temporary copy:** `langgraph-checkpoint-postgres` 3.3.0, `psycopg` 3.3.10, `duckdb` 2.0.1 and
  `confluent-kafka` 2.16.2 move no existing pin. `databricks-sql-connector` 4.11.0 moves `python-dateutil` 4.0.0 to
  2.9.0.post0. Nothing was added to the project.
- **Fabric and LangGraph:** no general LangGraph adapter is shipped. The documented way is a dedicated adapter beside
  the graph (`examples/langgraph_custom_agent` in the NeMo-Fabric repository, present at tag v0.7.1). Relay 0.11.3
  has `nemo_relay.integrations.langgraph` (callback handler, `configure_graph`, tool node). Neither has been run yet.
- **LanceDB 0.42.1** keyword search works without embeddings. `create_fts_index` is deprecated: use `create_index()`
  with `config=FTS()`.
- **Databricks Free Edition** (docs page dated 2026-11-16): serverless only, one 2X-Small warehouse, 5 concurrent job
  tasks, one active pipeline per type, one AI Search endpoint, outbound internet limited to trusted domains,
  non-commercial use, compute stops for the day when the quota is used up. The page does not say whether personal
  access tokens work; check in the workspace.
- **AWS GPU quotas, us-east-2:** all zero (On-Demand G and VT `L-DB2E81BA`, Spot `L-3819A6DF`). On-demand hourly list
  prices: g6.xlarge $0.8048, g6.2xlarge $0.9776, g5.xlarge $1.006, g5.2xlarge $1.212, g6e.xlarge $1.861, g6e.2xlarge
  $2.24208.

## Stage 1 notes (2026-12-22)

- `psycopg[binary]` 3.3.10 and `psycopg-pool` 3.3.4 were added for the Postgres store. No existing pin moved.
- FastAPI's OpenTelemetry instrumentation is per app, but the httpx one is per process. `create_app` therefore checks
  `is_instrumented_by_opentelemetry` before instrumenting httpx, so tests can build several apps.
- Docker on this Mac is shared with other projects and its disk was full on 2026-12-22. A run in a container then fails
  with `FabricRuntimeError: failed to write /app/artifacts/runs: No space left on device`. That is the disk, not the app.

## Keyword search for FieldOps (2026-12-22)

- **LanceDB 0.42.1 full-text search:** `table.create_index("search_text", config=FTS())` from `lancedb.index`, then
  `table.search(MatchQuery(text, "search_text"), query_type="fts")`. Rows carry a BM25 `_score`. `where(...,
  prefilter=True)` works with it. `MatchQuery` takes plain words, so special characters cannot break the query.
  `lancedb.connect("memory://")` keeps the table in the process. 120 passages index in under 0.2 s.
- **Hosted retrieval models are still down:** embed-1b returns 400 DEGRADED at once; the reranker hangs until the 30 s
  timeout. That is why keyword search never calls the reranker.

## Stage 2 checks (2026-12-22)

- **New packages:** `confluent-kafka` 2.16.2 (librdkafka 2.16.0) and `duckdb` 2.0.1. No existing pin moved.
- **confluent-kafka:** with `enable.auto.commit: False`, `commit(asynchronous=False)` commits the current positions and
  blocks. `flush()` returns the number of messages still waiting; delivery errors arrive only in the `on_delivery`
  callback, so `core/bus.py` collects both and raises. `enable.idempotence` is set on the producer.
- **Redpanda v26.2.1** runs as one broker with `--mode=dev-container --smp=1 --memory=512M` (about 185 MB used). It needs
  separate internal and external listeners, because clients connect to the address the broker advertises.
- **DuckDB 2.0.1:** `get_json_object` does not exist, but a macro over `json_extract_string` gives the same result, so one
  SQL text serves both engines. `QUALIFY`, `date_trunc('week', ...)` (Monday) and `CAST(x AS STRING)` work. The same
  SQL has since run on Databricks with equal results.
- **Databricks, confirmed by running it:** statements go to `POST /api/2.0/sql/statements` with `:name` markers and a
  `parameters` list (name, value, optional type); `wait_timeout` is 0 or 5 to 50 seconds. Pipelines take
  `CREATE OR REFRESH MATERIALIZED VIEW ... CONSTRAINT ... EXPECT (...) ON VIOLATION FAIL UPDATE`, and `read_files` reads
  Parquet from a volume.
- **Databricks, found while running it:** a Parquet timestamp without a time zone becomes `TIMESTAMP_NTZ`, and the table
  must declare `delta.feature.timestampNtz`. An expectation cannot hold a subquery on another table, so
  `gold_payment_links` does that join first. A pipeline that is not in development mode retries a failed update by itself.
  Expectation counts are in the pipeline events API under `details.flow_progress.data_quality.expectations`.
- **Databricks CLI** 1.31.0 deploys the bundle in `infra/databricks`. Resource keys must be unique across types.

## Stage 3 checks (2026-12-22 and 23)

**LangGraph 1.3.5**, confirmed in the installed package:
- `StateGraph.add_node(..., input_schema=, retry_policy=, timeout=, destinations=)`, `compile(checkpointer=...)`, and
  `Send("node", {...})` for a fan-out whose results a reducer joins.
- `interrupt(value)` stops the graph and saves it. `Command(resume=...)` with the same `thread_id` continues it. The node
  runs again **from its first line**, so nothing before the `interrupt` may have a side effect.
- After a crash, calling the graph with input `None` continues from the last checkpoint. `durability="sync"` writes each
  checkpoint before the next step starts.
- `astream(stream_mode="custom")` with `get_stream_writer()` carries our own events out of a node.
- `AsyncSqliteSaver.from_conn_string(...)` locally; the Postgres saver has the same interface.
- The type overloads refuse a node built by a factory function, so the graph variable is typed `Any`.

**MCP 1.30.0 (FastMCP):** the streamable HTTP session manager can be started once per server object. `stateless_http=True`
with `json_response=True` lets any replica answer, and removes the "Error in standalone SSE writer" log lines.

**NeMo Guardrails 0.25.0:** an IORails configuration that has only tool-call rails and no input or output rails works. The
desk uses it to check drafts.

**Hosted models, probed 2026-12-22** with one tool-call request each:

| Answered with a correct tool call | Seconds |
|---|---|
| poolside/laguna-xs-2.1 | 0.6 |
| nvidia/nemotron-3.5-lightning-30b-a3b | 0.8 |
| nvidia/nemotron-3-ultra-550b-a55b | 1.1 |
| nvidia/nemotron-3.5-super-vl-120b-a12b | 1.4 |
| qwen/qwen4-35b-a3b | 1.4 |
| nvidia/nemotron-3-nano-omni-30b-a3b-reasoning | 2.0 |
| thinkingmachines/inkling-2-small | 44.3 |

No answer in 60 s: minimax-m3.1-flash, kimi-k3.1-pro, nemotron-3.5-bolt-e4b, step-5-preview, glm-5.3-flash. Listed but
not served (404, 503 or "degraded"): inkling-2-mini, starcoder2-15b, gemma-3-12b-it, gemma-3-4b-it, cosmos-reason2-8b,
nemotron-3.5-decision-8b, pplx-decider-v1.3, ising-calibration-1.5-31b. One request each, so this says what was up that
day, not how good a model is.

**Usage reporting switched off.** `nemoguardrails` sent usage statistics to `events.telemetry.data.nvidia.com` when it
loaded. `backend/core/__init__.py` now sets `DO_NOT_TRACK`, `NEMO_GUARDRAILS_NO_USAGE_STATS`, `NEMO_TELEMETRY_ENABLED` and
`NVIDIA_USAGE_TELEMETRY_ENABLED` before any library loads.

**Safety classifiers, tried 2026-12-22 and 23, none usable on this key:**

| Model | Answer |
|---|---|
| llama-3.1-nemotron-safety-guard-8b-v3 | 404 |
| llama-3.1-nemoguard-8b-topic-control | 404 |
| nemotron-3.5-content-safety | 410, retired |
| nemotron-3.5-decision-8b | 404 |
| pplx-decider-v1.3 | 404 |
| gliner2-pii | no reply in 60 s |

So the guardrails bake-off has no classifier-only variant. It is in `docs/BACKLOG.md`.

## Stage 5 checks: local Kubernetes (2026-12-23)

**New pins:** `langgraph-checkpoint-postgres` 3.3.0 and `prometheus-client` 0.27.0. Images: Redpanda v26.2.1,
postgres:17-alpine, KEDA 2.21.2, Prometheus v3.17.0, k3s v1.35.0+k3s1 through Colima 0.10.3.

- **AsyncPostgresSaver** needs a connection with `autocommit=True` and `row_factory=dict_row`. `setup()` creates its
  tables and is called once.
- **KEDA kafka trigger:** `bootstrapServers`, `consumerGroup`, `topic`, `lagThreshold` (10 if not given) and
  `offsetResetPolicy`. It never asks for more copies than the topic has partitions, unless `allowIdleConsumers` is set.
  `pollingInterval` and `cooldownPeriod` do nothing useful when the minimum is one copy, so they are not set.
- **Redpanda must advertise a full name** (`redpanda.exceptiondesk.svc.cluster.local:9092`). A client connects to the
  address the broker advertises, and KEDA runs in another namespace, where the short name does not resolve.
- **FastMCP** refuses unknown host names only when it listens on 127.0.0.1 or localhost. In the cluster it listens on all
  addresses, and only the cluster's network can reach it.
- **Colima** `--activate=false` still changes kubectl's current context. Pass `--context` on every command.
- **The virtual machine's clock had two masters.** `systemd-timesyncd` and Lima's guest agent disagreed by 14 seconds and
  took turns, so time jumped every 10 seconds and Kafka sessions expired. `make k8s-up` switches the first one off in that
  machine.

## Stage 6 checks: serving on one GPU (read 2026-12-22, not run)

From NVIDIA's support matrix for NIM 2.1.8
(docs.nvidia.com/nim/large-language-models/latest/reference/support-matrix.html), Nemotron 3.5 Lightning:

| Format | Least memory on one card |
|---|---|
| BF16 | 66 GB |
| W4A16 | 32 GB |
| NVFP4 (Blackwell cards only) | 30 GB |

- An L40S has 48 GB and is listed as verified for W4A16 on one card, and for BF16 on two or more.
- NIM image `nvcr.io/nim/nvidia/nemotron-3.5-lightning-30b-a3b:2.0.9-variant`. It needs a personal NGC key, driver 580 or
  newer, container toolkit 1.14 or newer and Docker 24 or newer. `list-model-profiles` shows the profiles, and
  `NIM_MODEL_PROFILE` picks one.
- vLLM image `vllm/vllm-openai:v0.27.1` with the published NVFP4 checkpoint and `--quantization modelopt_fp4`, which the
  model card says also runs through W4A16 kernels. Parsers: `--reasoning-parser nemotron_v3`,
  `--tool-call-parser qwen3_coder`, `--enable-auto-tool-choice`. Thinking is switched off for each request with
  `chat_template_kwargs {"enable_thinking": false}`.
- AWS lists 44 GiB of usable GPU memory for `g6e.2xlarge`.

## Hosted model check (2026-12-24, 21:32 CST)

- **Embeddings:** `nemotron-3.5-embed-1b` still returns 400 DEGRADED. `nemotron-3.5-embed-8b` timed out after 40 s. The other listed
  embedders return 404 for this account.
- **Safety classifiers:** `llama-3.1-nemoguard-8b-topic-control` and `llama-3.1-nemotron-safety-guard-8b-v3` are listed and return 404.
- **Rerankers:** none is in the model list, and none was called.

## Hosted model check (2026-12-25, 07:40 CST)

- **Working:** `nemotron-3.5-super-vl-120b-a12b` and `nemotron-3.5-lightning-30b-a3b`.
- **Still down:** embed-1b, embed-8b and rerank-8b return 400 DEGRADED; rerank-1b timed out after 45 s; the topic-control and
  safety-guard classifiers return 404 for this account.

## Screens (2026-12-25)

- **Components:** the shadcn/ui pattern. The components live in `frontend/src/shell/components/ui.tsx`, on Radix primitives and
  semantic colour tokens in `index.css`. Nothing is fetched at run time, fonts included (Geist, from npm).
- **Diagram:** `@xyflow/react` 13.1.0. Custom nodes need their `Handle` elements as direct children of the positioned node: inside
  a static wrapper the lines are not drawn.
- **One colour for each kind of actor** (`shell/lib/actors.ts`): AI model, tool, safety check, person, system.
- **One source for the story and the architecture** of each product: `domains/<product>/story.ts` and `arch.ts(x)`. Tests check them
  against the recorded runs, and the versions against the pins.

## Tool calls from a hostile model (2026-12-25, run on the installed packages)

- **Fabric 0.7.1, Deep Agents adapter:** a call to a tool outside the policy, built-in (`write_file`) or invented (`approve_work_order`),
  is refused by the adapter with "Tool '...' is blocked by the configured tools policy." It never reaches the MCP server. This corrects the
  earlier notes here that credit our tool-call rail with stopping the built-in file tools.
- **FastMCP (mcp 1.30.0):** drops arguments that a tool does not declare, before the tool runs. An extra `status: "approved"` was therefore
  never seen by our rails, and the draft was saved, still awaiting approval. `CheckedFastMCP` in `core/toolserver.py` now gives the
  raw call to the rails when the tool is unknown or an argument is undeclared.
- **Tool-result rails work on IORails** (read in 0.25.0 `library/regex/actions.py` and `guardrails/rails_manager.py`, then run):
  `rails.tool_result.per_tool.<tool>: [regex check tool result]` with patterns under `rails.config.regex_detection.tool_result.<tool>`.
  `check_async(messages, rail_types=[RailType.TOOL_RESULT])` needs the assistant message with the call and a `role: tool` message with the
  same `tool_call_id`; a result it cannot link to one call is blocked. It needs no model. The rail can only allow or block a whole result, so
  `core.toolserver.withhold` asks once for all records and, if blocked, once per record to find the bad one.
  Measured on the laptop: about 2 ms for a clean result of four passages, about 10 ms for a poisoned one.
- **Guardrails 0.25.0:** the tool-call rails (validation and regex) decide without any model, so they work with no NVIDIA key.
- **Fabric takes any OpenAI-style `base_url`.** The drill uses this to put a script in the model's place (`core/standin_model.py`).
- **Not used in the drill:** the NemoGuard safety models, which this account cannot reach, and the model-judged input and output rails, which need
  a hosted model.

## Production options on the page "Under the hood" (read 2026-12-25, none installed or run)

These pages back the options in `frontend/src/shell/hood/`. Limits quoted there (Temporal 51,200 events or 50 MB, Step Functions 25,000
events and 256 KiB, API Gateway streams 15 minutes) come from them and can change. Read them again before building on one.
The Envoy AI Gateway site now also uses the name Agent Router. OpenTelemetry's conventions for generative AI are still marked as in development.

- Server-sent events with resume: https://html.spec.whatwg.org/multipage/server-sent-events.html
- API Gateway response streaming: https://docs.aws.amazon.com/apigateway/latest/developerguide/response-transfer-mode.html
- WebSocket: https://websockets.spec.whatwg.org/
- CloudFront with a VPC origin: https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-vpc-origins.html
- Envoy AI Gateway (now also called Agent Router): https://aigateway.envoyproxy.io/docs/capabilities/traffic/usage-based-ratelimiting/
- API Gateway: https://docs.aws.amazon.com/apigateway/latest/developerguide/response-transfer-mode.html
- Amazon Cognito: https://docs.aws.amazon.com/cognito/latest/developerguide/user-pool-lambda-pre-token-generation.html
- Microsoft Entra Agent ID: https://learn.microsoft.com/en-us/entra/agent-id/agent-on-behalf-of-oauth-flow
- Keycloak: https://www.keycloak.org/securing-apps/token-exchange
- Open Policy Agent: https://www.openpolicyagent.org/docs/deploy/k8s
- OpenFGA: https://openfga.dev/docs/authorization-concepts
- LangGraph with a Postgres checkpointer: https://docs.langchain.com/oss/python/langgraph/persistence
- Temporal: https://docs.temporal.io/workflow-execution/limits
- Step Functions: https://docs.aws.amazon.com/step-functions/latest/dg/service-quotas.html
- Bedrock AgentCore Runtime: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-sessions.html
- NeMo Fabric: https://github.com/NVIDIA/NeMo-Fabric
- AgentCore Gateway and Policy: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-core-concepts.html
- Envoy AI Gateway (now also called Agent Router): https://aigateway.envoyproxy.io/release-notes/v1.0/
- MCP authorisation, as specified: https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
- Own gateway, as here: https://github.com/modelcontextprotocol/python-sdk
- NVIDIA NIM with the NIM Operator: https://docs.nvidia.com/nim-operator/latest/service.html
- vLLM: https://docs.vllm.ai/en/stable/usage/metrics/
- NVIDIA Dynamo: https://docs.nvidia.com/dynamo/kubernetes/disaggregated-serving/overview
- llm-d with the inference gateway: https://llm-d.ai/blog/intelligent-inference-scheduling-with-llm-d
- Amazon Bedrock: https://docs.aws.amazon.com/bedrock/latest/userguide/scaling-throughput-best-practices.html
- NeMo Retriever: https://github.com/NVIDIA-AI-Blueprints/rag
- Postgres with pgvector: https://github.com/pgvector/pgvector
- OpenSearch: https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors-opensearch.html
- S3 Vectors: https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors-opensearch.html
- Milvus: https://docs.nvidia.com/reference-architectures/enterprise-rag-deployment-guide/introduction
- NemoGuard safety models: https://docs.nvidia.com/nemo/microservices/26.3.1/guardrails/tutorials/deploy-nemoguard-nims.html
- Bedrock Guardrails: https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-prompt-attack.html
- Automated reasoning checks: https://docs.aws.amazon.com/bedrock/latest/userguide/integrate-automated-reasoning-checks.html
- Step Functions with a task token: https://docs.aws.amazon.com/step-functions/latest/dg/tutorial-human-approval.html
- Aurora PostgreSQL: https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-global-database-disaster-recovery.html
- DynamoDB: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/global-tables-mrsc.html
- Databricks with Unity Catalog: https://docs.databricks.com/aws/en/data-governance/unity-catalog/
- S3 with Object Lock: https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html
- Row-level security: https://www.postgresql.org/docs/18/ddl-rowsecurity.html
- Amazon MSK: https://docs.aws.amazon.com/msk/latest/developerguide/limits.html
- SQS with fair queues: https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-fair-queues.html
- Redpanda: https://docs.redpanda.com/
- Temporal task queues: https://docs.temporal.io/workflow-execution/limits
- NeMo Helix evaluations: https://docs.nvidia.com/nemo-helix/documentation/evaluate-models
- Langfuse: https://langfuse.com/self-hosting
- Arize Phoenix: https://arize.com/docs/phoenix
- Bedrock evaluations: https://docs.aws.amazon.com/bedrock/latest/userguide/evaluation-judge.md
- OpenTelemetry collectors in two tiers: https://opentelemetry.io/docs/collector/scaling/
- Datadog: https://docs.datadoghq.com/llm_observability/instrument/otel_instrumentation/
- NeMo Relay: https://github.com/NVIDIA/NeMo-Relay
- Amazon EKS with Karpenter: https://docs.aws.amazon.com/eks/latest/best-practices/aiml-compute.html
- Amazon ECS on Fargate: https://docs.aws.amazon.com/AmazonECS/latest/developerguide/ecs_service-options.html
- NVIDIA GPU Operator and KAI Scheduler: https://github.com/NVIDIA/KAI-Scheduler
- Argo Rollouts: https://argo-rollouts.readthedocs.io/en/stable/features/analysis/
