import type { ArchModel, ArchNode } from "../../shell/lib/arch";
import type { TraceRow } from "../../shell/lib/derive";
import { onAws } from "../../shell/lib/where";
import { caseView } from "./lib";
import { Later, Scaling } from "./screens/Architecture";

const cluster: ArchNode["status"] = () => (onAws() ? { status: "standby", note: "Not on AWS. The inbox there reads the seeded cases." } : { status: "optional", note: "Runs with the local cluster. Without it, the inbox reads the seeded cases directly." });
const laptop: ArchNode["status"] = () => (onAws() ? { status: "standby", note: "Runs on the laptop only." } : { status: "optional", note: "Receives spans when the local stack is started." });
const AGENT: Record<string, string> = { data_analyst: "specialists", policy_researcher: "specialists", logistics: "specialists", confirm: "apply", close: "apply" };
const agent = (name = "") => AGENT[name] ?? name;

export const arch: ArchModel = {
  lanes: [
    { title: "Where a case comes from", row: 0 },
    { title: "Platform", row: 1 },
    { title: "Agent team (LangGraph)", row: 2 },
    { title: "Models", row: 3 },
    { title: "Tool gateway", row: 4 },
    { title: "Data, and the check on drafts", row: 5 },
    { title: "Tracing", row: 6 },
  ],
  nodes: [
    { id: "erp", label: "Mock ERP", sub: "orders, invoices, payments", actor: "system", col: 0, row: 0, why: "Stands in for the company's order and finance system.", how: "Writes each change and its event in one transaction. An approved action is booked once, by its ID.", code: "backend/packs/supplychain/erp.py", status: () => ({ status: "used", note: "In use. It is a mock, inside the API or as its own service on the cluster." }) },
    { id: "log", label: "Event log", sub: "Redpanda", actor: "system", col: 1, row: 0, why: "Every change arrives here, so nothing has to ask the ERP all the time.", how: "Exceptions have 24 partitions, so many workers can share them.", version: "v26.2.1", code: "backend/core/bus.py", status: cluster },
    { id: "detector", label: "Detector", sub: "four rules, no AI", actor: "system", col: 2, row: 0, why: "Finds late orders, short stock, wrong prices and short payments.", how: "Plain rules with fixed IDs. The same events in any order give the same cases.", code: "backend/packs/supplychain/detector.py", status: () => ({ status: "used", note: "In use. The inbox shows the 60 cases it found in the seeded events." }) },
    { id: "browser", label: "React app", sub: "inbox and case page", actor: "system", col: 3, row: 0, why: "Shows the case, its evidence and the decision.", how: "The case page is worked out from the run's events alone, so a recording looks the same as a live run.", code: "frontend/src/domains/supplychain" },
    { id: "person", label: "Manager or finance lead", sub: "approves or rejects", actor: "person", col: 4, row: 0, why: "Decides on every draft.", how: "The role is chosen in the menu. The server checks it on every decision.", code: "backend/packs/supplychain/approvals.py" },
    { id: "api", label: "FastAPI", sub: "starts and resumes a case", actor: "system", col: 2, row: 1, span: 2, why: "The single way in.", how: "Signs a short-lived token for the run, starts the graph, streams its events, and resumes the graph after a decision.", version: "fastapi 0.168.3", code: "backend/packs/supplychain/service.py" },
    { id: "store", label: "Runs, approvals, checkpoints", sub: "SQLite, or Postgres on the cluster", actor: "system", col: 4, row: 1, why: "A case can wait for days, or survive a crash.", how: "The graph saves a checkpoint after every step. Another worker can continue from it.", version: "langgraph-checkpoint-sqlite 3.2.0", code: "backend/core/store.py" },
    { id: "triage", label: "Triage", sub: "which kind of case", actor: "ai", col: 0, row: 2, why: "A quick check on the rule.", how: "Reads the event it is given. It has no tools.", version: "langgraph 1.3.5", code: "backend/packs/supplychain/graph.py" },
    { id: "planner", label: "Planner", sub: "goal and tasks", actor: "ai", col: 1, row: 2, why: "Decides who looks at what.", how: "Writes one task for each specialist the case needs. It has no tools.", code: "backend/packs/supplychain/graph.py" },
    { id: "specialists", label: "Specialists", sub: "data, policy, logistics", actor: "ai", col: 2, row: 2, why: "Gather the evidence at the same time.", how: "Each has its own short list of read-only tools. The gateway enforces the list.", code: "backend/packs/supplychain/gateway_policy.yaml" },
    { id: "reviewer", label: "Reviewer", sub: "proposes one action", actor: "ai", col: 3, row: 2, why: "Turns the findings into one proposal.", how: "Names the action, its numbers and the evidence for each claim.", code: "backend/packs/supplychain/graph.py" },
    { id: "checks", label: "Code checks", sub: "recompute the numbers", actor: "safety", col: 4, row: 2, why: "A wrong sum or a missing source never reaches a person.", how: "Works out the action and the figures again from the data. A failure sends the team back once.", code: "backend/packs/supplychain/checks.py" },
    { id: "draft", label: "Drafter", sub: "writes the draft", actor: "ai", col: 5, row: 2, why: "Saves what the person will decide on.", how: "The model writes the reason and calls one draft tool. Code compares every number with the checked proposal first. Then the graph pauses.", code: "backend/packs/supplychain/graph.py" },
    { id: "apply", label: "Apply and confirm", sub: "plain code, after approval", actor: "system", col: 5, row: 1, why: "Books the approved action.", how: "Reads the approval record again, sends the action with its ID, and waits for the ERP's event.", code: "backend/packs/supplychain/graph.py" },
    { id: "small", label: "Nemotron 3.5 Lightning", sub: "small, hosted by NVIDIA", actor: "ai", col: 0, row: 3, why: "Cheap and fast for triage.", how: "The Router setting decides if triage uses it.", code: "backend/core/chat.py" },
    { id: "large", label: "Nemotron 3.5 Super", sub: "large, hosted by NVIDIA", actor: "ai", col: 3, row: 3, span: 2, why: "Plans, reads evidence and proposes.", how: "Each call has a budget, a timeout and retries.", code: "backend/core/chat.py" },
    { id: "gateway", label: "Tool gateway", sub: "who may call what", actor: "safety", col: 1, row: 4, span: 2, why: "One company's agent can never read another company's data.", how: "A signed token names the company and the agent's role. A versioned policy lists the tools of each role. Every call leaves an audit row.", code: "backend/core/gateway.py" },
    { id: "mcp", label: "MCP tool server", sub: "reads, sums, drafts", actor: "tool", col: 3, row: 4, why: "Everything the agents can do.", how: "Named queries, document search, calculations done by code, and five kinds of draft.", version: "mcp 1.30.0", code: "backend/packs/supplychain/tools.py" },
    { id: "rails_tool", label: "Draft check", sub: "NeMo Guardrails", actor: "safety", col: 4, row: 5, why: "A draft cannot claim that somebody approved it.", how: "Pattern rails on the arguments of each draft.", version: "nemoguardrails 0.25.0", code: "backend/packs/supplychain/rails.py" },
    { id: "screen", label: "Hidden-instruction screen", sub: "plain code", actor: "safety", col: 4, row: 4, why: "A payment note cannot give the AI orders.", how: "Text in a tool result that talks to the AI is withheld, and shown to the person.", code: "backend/core/screen.py" },
    { id: "data", label: "Orders and payments", sub: "DuckDB, or Databricks", actor: "system", col: 2, row: 5, why: "The records the case is about.", how: "Only named queries, never free SQL. The Data setting shows which source is in use.", version: "duckdb 2.0.1", code: "backend/packs/supplychain/lake", status: (h) => ({ status: "used", note: h?.checks?.supplychain?.data_plane === "databricks" ? "In use: Databricks." : "In use: local DuckDB tables." }) },
    { id: "documents", label: "Contracts and policies", sub: "keyword search", actor: "system", col: 3, row: 5, why: "What was agreed with the customer.", how: "Invented documents, cut into numbered sections that can be cited.", code: "backend/packs/supplychain/documents.py" },
    { id: "otel", label: "OpenTelemetry", sub: "one trace ID end to end", actor: "system", col: 1, row: 6, span: 2, why: "Any decision can be followed back to its evidence.", how: "API, graph steps, model calls and tools open spans with the same trace ID and run ID.", version: "opentelemetry-sdk 1.45.3", code: "backend/core/tracing.py" },
    { id: "traces", label: "Traces screen", sub: "this app", actor: "system", col: 3, row: 6, why: "Shows every step with its input and output.", how: "Reads the stored events and the recent spans.", code: "frontend/src/shell/screens/Traces.tsx" },
    { id: "collector", label: "OTel Collector", sub: "removes secrets, batches", actor: "system", col: 4, row: 6, why: "Passes spans on.", how: "Receives OTLP and forwards it in batches.", version: "0.167.0", code: "ops/otel-collector.yaml", status: laptop },
    { id: "jaeger", label: "Jaeger and Prometheus", sub: "traces and figures", actor: "system", col: 5, row: 6, why: "The engineer's view.", how: "Jaeger shows the span tree. Prometheus feeds the scaling and the Scale screen.", version: "2.23.0 and v3.17.0", status: laptop },
  ],
  edges: [
    ["erp", "log"], ["log", "detector"], ["detector", "browser"], ["person", "browser"], ["browser", "api"], ["api", "store"], ["api", "triage"],
    ["triage", "planner"], ["planner", "specialists"], ["specialists", "reviewer"], ["reviewer", "checks"], ["checks", "draft"], ["draft", "store"], ["store", "apply"], ["apply", "erp"],
    ["triage", "small"], ["planner", "large"], ["specialists", "large"], ["reviewer", "large"], ["draft", "large"], ["specialists", "gateway"], ["draft", "gateway"], ["gateway", "mcp"], ["mcp", "rails_tool"], ["mcp", "screen"],
    ["mcp", "data"], ["mcp", "documents"], ["otel", "traces"], ["traces", "collector"], ["collector", "jaeger"],
  ],
  locate: (row: TraceRow) => {
    if (row.kind === "approval") return ["person", "browser", "api", "store"];
    if (row.kind === "node") {
      if (row.name === "reviewer") return ["reviewer", "large", "checks", "otel"];
      if (row.name === "apply") return ["store", "apply", "erp", "otel"];
      if (row.name === "confirm") return ["apply", "erp", "otel"];
      if (row.name === "close") return ["apply", "store", "otel"];
      // The router decides which model triage uses, and its own model step names it.
      return row.name === "triage" ? ["triage", "otel"] : [agent(row.name), "large", "otel"];
    }
    const by = agent(row.agent);
    if (row.kind === "llm") return [by, by === "triage" && /lightning/i.test(row.name) ? "small" : "large", "otel"];
    if (row.kind === "tool") {
      if (row.name.startsWith("draft_")) return ["draft", "gateway", "mcp", "rails_tool", "store", "otel"];
      return [by, "gateway", "mcp", "screen", row.name === "search_documents" ? "documents" : "data", "otel"];
    }
    return ["mcp", "rails_tool", "otel"];
  },
  first: { title: "A case is opened", says: "The analyst presses Investigate. The API signs a token that names the company and the run, and starts the graph.", path: ["detector", "browser", "api", "store", "otel"] },
  last: (events) => {
    const v = caseView(events);
    if (v.confirmed) return { title: "The ERP confirmed it", says: "The ERP's own event closes the case. The approval, the action and the event are all stored.", path: ["erp", "apply", "store", "api", "browser"] };
    if (v.approvalId && !v.outcome) return { title: "The case waits for a person", says: "The graph is paused and saved. Nothing runs until the right role decides.", path: ["person", "browser", "api", "store"] };
    return { title: "The case is closed", says: "The result is stored and shown on the case page.", path: ["store", "api", "browser"] };
  },
  places: [
    { title: "AWS", tag: "recorded cases only", summary: "Shares FieldOps's container. Cases play from recordings, so nothing here costs model calls.", boxes: [
      { title: "CloudFront", items: ["HTTPS address"] },
      { title: "One ECS Fargate task", items: ["the same container as FieldOps"], inside: [{ title: "FastAPI", note: "serves the recordings" }, { title: "SQLite", note: "runs and approvals" }] },
    ], note: "Live cases are switched off there by a server setting." },
    { title: "Laptop", tag: "live cases", summary: "One API process and one tool server. The mock ERP runs inside the API.", boxes: [
      { title: "FastAPI", items: ["LangGraph team", "mock ERP inside", "SQLite checkpoints"] },
      { title: "MCP tool server", items: ["port 8767", "DuckDB tables"] },
      { title: "NVIDIA hosted models", items: ["called over HTTPS"] },
    ], note: "A case takes about a minute, and most of it is model time." },
    { title: "Local Kubernetes", tag: "scale tests", summary: "The same code, split into parts that can grow and fail on their own.", boxes: [
      { title: "Event log", items: ["Redpanda", "24 partitions"] },
      { title: "Agent workers", items: ["1 to 8 copies", "KEDA adds them when cases wait"] },
      { title: "Tool gateway", items: ["2 copies"] },
      { title: "Postgres", items: ["every finished step"] },
      { title: "Replay model", items: ["recorded answers, no model cost"] },
    ], note: "One laptop. Load tests measure this system, not NVIDIA's service." },
  ],
  extra: <><Scaling /><Later /></>,
};
