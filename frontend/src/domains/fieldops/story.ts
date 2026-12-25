import type { FieldOpsEvent } from "../../types/events";
import { blockOf, finalOf, toolOutput, type TraceRow } from "../../shell/lib/derive";
import type { Story } from "../../shell/lib/story";
import { causesOf } from "./components/Evidence";

type Out = Record<string, unknown>;
const out = (r: TraceRow | undefined): Out => (r?.output && typeof r.output === "object" ? (r.output as Out) : {});
const words = (s: unknown) => String(s ?? "").replaceAll("_", " ");
const list = (v: unknown): string[] => (Array.isArray(v) ? (v as unknown[]).map(String) : []);
const railWord = (r: TraceRow | undefined) => (r?.status === "blocked" ? "blocked" : r?.status === "skipped" ? "skipped" : "passed");

function phaseOf(rows: TraceRow[]): string[] {
  const draft = rows.findIndex((r) => r.kind === "tool" && r.name === "draft_work_order");
  const evidence = rows.reduce((last, r, i) => (r.kind === "tool" && r.name !== "draft_work_order" ? i : last), -1);
  return rows.map((r, i) => {
    if (r.kind === "approval") return "approve";
    if (r.kind === "rail") return r.stage === "input" ? "screen" : r.stage === "output" ? "verify" : draft >= 0 && i >= draft ? "draft" : "gather";
    if (draft >= 0 && i >= draft) return "draft";
    if (r.kind === "tool" || i < evidence) return "gather";
    return "diagnose";
  });
}

const isAlert = (events: FieldOpsEvent[]) => {
  const s = events.find((e) => e.type === "run_started");
  return s?.type === "run_started" && /alert ALT-/i.test(s.question);
};

