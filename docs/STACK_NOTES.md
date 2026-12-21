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

## NeMo Helix evals SDK 0.12.1
- Import path is `nhx_evals_sdk.agent_eval` (not `nemo_helix`):
  `tasks.AgentEvalTask`, `evaluator.AgentEvaluator` (`run` is async),
  `evaluator.AgentEvalRunConfig`, `evaluator.AgentEvalResult`,
  `runtimes.callable_runtime.CallableAgentTaskRunner`. Not run yet (Phase 6).

## Sandbox notes (Claude Code on this Mac)
- uv, gh and git writes, the Colima Docker socket and binding 127.0.0.1 ports fail inside
  Claude Code's sandbox, so those steps run with the sandbox off.
