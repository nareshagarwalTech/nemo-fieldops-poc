import type { RailEvidenceItem } from "../components/RailEvidence";
import type { BlockedEvent, FieldOpsEvent, FinalAnswerEvent, StepFinishedEvent } from "../../types/events";

export interface TraceRow {
  id: string;
  kind: "rail" | "llm" | "tool" | "approval" | "node";
  name: string;
  status: "running" | "ok" | "error" | "blocked" | "skipped";
  startMs: number;
  durationMs: number | null;
  tokens: number | null;
  detail?: string;
  input?: unknown;
  output?: unknown;
  stage?: string;
  /** The agent (graph node) this step belongs to, when the run has agents. */
  agent?: string;
  /** Rail rows: what each rail judged and why (rail_checked.evidence). */
  evidence?: RailEvidenceItem[];
}

/** Turns the event stream into waterfall rows, in order, with start offsets from run_started. */
export function traceRows(events: FieldOpsEvent[]): TraceRow[] {
  const t0 = events.find((e) => e.type === "run_started")?.ts ?? events[0]?.ts ?? 0;
  const rows: TraceRow[] = [];
  const open = new Map<string, TraceRow>();
  const agents = new Map<string, string>(); // node span -> node name
  let waited = 0; // time a person took to decide is not the run's own time, so it is left out
  let asked: number | null = null;
  for (const ev of events) {
    if (asked != null) {
      waited += ev.ts - asked;
      asked = null;
    }
    const at = Math.max(0, (ev.ts - t0 - waited) * 1000);
    if (ev.type === "node_started") {
      if (ev.span_id) agents.set(ev.span_id, ev.node);
      const row: TraceRow = { id: ev.step_id, kind: "node", name: ev.node, status: "running", startMs: at, durationMs: null, tokens: null };
      open.set(ev.step_id, row);
      rows.push(row);
      continue;
    }
    if (ev.type === "node_finished") {
      const row = open.get(ev.step_id);
      if (row) Object.assign(row, { status: ev.is_error ? "error" : "ok", durationMs: ev.duration_ms, output: ev.output });
      open.delete(ev.step_id);
      continue;
    }
    if (ev.type === "awaiting_approval") {
      asked = ev.ts;
      rows.push({ id: `wait-${rows.length}`, kind: "approval", name: "waits for a person", status: "ok", startMs: at, durationMs: 0, tokens: null, output: { roles: ev.roles, payload: ev.payload } });
      continue;
    }
    if (ev.type === "rail_checked") {
      rows.push({
        id: `rail-${rows.length}`,
        kind: "rail",
        name: ev.rail,
        status: ev.decision === "block" ? "blocked" : ev.decision === "skip" ? "skipped" : "ok",
        startMs: Math.max(0, at - ev.duration_ms),
        durationMs: ev.duration_ms,
        tokens: null,
        detail: ev.reason ?? undefined,
        stage: ev.stage,
        input: { stage: ev.stage },
        output: { decision: ev.decision, ...(ev.reason ? { reason: ev.reason } : {}) },
        evidence: (ev.evidence ?? undefined) as RailEvidenceItem[] | undefined,
      });
    } else if (ev.type === "step_started") {
      const row: TraceRow = {
        id: ev.step_id,
        kind: ev.kind,
        name: ev.name,
        status: "running",
        startMs: at,
        durationMs: null,
        tokens: null,
        input: ev.input ?? undefined,
        agent: ev.span_id ? agents.get(ev.span_id) : undefined,
      };
      open.set(ev.step_id, row);
      rows.push(row);
    } else if (ev.type === "step_finished") {
      const row = open.get(ev.step_id);
      if (row) {
        row.status = ev.is_error ? "error" : "ok";
        row.durationMs = ev.duration_ms ?? at - row.startMs;
        row.output = ev.output;
        row.tokens = tokenCount(ev);
        open.delete(ev.step_id);
      }
    } else if (ev.type === "blocked") {
      const prev = rows[rows.length - 1];
      if (prev && prev.kind === "rail" && prev.status === "blocked" && prev.name === ev.rail) continue;
      rows.push({
        id: `blocked-${rows.length}`,
        kind: "rail",
        name: ev.rail,
        status: "blocked",
        startMs: at,
        durationMs: 0,
        tokens: null,
        detail: ev.reason,
        stage: ev.stage,
        input: { stage: ev.stage },
        output: { decision: "block", reason: ev.reason },
      });
    }
  }
  return rows;
}

function tokenCount(ev: StepFinishedEvent): number | null {
  const t = ev.tokens as { total_tokens?: number } | null | undefined;
  return typeof t?.total_tokens === "number" ? t.total_tokens : null;
}

export function finalOf(events: FieldOpsEvent[]): FinalAnswerEvent | null {
  return (events.find((e) => e.type === "final_answer") as FinalAnswerEvent | undefined) ?? null;
}

export function blockOf(events: FieldOpsEvent[]): BlockedEvent | null {
  return (events.find((e) => e.type === "blocked" && e.ends_run !== false) as BlockedEvent | undefined) ?? null;
}

export function toolBlocks(events: FieldOpsEvent[]): BlockedEvent[] {
  return events.filter((e): e is BlockedEvent => e.type === "blocked" && e.ends_run === false);
}

/** The last output of a tool in this run, e.g. get_work_history or check_parts. */
export function toolOutput<T>(events: FieldOpsEvent[], tool: string): T | null {
  for (let i = events.length - 1; i >= 0; i--) {
    const e = events[i];
    if (e && e.type === "step_finished" && e.kind === "tool" && e.name === tool && !e.is_error) {
      const out = e.output as { status?: string } | null;
      if (out && typeof out === "object" && out.status !== "rejected") return out as T;
    }
  }
  return null;
}

/** Streaming text so far: the latest model turn's text (the adapter sends one token event per turn). */
export function streamingText(events: FieldOpsEvent[]): string {
  const tokens = events.filter((e) => e.type === "token");
  const last = tokens[tokens.length - 1];
  return last && last.type === "token" ? last.text : "";
}

export function totalTokens(events: FieldOpsEvent[]): number | null {
  const f = finalOf(events);
  const u = f?.usage as { total_tokens?: number } | null | undefined;
  return typeof u?.total_tokens === "number" ? u.total_tokens : null;
}