export const story: Story = {
  headline: "From a sensor alarm to a drafted repair, in about a minute",
  problem:
    "When a machine starts to fail, a technician has to read the sensor trend, find the right page of the manual, look up what was repaired before, check the parts store and write a work order. That is slow, and it is easy to miss a step.",
  answer:
    "FieldOps Copilot does the looking up. An AI agent gathers the evidence, ranks the likely causes with a source for each claim, and drafts the work order. It cannot approve anything. A planner reads the draft and decides.",
  steps: [
    {
      id: "alert", title: "Alert", actor: "system", who: "Sensor rule",
      what: "A reading crosses its alarm limit, and an alert appears in the technician's inbox.",
      why: "The work starts from a fact, not from somebody noticing.",
      tech: "The alert and the limits are rows of synthetic data. The technician presses Investigate, and the browser opens one streaming request to the API.",
      nodes: ["technician", "browser", "api", "store"],
      link: { to: "/dashboard", label: "See the open alerts" },
      example: (events) => {
        const s = events.find((e) => e.type === "run_started");
        return s?.type === "run_started" ? (/"([^"]+)"/.exec(s.question)?.[1] ?? s.question) : null;
      },
    },
    {
      id: "screen", title: "Safety check", actor: "safety", who: "Guardrails",
      what: "Before the AI sees the request, separate checks look for attacks and for questions that have nothing to do with equipment.",
      why: "A request to bypass a safety trip is stopped here, with a reason.",
      tech: "NeMo Guardrails runs a pattern filter and two model judges at the same time. A small Nemotron model is the judge.",
      nodes: ["api", "rails_in", "judge"],
      link: { to: "/guardrails", label: "See and switch the checks" },
      example: (_, rows) => {
        const r = rows.filter((x) => x.kind === "rail");
        return r.length ? `${r.map((x) => `${words(x.name)} ${railWord(x)}`).join(", ")}.` : null;
      },
    },
    {
      id: "gather", title: "Gather evidence", actor: "tool", who: "AI agent, with read-only tools",
      what: "The agent reads the sensor trend, past repairs, the manual and the parts stock.",
      why: "The diagnosis rests on records, and each one can be opened and checked.",
      tech: "The model picks tools; they run on a separate MCP tool server. Each call is checked against its schema first. Manual search uses keywords while NVIDIA's embedding service is down.",
      nodes: ["agent", "llm", "mcp", "rails_tool", "get_telemetry", "get_work_history", "search_manuals", "check_parts", "telemetry", "cmms", "manuals"],
      link: { to: "/copilot", label: "Run an investigation" },
      example: (events, rows) => {
        const t = rows.filter((r) => r.kind === "tool" && r.name !== "draft_work_order");
        const h = toolOutput<{ corrective_count?: number }>(events, "get_work_history");
        return t.length ? `${t.length} lookups${h?.corrective_count != null ? `, including ${h.corrective_count} past repairs of this machine` : ""}.` : null;
      },
    },
    {
      id: "diagnose", title: "Diagnose", actor: "ai", who: "AI agent",
      what: "The agent weighs the evidence and ranks the likely causes.",
      why: "The technician gets a reasoned starting point with sources, not a guess.",
      tech: "Nemotron 3.5 Super, hosted by NVIDIA, reads every tool result in one conversation. NeMo Fabric runs the loop with the Deep Agents harness.",
      nodes: ["agent", "llm", "relay"],
      link: { to: "/copilot", label: "Read a diagnosis" },
      example: (events) => {
        const f = finalOf(events);
        const cause = f ? causesOf(f.text)[0] : undefined;
        return cause ? `First cause: ${cause.length > 160 ? `${cause.slice(0, 158)}…` : cause}` : null;
      },
    },
    {
      id: "draft", title: "Draft work order", actor: "ai", who: "AI agent, inside fixed rules",
      what: "The agent writes a work order: steps, parts, hours, permit and lockout.",
      why: "The planner reviews a complete draft in place of a blank form.",
      tech: "The draft tool is code. It refuses a draft without lockout/tagout where the machine needs it, and refuses text that claims an approval.",
      nodes: ["agent", "mcp", "rails_tool", "draft_work_order", "cmms"],
      link: { to: "/work-orders", label: "Open the drafts" },
      example: (_, rows) => {
        const r = rows.find((x) => x.name === "draft_work_order" && out(x).wo_id);
        const i = (r?.input ?? {}) as Out;
        return r ? `${String(out(r).wo_id)}: ${words(i.failure_mode)}${i.priority ? `, priority ${String(i.priority)}` : ""}. Status: ${words(out(r).status)}.` : null;
      },
    },
    {
      id: "verify", title: "Check the answer", actor: "safety", who: "Code and guardrails",
      what: "Every source the answer names must be one the agent really read. A second judge checks the answer for unsafe advice.",
      why: "An invented source never reaches the technician.",
      tech: "The citation check is plain code that compares the answer with the search results of this run. Then the output rail asks the judge model.",
      nodes: ["api", "cite", "rails_out", "judge"],
      link: { to: "/guardrails", label: "How the checks decide" },
      example: (_, rows) => {
        const c = rows.find((r) => r.name === "citation_check");
        const cited = list((c?.evidence?.[0] as { cited?: unknown } | undefined)?.cited);
        return c ? `Citation check ${railWord(c)}${cited.length ? `: ${cited.length} sources, all found in this run` : ""}.` : null;
      },
    },
    {
      id: "approve", title: "Planner approves", actor: "person", who: "Planner",
      what: "The planner reads the draft and approves or rejects it.",
      why: "A person stays responsible for every job that starts.",
      tech: "Approval is an API call that checks for the planner role. No model has a tool for it. The decision goes into an approval log.",
      nodes: ["planner", "browser", "api", "cmms"],
      link: { to: "/work-orders", label: "Decide on a draft" },
    },
    {
      id: "work", title: "Do the work", actor: "person", who: "Technician",
      what: "The technician asks for a pre-work brief, does the job, and asks for a summary afterwards.",
      why: "The knowledge from this repair is there for the next one.",
      tech: "The brief and the summary are two more runs of the same agent, with the same checks and their own traces.",
      nodes: ["technician", "browser", "api", "agent", "llm"],
      link: { to: "/dashboard", label: "See approved work" },
    },
  ],
  people: [
    { name: "Technician", actor: "person", does: "Starts investigations, asks questions, does the repair.", cannot: "Approve a work order." },
    { name: "AI agent", actor: "ai", does: "Looks things up, ranks causes, drafts the work order.", cannot: "Approve, schedule or start any work." },
    { name: "Planner", actor: "person", does: "Reviews each draft, then approves or rejects it. No other role can.", cannot: "Decide without a record. The log keeps who and when." },
  ],
  example: { runId: "run-20261223-004049-a37aed", title: "Compressor C-104, rising vibration" },
  playAt: () => "/copilot",
  phaseOf,
  progress: (events) => {
    const final = finalOf(events);
    const blocked = blockOf(events) !== null || events.some((e) => e.type === "error");
    const alert = isAlert(events);
    const draft = final?.work_order as { wo_id?: string } | null | undefined;
    const steps = alert || !events.length ? ["alert", "screen", "gather", "diagnose", "draft", "verify", "approve", "work"] : ["screen", "gather", "diagnose", "verify"];
    return { steps, done: events.length ? [...(alert ? ["alert"] : []), ...(final ? ["verify"] : [])] : [], waiting: draft?.wo_id ? "approve" : undefined, stopped: blocked };
  },
};
