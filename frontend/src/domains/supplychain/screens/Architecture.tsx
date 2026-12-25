import { HelpTip } from "../../../shell/components/HelpTip";
import { Card, Chip } from "../../../shell/components/ui";

type Box = { x: number; y: number; w: number; label: string; note?: string; tone?: "agent" | "person" | "store" };
type Arrow = [x1: number, y1: number, x2: number, y2: number];
const FILL = { agent: "#dcedc0", person: "#fde3cc", store: "#e2e8f0", plain: "#ffffff" } as const;

function Diagram({ label, height, boxes, arrows }: { label: string; height: number; boxes: Box[]; arrows: Arrow[] }) {
  return (
    <svg viewBox={`0 0 860 ${height}`} className="w-full" role="img" aria-label={label}>
      <defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L8,4 L0,8 Z" fill="#475569" /></marker></defs>
      {arrows.map((a, i) => <line key={i} x1={a[0]} y1={a[1]} x2={a[2]} y2={a[3]} stroke="#475569" strokeWidth="1.5" markerEnd="url(#tip)" />)}
      {boxes.map((b) => (
        <g key={b.label + b.x}>
          <rect x={b.x} y={b.y} width={b.w} height="50" rx="8" fill={FILL[b.tone ?? "plain"]} stroke="#94a3b8" />
          <text x={b.x + b.w / 2} y={b.y + (b.note ? 21 : 30)} textAnchor="middle" fontSize="14" fontWeight="600" fill="#0f172a">{b.label}</text>
          {b.note && <text x={b.x + b.w / 2} y={b.y + 39} textAnchor="middle" fontSize="12" fill="#334155">{b.note}</text>}
        </g>
      ))}
    </svg>
  );
}

const PLATFORM: Box[] = [
  { x: 10, y: 10, w: 410, label: "FieldOps", note: "one agent on NeMo Fabric and Deep Agents", tone: "agent" },
  { x: 440, y: 10, w: 410, label: "Exception Desk", note: "a team of agents as a LangGraph graph", tone: "agent" },
  { x: 10, y: 100, w: 840, label: "Shared core", note: "roles, event stream, run store, approvals, guardrails, tool gateway, model client, traces, evaluation" },
  { x: 10, y: 190, w: 270, label: "Nemotron models", note: "hosted by NVIDIA", tone: "store" },
  { x: 295, y: 190, w: 270, label: "SQLite or Postgres", note: "runs, approvals, saved steps", tone: "store" },
  { x: 580, y: 190, w: 270, label: "Trace viewer", note: "one trace for each request", tone: "store" },
];
const FLOW: Box[] = [
  { x: 10, y: 10, w: 150, label: "Mock ERP", note: "orders, invoices" },
  { x: 185, y: 10, w: 150, label: "Event log", note: "Redpanda", tone: "store" },
  { x: 360, y: 10, w: 150, label: "Detector", note: "rules, no model" },
  { x: 535, y: 10, w: 150, label: "Triage", note: "small model", tone: "agent" },
  { x: 700, y: 10, w: 150, label: "Planner", note: "large model", tone: "agent" },
  { x: 535, y: 110, w: 315, label: "Specialists", note: "data analyst, policy, logistics: read only", tone: "agent" },
  { x: 360, y: 110, w: 150, label: "Reviewer", note: "then code checks", tone: "agent" },
  { x: 185, y: 110, w: 150, label: "A person", note: "approves or rejects", tone: "person" },
  { x: 10, y: 110, w: 150, label: "ERP applies it", note: "once, and confirms" },
];
const RUNTIME: Box[] = [
  { x: 10, y: 10, w: 180, label: "Event log", note: "24 partitions", tone: "store" },
  { x: 230, y: 10, w: 240, label: "Agent workers, 1 to 8", note: "8 cases each, 6 for one customer", tone: "agent" },
  { x: 510, y: 10, w: 160, label: "Tool gateway", note: "2 copies" },
  { x: 700, y: 10, w: 150, label: "Replay model", note: "recorded answers", tone: "store" },
  { x: 10, y: 110, w: 180, label: "KEDA", note: "adds workers when cases wait" },
  { x: 230, y: 110, w: 240, label: "Postgres", note: "every finished step is saved", tone: "store" },
  { x: 510, y: 110, w: 340, label: "Prometheus and Jaeger", note: "figures and traces", tone: "store" },
];
const LATER: [string, string][] = [
  ["Our own model server (NIM or vLLM)", "Scripts are ready for one GPU session. Until it runs, every model call goes to NVIDIA's hosted service."],
  ["Kubernetes in the cloud", "The same manifests run on one laptop today. A managed cluster would add node pools, private networking and backups."],
  ["A real ERP connection", "The mock ERP has the same contract: an action has an ID, is applied once and is confirmed by an event."],
  ["Single sign-on", "Roles are chosen in the menu. A real deployment takes them from the company's sign-in."],
  ["A sandbox around the agents", "The agents have only named read-only tools, so nothing needs one yet. An agent that runs code would."],
];

export function Architecture() {
  return (
    <div className="mx-auto max-w-[1300px] space-y-4" data-testid="architecture">
      <Card title="Two domains on one core">
        <Diagram label="FieldOps and Exception Desk both use the shared core, which uses models, a database and a trace viewer" height={250} boxes={PLATFORM}
          arrows={[[215, 60, 215, 98], [645, 60, 645, 98], [145, 150, 145, 188], [430, 150, 430, 188], [715, 150, 715, 188]]} />
        <p className="text-sm">The core knows neither domain, and the domains do not know each other. A test fails when that changes.</p>
      </Card>
      <Card title="From an event to a confirmed action">
        <Diagram label="ERP to event log to detector to triage to planner to specialists to reviewer to a person to the ERP" height={170} boxes={FLOW}
          arrows={[[160, 35, 183, 35], [335, 35, 358, 35], [510, 35, 533, 35], [685, 35, 698, 35], [775, 60, 775, 108], [535, 135, 512, 135], [360, 135, 337, 135], [185, 135, 162, 135]]} />
        <p className="text-sm">Green is a model's work, orange is a person's. No model has a tool that approves or applies anything. Approval is a request that only the right role can make, and only plain code runs after it.</p>
      </Card>
      <Card title="How it scales" right={<Chip>runs on a local cluster</Chip>}>
        <Diagram label="Workers read the event log, call the tool gateway and save steps to Postgres. KEDA sets the number of workers." height={170} boxes={RUNTIME}
          arrows={[[190, 35, 228, 35], [470, 35, 508, 35], [350, 60, 350, 108], [100, 60, 100, 108], [190, 122, 230, 62]]} />
        <p className="text-sm">A worker can stop at any moment. Another one takes its cases and continues from the last saved step. Load tests use recorded model answers, so they measure this system and not NVIDIA's service.</p>
      </Card>
      <Card title="Designed, not built" right={<HelpTip id="architecture.later"><Chip tone="amber">not built</Chip></HelpTip>}>
        <dl className="grid gap-3 text-sm md:grid-cols-2" data-testid="not-built">
          {LATER.map(([k, v]) => <div key={k}><dt className="font-semibold">{k}</dt><dd>{v}</dd></div>)}
        </dl>
      </Card>
    </div>
  );
}
