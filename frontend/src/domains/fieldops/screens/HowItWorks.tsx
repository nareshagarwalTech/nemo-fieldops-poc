import { Card } from "../../../shell/components/ui";
import pkg from "../../../../package.json";

export const BACKEND_PINS: Array<[string, string]> = [
  ["nemo-fabric (deepagents, relay, streaming)", "0.7.1"],
  ["nemo-relay", "0.11.3"],
  ["nemoguardrails", "0.25.0"],
  ["nemo-helix (nhx-evals-sdk)", "0.12.1"],
  ["mcp", "1.30.0"],
  ["lancedb", "0.42.1"],
  ["fastapi", "0.168.3"],
  ["opentelemetry-sdk", "1.45.3"],
  ["langgraph", "1.3.5"],
  ["langgraph-checkpoint-sqlite", "3.2.0"],
  ["langgraph-checkpoint-postgres", "3.3.0"],
  ["confluent-kafka", "2.16.2"],
  ["duckdb", "2.0.1"],
  ["prometheus-client", "0.27.0"],
  ["psycopg", "3.3.10"],
];

export const CLUSTER_IMAGES = [
  "redpandadata/redpanda:v26.2.1",
  "postgres:17-alpine",
  "prom/prometheus:v3.17.0",
  "jaegertracing/jaeger:2.23.0",
  "otel/opentelemetry-collector-contrib:0.167.0",
];

const COMPONENTS: Array<[string, string]> = [
  ["NeMo Fabric", "Runs the agent: one config picks the Deep Agents harness, the Nemotron model and the MCP tool server, and streams every step."],
  ["NeMo Relay", "Records each model and tool call as events; the app turns them into OpenTelemetry spans and stores the trajectory."],
  ["NeMo Guardrails (IORails)", "Checks the question, each tool call and the answer. A block names the rail and its reason."],
  ["NeMo Helix evals", "Scores the agent on the 30-question golden set; results are committed and shown on the Evaluation screen."],
  ["Nemotron on NIM", "Hosted models for reasoning, embeddings and reranking. Nothing runs on a local GPU."],
  ["MCP tool server", "Exactly five tools: search manuals, telemetry, work history, parts, and draft a work order. None approves anything."],
];

export function HowItWorks() {
  return (
    <div className="grid gap-4 lg:grid-cols-2" data-testid="how-it-works">
      <Card title="What this is" className="lg:col-span-2">
        <p className="leading-relaxed">
          FieldOps Copilot is new, hands-on learning work: a proof of concept built in six days to learn NVIDIA's current agent
          stack, with measured results. It is not prior production experience. All equipment, manuals, telemetry and work orders
          are synthetic and were written for this demo; no real company, client or vendor data is used.
        </p>
        <p className="mt-2 leading-relaxed">
          Exception Desk came after it, on the same core. It is learning work too: not production experience with NIM, NeMo,
          LangGraph at scale, Kubernetes operations or GPU serving. It runs on local Kubernetes on one laptop. Anything that was
          designed and not built says "designed, not built".
        </p>
        <p className="mt-2 leading-relaxed">
          The agent drafts work orders but cannot approve or run one. Approval is an API call that only the planner role can make.
        </p>
      </Card>
      <Card title="How a question flows">
        <svg viewBox="0 0 420 300" className="w-full" role="img" aria-label="Architecture: browser to API, rails, Fabric agent, MCP tools, NIM">
          {[
            ["Browser (React)", 10],
            ["FastAPI: roles, SSE stream, run store", 60],
            ["Input rails (Guardrails)", 110],
            ["Fabric agent + Relay (Nemotron on NIM)", 160],
            ["MCP tools: manuals, telemetry, CMMS (tool rails)", 210],
            ["Citation check + output rails", 260],
          ].map(([label, y], i) => (
            <g key={i}>
              <rect x="20" y={Number(y)} width="380" height="34" rx="6" fill={i === 3 ? "#76b900" : "#e2e8f0"} />
              <text x="210" y={Number(y) + 22} textAnchor="middle" fontSize="14" fill="#0f172a">{label}</text>
            </g>
          ))}
        </svg>
        <p className="text-sm text-slate-600">Every step is a span in one trace, from the API through the agent to the tool server.</p>
      </Card>
      <Card title="What each NVIDIA component does">
        <dl className="space-y-2 text-sm">
          {COMPONENTS.map(([k, v]) => (
            <div key={k}><dt className="font-semibold">{k}</dt><dd>{v}</dd></div>
          ))}
        </dl>
      </Card>
      <Card title="Pinned versions" className="lg:col-span-2">
        <div className="grid gap-4 md:grid-cols-2 text-sm">
          <table><tbody>
            {BACKEND_PINS.map(([k, v]) => <tr key={k}><td className="pr-4">{k}</td><td className="font-mono">{v}</td></tr>)}
          </tbody></table>
          <table><tbody>
            {Object.entries({ ...pkg.dependencies, ...pkg.devDependencies }).filter(([k]) => ["react", "react-router", "vite", "typescript", "tailwindcss", "recharts", "@playwright/test"].includes(k)).map(([k, v]) => (
              <tr key={k}><td className="pr-4">{k}</td><td className="font-mono">{v}</td></tr>
            ))}
          </tbody></table>
        </div>
        <p className="mt-3 text-sm text-slate-600">Local cluster: <span className="font-mono">{CLUSTER_IMAGES.join(", ")}</span></p>
      </Card>
    </div>
  );
}
