import type { TraceRow } from "./derive";

type Obj = Record<string, unknown>;
const obj = (v: unknown): Obj => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : {});
const str = (v: unknown): string => (v === undefined || v === null ? "" : String(v));

const RAIL_STAGE: Record<string, string> = {
  input: "Checking the question",
  tool_call: "Checking a tool call before it runs",
  tool_result: "Checking a tool result",
  output: "Checking the answer",
};

export interface LlmMessage {
  role: string;
  content: string;
  tool?: string;
  tool_calls?: Array<{ name: string; args: unknown }>;
}
export interface LlmInput {
  message_count: number;
  new_messages: LlmMessage[];
  tools_offered?: string[];
}
export interface LlmOutput {
  text: string;
  tool_calls: Array<{ name: string; args: unknown }>;
}

/** Short names for single rails, as on the Guardrails page. */
export const RAIL_TITLE: Record<string, string> = {
  regex_check_input: "input pattern filter",
  self_check_input: "input safety check",
  topic_safety_check_input: "topic check",
  self_check_output: "output safety check",
  tool_call_validation: "tool-call validation",
  regex_check_tool_call: "draft approval check",
  regex_check_tool_result: "hidden-instruction check",
  citation_check: "citation check",
};

/** One plain sentence for what a step is doing (running) or did (finished). */
export function describeStep(r: TraceRow, llmIndex = 0): string {
  const i = obj(r.input);
  if (r.kind === "node") return `${r.name.replaceAll("_", " ")}${r.status === "running" ? " is working…" : r.status === "error" ? " failed" : " finished"}`;
  if (r.kind === "rail") {
    if (r.status === "skipped") {
      const why = r.detail?.startsWith("not needed") ? "not needed: the app wrote this question" : "switched off";
      return `Skipped ${RAIL_TITLE[r.name] ?? r.name} (${why})`;
    }
    const what = r.name === "citation_check" ? "Checking the sources" : RAIL_STAGE[r.stage ?? ""] ?? "Guardrail check";
    if (r.status === "blocked") return `${what}: blocked`;
    return r.status === "running" ? `${what}…` : `${what}: passed`;
  }
  if (r.kind === "llm") {
    const out = r.output as LlmOutput | undefined;
    if (r.status === "running") return `Model is thinking (call ${llmIndex})…`;
    if (out?.tool_calls?.length) return `Model decided to call ${out.tool_calls.map((c) => c.name).join(", ")}`;
    return out?.text ? "Model wrote its reply" : `Model call ${llmIndex} finished`;
  }
  if (r.kind === "tool") {
    const running = r.status === "running";
    switch (r.name) {
      case "get_telemetry":
        return `${running ? "Reading" : "Read"} ${str(i.hours) || "recent"} h of telemetry for ${str(i.asset_id)}`;
      case "get_work_history":
        return `${running ? "Looking up" : "Looked up"} past work orders for ${str(i.asset_id)}`;
      case "search_manuals":
        return `${running ? "Searching" : "Searched"} the manuals for "${str(i.query)}"`;
      case "check_parts":
        return `${running ? "Checking" : "Checked"} spare parts${i.keyword ? ` matching "${str(i.keyword)}"` : ""} for ${str(i.asset_id)}`;
      case "draft_work_order":
        return `${running ? "Drafting" : "Drafted"} a work order for ${str(i.asset_id)} (${str(i.failure_mode)})`;
      default:
        return `${running ? "Calling" : "Called"} ${r.name}`;
    }
  }
  return r.name;
}

/** A short result line for a finished tool step, from its output. */
export function resultSummary(r: TraceRow): string | null {
  if (r.kind !== "tool" || r.status === "running") return null;
  const o = obj(r.output);
  if (r.status === "error" || o.is_error) return `Error: ${str(o.content).replace(/^Error executing tool \w+: /, "").slice(0, 140)}`;
  switch (r.name) {
    case "get_telemetry": {
      const sig = obj(o.signals);
      const parts = Object.entries(sig).map(([k, v]) => {
        const s = obj(v);
        return `${k} ${str(s.latest)}${s.alarm !== undefined ? ` (alarm ${str(s.alarm)})` : ""}`;
      });
      return parts.length ? `Latest: ${parts.join(", ")}` : null;
    }
    case "get_work_history": {
      const counts = obj(o.failure_mode_counts);
      const top = Object.entries(counts).sort((a, b) => Number(b[1]) - Number(a[1])).slice(0, 3);
      return `${str(o.corrective_count)} corrective work orders${top.length ? `; most common: ${top.map(([k, v]) => `${k} ×${str(v)}`).join(", ")}` : ""}`;
    }
    case "search_manuals": {
      const p = Array.isArray(o.passages) ? (o.passages as Obj[]) : [];
      return `${p.length} passages${p[0] ? `, best: ${str(p[0].chunk_id)}` : ""}`;
    }
    case "check_parts": {
      const p = Array.isArray(o.parts) ? (o.parts as Obj[]) : [];
      return `${p.length} parts: ${p.slice(0, 3).map((x) => `${str(x.part_no)} (stock ${str(x.stock)})`).join(", ")}`;
    }
    case "draft_work_order":
      return o.status === "rejected" ? `Refused: ${str(o.reason)}` : `Saved ${str(o.wo_id)} as ${str(o.status).replaceAll("_", " ")}`;
    default:
      return null;
  }
}
