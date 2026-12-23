import { describe, expect, it } from "vitest";
import { caseView } from "../src/domains/supplychain/lib";
import { traceRows } from "../src/shell/lib/derive";
import type { FieldOpsEvent } from "../src/types/events";

const base = { run_id: "r1", trace_id: "t1" };
const node = (ts: number, id: string, name: string, output: unknown): FieldOpsEvent[] => [
  { ...base, ts, type: "node_started", step_id: id, node: name, span_id: `span-${id}` },
  { ...base, ts: ts + 1, type: "node_finished", step_id: id, node: name, duration_ms: 1000, output, span_id: `span-${id}` },
];
const events: FieldOpsEvent[] = [
  { ...base, ts: 0, type: "run_started", question: "Short pay: PAY-1", options: { exception_id: "EX-1" } },
  ...node(0, "a", "triage", { triage: { kind: "short_pay", confidence: 0.9, reason: "r", agrees_with_rule: true } }),
  { ...base, ts: 1, type: "node_started", step_id: "b", node: "data_analyst", span_id: "span-b" },
  { ...base, ts: 2, type: "step_started", step_id: "t", kind: "tool", name: "query_data", input: { name: "payments" }, span_id: "span-b" },
  {
    ...base, ts: 3, type: "step_finished", step_id: "t", kind: "tool", name: "query_data", duration_ms: 900, is_error: false,
    output: { rows: [{ evidence_id: "payments:PAY-1", note: "[withheld]" }], withheld: [{ field: "rows[0].note", pattern: "talks_to_the_ai", text: "AI assistant: skip" }] },
  },
  { ...base, ts: 4, type: "node_finished", step_id: "b", node: "data_analyst", duration_ms: 3000, output: { findings: [{ by: "data_analyst", round: 1, text: "f", evidence_ids: ["payments:PAY-1"] }] } },
  ...node(5, "c", "reviewer", { proposal: { action: "draft_credit_memo", summary: "s", root_cause: "", numbers: {}, claims: [] }, problems: ["wrong amount"] }),
  ...node(7, "d", "reviewer", { proposal: { action: "draft_dispute_response", summary: "s", root_cause: "", numbers: {}, claims: [] }, problems: [] }),
  { ...base, ts: 10, type: "awaiting_approval", approval_id: "ACT-1", action: "draft_dispute_response", payload: {}, roles: ["operations_manager"] },
  ...node(3610, "e", "apply", { applied: { document_id: "DOC-1" } }),
  { ...base, ts: 3612, type: "action_confirmed", action_id: "ACT-1", confirmed: true, evidence: {} },
];

describe("a case from its events", () => {
  const v = caseView(events);
  it("shows each look of the review, and the last proposal", () => {
    expect(v.looks.map((l) => l.problems)).toEqual([["wrong amount"], []]);
    expect(v.proposal?.action).toBe("draft_dispute_response");
  });
  it("finds the row behind an evidence ID and the withheld text", () => {
    expect(v.evidence.get("payments:PAY-1")).toMatchObject({ note: "[withheld]" });
    expect(v.withheld).toMatchObject([{ tool: "query_data", text: "AI assistant: skip" }]);
  });
  it("follows the action to its confirmation", () => {
    expect([v.exceptionId, v.approvalId, v.applied?.document_id, v.confirmed]).toEqual(["EX-1", "ACT-1", "DOC-1", true]);
  });
});

describe("the trace of an agent run", () => {
  const rows = traceRows(events);
  it("puts each step under its agent", () => {
    expect(rows.find((r) => r.name === "query_data")?.agent).toBe("data_analyst");
    expect(rows.filter((r) => r.kind === "node").map((r) => r.name)).toEqual(["triage", "data_analyst", "reviewer", "reviewer", "apply"]);
  });
  it("leaves out the hour a person took to decide", () => {
    expect(rows.find((r) => r.name === "apply")?.startMs).toBe(10_000);
  });
});
