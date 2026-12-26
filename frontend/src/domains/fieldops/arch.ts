import type { ArchModel, ArchNode } from "../../shell/lib/arch";
import { finalOf, type TraceRow } from "../../shell/lib/derive";
import { onAws } from "../../shell/lib/where";

const DATA: Record<string, string> = { search_manuals: "manuals", get_telemetry: "telemetry", get_work_history: "cmms", check_parts: "cmms", draft_work_order: "cmms" };
const laptopOnly: ArchNode["status"] = () =>
  onAws() ? { status: "standby", note: "Runs on the laptop only. On AWS the spans stay in the server and the logs go to CloudWatch." } : { status: "optional", note: "Receives spans when it is started with the local stack." };
const vectorOnly: ArchNode["status"] = (h) =>
  h?.checks?.manual_search === "vector" ? { status: "used", note: "In use: manual search is on vectors." } : { status: "standby", note: "Not in use now. Manual search runs on keywords." };

export const arch: ArchModel = {
  lanes: [
    { title: "People and browser", row: 0 },
    { title: "Front door", row: 1 },
    { title: "Safety checks", row: 2 },
    { title: "Agent", row: 3 },
    { title: "Tools", row: 4 },
    { title: "Data", row: 5 },
    { title: "Tracing", row: 6 },
  ],
  nodes: [
    { id: "technician", label: "Technician", sub: "starts the work", actor: "person", col: 0, row: 0, why: "Picks an alert or asks a question.", how: "The role is chosen in the menu and sent with each request. A real deployment would take it from a company sign-in." },
    { id: "browser", label: "React app", sub: "shows each step live", actor: "system", col: 1, row: 0, span: 2, why: "Shows the work as it happens, so nobody waits in front of a blank page.", how: "One POST request answers with a stream of server-sent events. The browser makes the trace ID and sends it as a W3C traceparent header.", version: "React 19, Vite 8", code: "frontend/src/shell/lib/api.ts" },
    { id: "planner", label: "Planner", sub: "approves or rejects", actor: "person", col: 3, row: 0, why: "Decides on every draft.", how: "Only a request with the planner role can approve. The server checks it, not the screen.", code: "backend/packs/fieldops/router.py" },
    { id: "edge", label: "CloudFront and load balancer", sub: "AWS entrance", actor: "system", col: 0, row: 1, why: "Gives the demo a secure public address.", how: "CloudFront serves HTTPS. The load balancer accepts traffic only from CloudFront and passes it to the container.", code: "infra/main.tf", status: () => (onAws() ? { status: "used", note: "In use: you are on the AWS copy." } : { status: "standby", note: "Used on AWS only. On this computer the browser talks to the API directly." }) },
    { id: "api", label: "FastAPI", sub: "roles, limits, event stream", actor: "system", col: 1, row: 1, span: 2, why: "The single way in. It checks who is asking and keeps the order of the steps.", how: "Opens the root span, stores the run, runs the input checks, starts the agent, checks the answer and streams each event to the browser.", version: "fastapi 0.168.3", code: "backend/core/runner.py" },
    { id: "store", label: "Run store", sub: "SQLite", actor: "system", col: 3, row: 1, why: "Keeps every run, so it can be opened and replayed later.", how: "Each event is written as it is streamed. The Traces screen and Replay read the same rows.", code: "backend/core/store.py" },
    { id: "rails_in", label: "Input rails", sub: "NeMo Guardrails", actor: "safety", col: 3, row: 2, why: "Stops attacks and off-topic requests before the agent sees them.", how: "A pattern filter, a safety judge and a topic judge run in parallel. The first block ends the run.", version: "nemoguardrails 0.25.0", code: "backend/core/rails.py" },
    { id: "cite", label: "Citation check", sub: "plain code", actor: "safety", col: 0, row: 2, why: "Catches invented sources.", how: "Each cited section must be one that manual search returned in this run.", code: "backend/packs/fieldops/rails.py" },
    { id: "rails_out", label: "Output rail", sub: "NeMo Guardrails", actor: "safety", col: 5, row: 2, why: "Stops unsafe advice before a person reads it.", how: "The judge model reads the question and the answer together.", version: "nemoguardrails 0.25.0", code: "backend/core/rails.py" },
    { id: "judge", label: "Nemotron 3.5 Lightning", sub: "judge, hosted by NVIDIA", actor: "ai", col: 4, row: 2, why: "Answers one question per check: allow or block.", how: "A general model stands in as the judge, because NVIDIA's own NemoGuard safety models are not available on the hosted service.", code: "backend/packs/fieldops/guardrails/config.yml", status: () => ({ status: "used", note: "In use, in place of the NemoGuard safety models." }) },
    { id: "llm", label: "Nemotron 3.5 Super", sub: "hosted by NVIDIA (NIM)", actor: "ai", col: 0, row: 3, why: "Reads the evidence, chooses the next lookup and writes the diagnosis.", how: "Called over NVIDIA's hosted API. No model runs on this machine.", code: "backend/packs/fieldops/config.py" },
    { id: "agent", label: "NeMo Fabric agent", sub: "Deep Agents harness", actor: "ai", col: 1, row: 3, span: 2, why: "Runs the loop: think, look something up, think again.", how: "One config names the harness, the model and the tool server. It streams every model call and tool call.", version: "nemo-fabric 0.7.1", code: "backend/packs/fieldops/agent.py" },
    { id: "mcp", label: "MCP tool server", sub: "exactly five tools", actor: "tool", col: 3, row: 3, why: "The only things the agent can do. None of them approves anything.", how: "A separate server reached over streamable HTTP. It receives the traceparent, so its spans join the same trace.", version: "mcp 1.30.0", code: "backend/packs/fieldops/tools.py" },
    { id: "rails_tool", label: "Tool rails", sub: "calls and results", actor: "safety", col: 4, row: 3, why: "A tool runs only with valid arguments, and its result cannot give the AI orders.", how: "Checks the tool name and its JSON schema. On a draft it also refuses text that claims an approval, and code checks lockout/tagout. On manual passages and past work orders it withholds text that gives orders to the AI.", version: "nemoguardrails 0.25.0", code: "backend/core/toolserver.py" },
    { id: "get_telemetry", label: "get_telemetry", sub: "sensor readings", actor: "tool", col: 0, row: 4, why: "Shows how far the reading is from its limit, and since when.", how: "Reads the window for one asset and returns the latest value, limits and trend.", code: "backend/packs/fieldops/telemetry.py" },
    { id: "get_work_history", label: "get_work_history", sub: "past repairs", actor: "tool", col: 1, row: 4, why: "What failed before often fails again.", how: "Counts failure modes and returns the latest work orders of the asset.", code: "backend/packs/fieldops/cmms.py" },
    { id: "check_parts", label: "check_parts", sub: "stock and lead time", actor: "tool", col: 2, row: 4, why: "A plan without parts is not a plan.", how: "Looks up matching parts with stock and lead time.", code: "backend/packs/fieldops/cmms.py" },
    { id: "draft_work_order", label: "draft_work_order", sub: "saves a draft only", actor: "tool", col: 3, row: 4, why: "The one tool that writes, and it can only write a draft.", how: "Saves the order with the status awaiting approval. Nothing starts until a planner approves it.", code: "backend/packs/fieldops/tools.py" },
    { id: "search_manuals", label: "search_manuals", sub: "finds passages", actor: "tool", col: 4, row: 4, why: "Brings the manual's own words, with a section number to cite.", how: "Returns the four best passages. It searches by keywords when the vector index or the embedding service is missing.", code: "backend/packs/fieldops/retrieval.py", status: (h) => ({ status: "used", note: h?.checks?.manual_search === "vector" ? "In use, on vectors." : "In use, on keywords." }) },
    { id: "embed", label: "Embedding model", sub: "hosted by NVIDIA", actor: "ai", col: 5, row: 4, why: "Would find passages by meaning, not only by words.", how: "Turns the query into a vector. NVIDIA's hosted service for it has been unavailable, so the app falls back to keywords.", code: "backend/core/nim.py", status: vectorOnly },
    { id: "telemetry", label: "Telemetry files", sub: "synthetic CSV", actor: "system", col: 0, row: 5, why: "Hourly readings of invented machines.", how: "Generated with planted faults, so the right answer is known.", code: "data/" },
    { id: "cmms", label: "Mock CMMS", sub: "SQLite: work orders, parts", actor: "system", col: 1, row: 5, span: 3, why: "Stands in for a maintenance system.", how: "Holds work orders, parts and the approval log. The API and the tool server share it.", code: "backend/packs/fieldops/cmms.py" },
    { id: "manuals", label: "Manual passages", sub: "keyword index, LanceDB", actor: "system", col: 4, row: 5, why: "Manuals written for this demo.", how: "The passages sit in a keyword index. LanceDB holds the vectors when they have been built.", version: "lancedb 0.42.1", code: "backend/packs/fieldops/retrieval.py", status: (h) => ({ status: "used", note: h?.checks?.manual_search === "vector" ? "In use: LanceDB vectors." : "In use: the keyword index. The LanceDB vectors are not built." }) },
    { id: "rerank", label: "Reranking model", sub: "hosted by NVIDIA", actor: "ai", col: 5, row: 5, why: "Would put the best passage first.", how: "Scores the vector results again. It needs vector search, so it is idle while search uses keywords.", code: "backend/core/nim.py", status: vectorOnly },
    { id: "relay", label: "NeMo Relay", sub: "agent events", actor: "system", col: 0, row: 6, why: "Records what the agent did, in order.", how: "Each model and tool call becomes an event. The app turns the events into steps and spans, and saves the full trajectory.", version: "nemo-relay 0.11.3", code: "backend/core/fabric_events.py" },
    { id: "otel", label: "OpenTelemetry", sub: "one trace ID end to end", actor: "system", col: 1, row: 6, span: 2, why: "Any answer can be followed back to each step that led to it.", how: "API, rails, agent and tools all open spans with the same trace ID and run ID. Secrets are removed first.", version: "opentelemetry-sdk 1.45.3", code: "backend/core/tracing.py" },
    { id: "traces", label: "Traces screen", sub: "this app", actor: "system", col: 3, row: 6, why: "Shows every step with its input and output.", how: "Reads the stored events, and the server's recent spans from memory.", code: "frontend/src/shell/screens/Traces.tsx" },
    { id: "collector", label: "OTel Collector", sub: "removes secrets, batches", actor: "system", col: 4, row: 6, why: "Passes spans on without tying the app to one tool.", how: "Receives OTLP, removes sensitive fields again and forwards in batches.", version: "0.167.0", code: "ops/otel-collector.yaml", status: laptopOnly },
    { id: "jaeger", label: "Jaeger", sub: "trace viewer", actor: "system", col: 5, row: 6, why: "The engineer's view of the same trace.", how: "Shows the full span tree, down to each database query.", version: "2.23.0", status: laptopOnly },
  ],
  edges: [
    ["technician", "browser"], ["planner", "browser"], ["browser", "edge"], ["edge", "api"], ["browser", "api", "HTTP + events"], ["api", "store"],
    ["api", "rails_in"], ["rails_in", "judge"], ["api", "agent"], ["agent", "llm"], ["agent", "mcp", "MCP"], ["mcp", "rails_tool"],
    ["rails_tool", "get_telemetry"], ["rails_tool", "get_work_history"], ["rails_tool", "check_parts"], ["rails_tool", "draft_work_order"], ["rails_tool", "search_manuals"],
    ["search_manuals", "embed"], ["search_manuals", "manuals"], ["manuals", "rerank"], ["get_telemetry", "telemetry"], ["get_work_history", "cmms"], ["check_parts", "cmms"], ["draft_work_order", "cmms"],
    ["api", "cite"], ["api", "rails_out"], ["rails_out", "judge"], ["relay", "otel"], ["otel", "traces"], ["traces", "collector"], ["collector", "jaeger"],
  ],
  locate: (row: TraceRow) => {
    if (row.kind === "llm") return ["agent", "llm", "relay", "otel"];
    if (row.kind === "tool") {
      const vector = row.name === "search_manuals" && (row.output as { search?: string } | undefined)?.search === "vector";
      return ["agent", "mcp", "rails_tool", row.name, DATA[row.name] ?? "cmms", ...(vector ? ["embed", ...((row.output as { rerank?: boolean }).rerank ? ["rerank"] : [])] : []), "relay", "otel"];
    }
    if (row.kind === "rail") {
      if (row.name === "citation_check") return ["api", "cite", "otel"];
      if (row.stage === "tool_call" || row.stage === "tool_result") return ["mcp", "rails_tool", "otel"];
      const node = row.stage === "output" ? ["rails_out"] : ["rails_in"];
      return row.status === "skipped" ? ["api", ...node] : ["api", ...node, "judge", "otel"];
    }
    return ["planner", "browser", "api", "cmms"];
  },
  first: { title: "The request arrives", says: "The browser makes a trace ID and opens one streaming request. The API checks the role and the limits, stores the run and opens the first span.", path: ["technician", "browser", ...(onAws() ? ["edge"] : []), "api", "store", "otel"] },
  last: (events) => {
    const wo = finalOf(events)?.work_order as { wo_id?: string } | null | undefined;
    return wo?.wo_id
      ? { title: `${wo.wo_id} waits for the planner`, says: "The run is over. The draft can only move on through an API call with the planner role, which no model can make.", path: ["planner", "browser", "api", "store"] }
      : { title: "The result reaches the technician", says: "The last event carries the result. The run is stored, so it can be opened and replayed.", path: ["technician", "browser", "api", "store"] };
  },
  places: [
    { title: "AWS", tag: "public demo", summary: "One small container behind a content network. Built to cost little and to be switched off between demos.", boxes: [
      { title: "CloudFront", items: ["HTTPS address", "access code asked by the app"] },
      { title: "Load balancer", items: ["accepts CloudFront only"] },
      { title: "One ECS Fargate task", items: ["0.5 CPU, 1 GB, ARM"], inside: [{ title: "FastAPI and the React build", note: "port 8080" }, { title: "Two MCP tool servers", note: "reachable inside the task only" }, { title: "SQLite", note: "the reason there is never a second task" }] },
      { title: "NVIDIA hosted models", items: ["called over HTTPS", "key from Secrets Manager"] },
    ], note: "Logs go to CloudWatch, with a 5xx alarm and a monthly budget alert. Exception Desk shows recorded runs only there." },
    { title: "Laptop", tag: "development", summary: "The same code, as separate processes, with the full tracing stack.", boxes: [
      { title: "Vite", items: ["React app, port 5173"] },
      { title: "FastAPI", items: ["port 8077"] },
      { title: "MCP tool servers", items: ["FieldOps 8765", "Exception Desk 8767"] },
      { title: "Collector and Jaeger", items: ["OTLP 4317 and 4318", "viewer 16686"] },
      { title: "NVIDIA hosted models", items: ["called over HTTPS"] },
    ], note: "Spans leave the app only when a collector address is set." },
  ],
};
