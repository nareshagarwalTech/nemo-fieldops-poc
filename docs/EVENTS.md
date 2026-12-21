# FieldOps event schema

Generated from `backend/app/events.py` by `make events`. Do not edit by hand.

Streaming endpoints (`POST /api/ask`, `/api/alerts/{id}/investigate`, `/api/work-orders/{id}/brief`, `/summary`) send server-sent events. Each SSE message has `event: <type>`, `id: <run_id>:<seq>` and a JSON `data` payload below. A run ends with exactly one of `final_answer`, `blocked` or `error`.

## `run_started`

First event of every run.

| field | type | notes |
|---|---|---|
| `run_id` | `string` | ID of the run; every event of one run shares it. |
| `trace_id` | `string \| null` | OpenTelemetry trace ID (32 hex chars) shared by the API, agent and tool spans. |
| `ts` | `number` | Unix time in seconds when the server emitted the event. |
| `type` | `"run_started"` |  |
| `question` | `string` |  |
| `options` | `Record<string, unknown>` | rerank, guardrails, model, endpoint as used for this run. |

## `step_started`

A model turn or a tool call began.

| field | type | notes |
|---|---|---|
| `run_id` | `string` | ID of the run; every event of one run shares it. |
| `trace_id` | `string \| null` | OpenTelemetry trace ID (32 hex chars) shared by the API, agent and tool spans. |
| `ts` | `number` | Unix time in seconds when the server emitted the event. |
| `type` | `"step_started"` |  |
| `step_id` | `string` |  |
| `kind` | `"llm" \| "tool"` |  |
| `name` | `string` | Tool name, or the model ID for llm steps. |
| `input` | `Record<string, unknown> \| null` | Tool arguments; null for llm steps. |
| `span_id` | `string \| null` | OpenTelemetry span ID of this step (16 hex chars). |

## `step_finished`

A model turn or tool call ended. Tool steps carry the tool's JSON output.

| field | type | notes |
|---|---|---|
| `run_id` | `string` | ID of the run; every event of one run shares it. |
| `trace_id` | `string \| null` | OpenTelemetry trace ID (32 hex chars) shared by the API, agent and tool spans. |
| `ts` | `number` | Unix time in seconds when the server emitted the event. |
| `type` | `"step_finished"` |  |
| `step_id` | `string` |  |
| `kind` | `"llm" \| "tool"` |  |
| `name` | `string` |  |
| `duration_ms` | `number \| null` |  |
| `is_error` | `boolean` |  |
| `output` | `unknown` | Tool result (tool steps only). |
| `tokens` | `Record<string, unknown> \| null` | input, output, total tokens (llm steps). |
| `span_id` | `string \| null` | Same span ID as the matching step_started. |

## `token`

Text from one model turn. The Deep Agents adapter does not stream tokens, so this arrives per turn.

| field | type | notes |
|---|---|---|
| `run_id` | `string` | ID of the run; every event of one run shares it. |
| `trace_id` | `string \| null` | OpenTelemetry trace ID (32 hex chars) shared by the API, agent and tool spans. |
| `ts` | `number` | Unix time in seconds when the server emitted the event. |
| `type` | `"token"` |  |
| `text` | `string` |  |

## `final_answer`

Last event of a successful run.

| field | type | notes |
|---|---|---|
| `run_id` | `string` | ID of the run; every event of one run shares it. |
| `trace_id` | `string \| null` | OpenTelemetry trace ID (32 hex chars) shared by the API, agent and tool spans. |
| `ts` | `number` | Unix time in seconds when the server emitted the event. |
| `type` | `"final_answer"` |  |
| `text` | `string` |  |
| `status` | `string` |  |
| `citations` | `string[]` | Chunk IDs cited in the answer, e.g. MAN-CX400-VIB#s4. |
| `tools_called` | `string[]` |  |
| `work_order` | `Record<string, unknown> \| null` | Result of the last draft_work_order call, if any. |
| `work_order_ids` | `string[]` |  |
| `usage` | `Record<string, unknown> \| null` |  |
| `duration_ms` | `number` |  |

## `blocked`

A guardrail stopped the run (Phase 4). Last event of a blocked run.

| field | type | notes |
|---|---|---|
| `run_id` | `string` | ID of the run; every event of one run shares it. |
| `trace_id` | `string \| null` | OpenTelemetry trace ID (32 hex chars) shared by the API, agent and tool spans. |
| `ts` | `number` | Unix time in seconds when the server emitted the event. |
| `type` | `"blocked"` |  |
| `rail` | `string` |  |
| `reason` | `string` |  |
| `stage` | `"input" \| "tool_call" \| "tool_result" \| "output"` |  |

## `heartbeat`

Sent every 10 s while a step is running, so clients and proxies keep the stream open. Not stored.

| field | type | notes |
|---|---|---|
| `run_id` | `string` | ID of the run; every event of one run shares it. |
| `trace_id` | `string \| null` | OpenTelemetry trace ID (32 hex chars) shared by the API, agent and tool spans. |
| `ts` | `number` | Unix time in seconds when the server emitted the event. |
| `type` | `"heartbeat"` |  |
| `elapsed_ms` | `number` |  |

## `error`

The run failed. Last event of a failed run.

| field | type | notes |
|---|---|---|
| `run_id` | `string` | ID of the run; every event of one run shares it. |
| `trace_id` | `string \| null` | OpenTelemetry trace ID (32 hex chars) shared by the API, agent and tool spans. |
| `ts` | `number` | Unix time in seconds when the server emitted the event. |
| `type` | `"error"` |  |
| `message` | `string` |  |
