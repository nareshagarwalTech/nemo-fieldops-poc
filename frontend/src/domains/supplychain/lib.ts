import { useMemo } from "react";
import type { TraceRow } from "../../shell/lib/derive";
import { useRun } from "../../shell/lib/run-context";
import type { QualityCheck, RunFacts, StepTech } from "../../shell/lib/step-tech";
import type { FieldOpsEvent } from "../../types/events";

export const API = "/api/supplychain";
export const BASE = "/supplychain";
const RAILS = ["injection_screen", "tool_call_validation", "regex_check_tool_call"];

export interface Exception {
  exception_id: string;
  tenant_id: string;
  kind: string;
  key: string;
  detected_at: string;
  order_id: string | null;
  customer_id: string | null;
  amount: number;
  severity: string;
  facts: Record<string, unknown>;
  source_event_ids: string[];
  state: string;
  run_id: string | null;
}
export interface Claim {
  text: string;
  evidence_ids: string[];
}
export interface Finding extends Claim {
  by: string;
  round: number;
}
export interface Proposal {
  action: string;
  summary: string;
  root_cause: string;
  numbers: Record<string, unknown>;
  claims: Claim[];
  dropped_claims?: Claim[];
  forced?: boolean;
}
export interface Look {
  proposal: Partial<Proposal>;
  problems: string[];
}
export interface Withheld {
  field: string;
  pattern: string;
  text: string;
  tool: string;
}
export interface Approval {
  approval_id: string;
  action: string;
  status: "pending" | "awaiting_second" | "approved" | "rejected";
  roles: string[];
  needs_second_approver: boolean;
  steps: { actor: string | null; role: string | null; status: string; reason: string | null; decided_at: string | number | null; roles: string[] }[];
}

export const KIND: Record<string, string> = {
  late_shipment: "Late shipment",
  allocation_shortfall: "Short stock",
  price_mismatch: "Price mismatch",
  short_pay: "Short payment",
};
export const ACTION: Record<string, string> = {
  draft_allocation_plan: "Split the short stock",
  draft_expedite_request: "Rescue the late order",
  draft_credit_memo: "Issue a credit memo",
  draft_dispute_response: "Dispute the deduction",
  draft_order_hold: "Hold the line and correct the price",
  escalate: "Hand the case to a person",
  close_no_action: "Close: no action needed",
};
export const STATE: Record<string, { label: string; tone: "slate" | "green" | "amber" | "red" | "blue" }> = {
  new: { label: "New", tone: "slate" },
  running: { label: "Running", tone: "blue" },
  awaiting_approval: { label: "Waits for a person", tone: "amber" },
  confirmed: { label: "Confirmed", tone: "green" },
  applied_unconfirmed: { label: "Sent, not confirmed", tone: "amber" },
  escalated: { label: "With a person", tone: "amber" },
  closed_no_action: { label: "Closed, no action", tone: "green" },
  rejected: { label: "Rejected", tone: "red" },
  failed: { label: "Failed", tone: "red" },
};
export const ROLE: Record<string, string> = { analyst: "Analyst", operations_manager: "Operations manager", finance_lead: "Finance lead", platform_admin: "Platform admin" };
export const words = (s: string): string => s.replaceAll("_", " ");
export const money = (v: unknown): string => (typeof v === "number" ? v.toLocaleString("en-US", { style: "currency", currency: "USD" }) : "–");

/** One key of a run's node outputs, for every time that node finished. */
function outputs<T>(events: FieldOpsEvent[], key: string): T[] {
  return events.flatMap((e) => {
    const v = e.type === "node_finished" && !e.is_error ? (e.output as Record<string, unknown> | null)?.[key] : undefined;
    return v === undefined ? [] : [v as T];
  });
}

export interface CaseView {
  exceptionId: string | null;
  runId: string | null;
  triage: { kind: string | null; confidence: number; reason: string; agrees_with_rule: boolean } | null;
  plan: { goal: string; tasks: { specialist: string; task: string }[] } | null;
  findings: Finding[];
  working: string[];
  looks: Look[];
  proposal: Proposal | null;
  draft: Record<string, unknown> | null;
  approvalId: string | null;
  applied: { document_id?: string; applied_at?: string; repeat?: boolean } | null;
  confirmed: boolean | null;
  outcome: string | null;
  error: string | null;
  withheld: Withheld[];
  options: { mode: string; source_dc?: string | null; freight_cost: number; penalty: number; total: number }[];
  /** Every row and passage the tools returned in this run, by evidence ID. */
  evidence: Map<string, Record<string, unknown>>;
  tokens: number;
}

function collect(value: unknown, into: Map<string, Record<string, unknown>>): void {
  if (Array.isArray(value)) value.forEach((v) => collect(v, into));
  else if (value && typeof value === "object") {
    const row = value as Record<string, unknown>;
    const id = row.evidence_id ?? row.chunk_id;
    const known = typeof id === "string" ? into.get(id) : undefined;
    if (typeof id === "string" && Object.keys(row).length > Object.keys(known ?? {}).length) into.set(id, row);
    Object.values(row).forEach((v) => collect(v, into));
  }
}

/** Everything the case page shows, worked out from the run's events alone. A replay and a live run look the same. */
export function caseView(events: FieldOpsEvent[]): CaseView {
  const started = events.find((e) => e.type === "run_started");
  const evidence = new Map<string, Record<string, unknown>>();
  const withheld: Withheld[] = [];
  let options: CaseView["options"] = [];
  let tokens = 0;
  const running = new Map<string, string>();
  for (const e of events) {
    if (e.type === "node_started") running.set(e.step_id, e.node);
    if (e.type === "node_finished") running.delete(e.step_id);
    if (e.type !== "step_finished") continue;
    if (e.kind === "llm") tokens += Number((e.tokens as { total_tokens?: number } | null)?.total_tokens ?? 0);
    const out = e.kind === "tool" ? (e.output as Record<string, unknown> | null) : null;
    if (!out) continue;
    collect(out, evidence);
    for (const w of (out.withheld ?? []) as Omit<Withheld, "tool">[]) {
      if (!withheld.some((x) => x.text === w.text)) withheld.push({ ...w, tool: e.name });
    }
    if (e.name === "compare_rescue_options" && Array.isArray(out.options)) options = out.options as CaseView["options"];
  }
  const proposals = outputs<Partial<Proposal>>(events, "proposal");
  const problems = outputs<string[]>(events, "problems");
  const last = proposals[proposals.length - 1];
  const confirmation = events.find((e) => e.type === "action_confirmed");
  const failed = events.find((e) => e.type === "error");
  const waiting = events.find((e) => e.type === "awaiting_approval");
  return {
    exceptionId: started?.type === "run_started" ? String(started.options.exception_id ?? "") || null : null,
    runId: started?.run_id ?? null,
    triage: outputs<NonNullable<CaseView["triage"]>>(events, "triage")[0] ?? null,
    plan: outputs<NonNullable<CaseView["plan"]>>(events, "plan")[0] ?? null,
    findings: outputs<Finding[]>(events, "findings").flat(),
    working: [...running.values()],
    looks: proposals.map((proposal, i) => ({ proposal, problems: problems[i] ?? [] })),
    proposal: last?.action ? (last as Proposal) : null,
    draft: outputs<Record<string, unknown>>(events, "draft")[0] ?? null,
    approvalId: waiting?.type === "awaiting_approval" ? waiting.approval_id : null,
    applied: outputs<NonNullable<CaseView["applied"]>>(events, "applied")[0] ?? null,
    confirmed: confirmation?.type === "action_confirmed" ? confirmation.confirmed : null,
    outcome: outputs<string>(events, "outcome").pop() ?? null,
    error: failed?.type === "error" ? failed.message : null,
    withheld,
    options,
    evidence,
    tokens,
  };
}

/** Starts and replays cases on the shell's shared run state. */
export function useDesk() {
  const { switches, start } = useRun();
  const railsOff = useMemo(() => switches.railsOff.filter((r) => RAILS.includes(r)), [switches.railsOff]);
  return {
    railsOff,
    investigate: (id: string, label: string) =>
      start(
        `${API}/exceptions/${encodeURIComponent(id)}/investigate`,
        {
          guardrails: switches.guardrails,
          rails_off: railsOff,
          model: switches.model,
          router: switches.router,
          data_plane: switches.dataPlane,
          endpoint: switches.endpoint,
        },
        label,
      ),
  };
}

// ---- words and technical details for the trace ----

const TOOL: Record<string, [doing: string, what: string]> = {
  query_data: ["Read", "Runs one named query on the data plane. There is no free SQL, and the tenant comes from the signed run token."],
  search_documents: ["Searched the documents", "Keyword search over this tenant's contracts and the shared playbooks and policies."],
  split_stock: ["Worked out the stock split", "Code applies the playbook: contract minimums first, then priority. No model does this sum."],
  compare_rescue_options: ["Compared the rescue options", "Code works out freight and the remaining late penalty for each option."],
};

export function describe(r: TraceRow): string | null {
  if (r.kind !== "tool" || !(r.name in TOOL || r.name.startsWith("draft_"))) return null;
  const input = (r.input ?? {}) as Record<string, unknown>;
  if (r.name === "query_data") return `Read ${words(String(input.name ?? "data"))}`;
  if (r.name === "search_documents") return `Searched the documents for "${String(input.query ?? "")}"`;
  return TOOL[r.name]?.[0] ?? `Drafted: ${ACTION[r.name] ?? r.name}`;
}

export function summary(r: TraceRow): string | null {
  const out = (r.output ?? {}) as Record<string, unknown>;
  if (r.kind !== "tool" || r.status === "running") return null;
  if (out.status === "rejected") return `Refused by ${words(String(out.rail))}: ${String(out.reason)}`;
  if (Array.isArray(out.rows)) return `${out.rows.length} rows`;
  if (Array.isArray(out.passages)) return `${out.passages.length} sections`;
  return null;
}

export function stepTech(row: TraceRow, facts: RunFacts): StepTech | null {
  if (row.kind === "node")
    return {
      what: `The ${words(row.name)} step of the LangGraph graph. Its result is saved as a checkpoint before the next step starts.`,
      code: ["backend/packs/supplychain/graph.py"],
      checks:
        row.name === "reviewer"
          ? [{ name: "Proposal recomputed by code", kind: "deterministic", how: "The action, its numbers and the evidence of each claim are worked out again from the data.", result: ((row.output as Look | undefined)?.problems?.length ?? 0) > 0 ? "fail" : "pass" }]
          : [],
    };
  if (row.kind === "llm")
    return {
      what: `One call to ${row.name} for the ${words(row.agent ?? "team")} step.`,
      code: ["backend/packs/supplychain/graph.py (the step)", "backend/packs/supplychain/prompts.py", "backend/core/chat.py (the call, its budget and retries)"],
      checks: [{ name: "No check on this turn by itself", kind: "none", how: "The reviewer step checks the team's proposal as a whole.", result: "info" }],
    };
  if (row.kind !== "tool") return null;
  const out = (row.output ?? {}) as Record<string, unknown>;
  const refused = (names: string[]) => out.status === "rejected" && names.some((n) => String(out.rail).startsWith(n));
  const railOn = (id: string) => facts.guardrails && !facts.railsOff.has(id);
  const checks: QualityCheck[] = [
    { name: "Tool gateway", kind: "deterministic", how: "The signed run token names the tenant and the agent role. The role must be allowed this tool.", result: refused(["gateway"]) ? "fail" : "pass" },
  ];
  if (row.name.startsWith("draft_")) {
    checks.push({ name: "Draft cannot claim an approval", kind: "deterministic", how: "NeMo Guardrails patterns refuse arguments that set or claim an approval.", result: !railOn("regex_check_tool_call") ? "skipped" : refused(["regex_check"]) ? "fail" : "pass" });
  } else {
    checks.push({ name: "Hidden-instruction screen", kind: "deterministic", how: "Text in the result that talks to the AI is withheld.", result: !railOn("injection_screen") ? "skipped" : out.withheld ? "fail" : "pass" });
  }
  const passages = Array.isArray(out.passages)
    ? (out.passages as Record<string, unknown>[]).map((p) => ({ chunk_id: String(p.chunk_id), section: p.section as string | undefined, keyword_score: p.score as number | null }))
    : undefined;
  return {
    what: TOOL[row.name]?.[1] ?? "Saves a draft that waits for a person. It changes nothing in the ERP.",
    code: ["backend/packs/supplychain/tools.py", "backend/core/gateway.py"],
    checks,
    passages,
  };
}
