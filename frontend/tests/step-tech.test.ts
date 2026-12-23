import { describe, expect, it } from "vitest";
import type { TraceRow } from "../src/shell/lib/derive";
import { runFacts, stepTech } from "../src/shell/lib/step-tech";
import type { FieldOpsEvent } from "../src/types/events";

const row = (r: Partial<TraceRow>): TraceRow => ({ id: "s1", kind: "tool", name: "get_telemetry", status: "ok", startMs: 0, durationMs: 5, tokens: null, ...r });
const ev = (e: Record<string, unknown>) => ({ run_id: "r", trace_id: "t", ts: 1, ...e }) as unknown as FieldOpsEvent;

describe("technical step view", () => {
  const facts = runFacts([ev({ type: "run_started", question: "q", options: { guardrails: true, rails_off: ["regex_check_tool_call"] } })]);

  it("says plainly when nothing judges a tool's result", () => {
    const t = stepTech(row({}), facts, false);
    expect(t.checks.find((c) => c.name === "Tool-call validation")?.result).toBe("pass");
    expect(t.checks.some((c) => c.kind === "none")).toBe(true);
  });

  it("shows LOTO failure and a switched-off rail on a draft", () => {
    const t = stepTech(row({ name: "draft_work_order", output: { status: "rejected", rail: "loto_check", reason: "no isolation step" } }), facts, false);
    expect(t.checks.find((c) => c.name.startsWith("Lockout"))?.result).toBe("fail");
    expect(t.checks.find((c) => c.name === "Draft approval check")?.result).toBe("skipped");
  });

  it("lists retrieval scores per passage", () => {
    const t = stepTech(row({ name: "search_manuals", output: { passages: [{ chunk_id: "M1#2", vector_score: 0.81, rerank_score: 0.4 }] } }), facts, false);
    expect(t.passages?.[0]).toMatchObject({ chunk_id: "M1#2", vector_score: 0.81 });
  });

  it("checks the final answer's citations on the last model turn only", () => {
    const f = runFacts([
      ev({ type: "run_started", question: "q", options: {} }),
      ev({ type: "rail_checked", stage: "output", rail: "citation_check", decision: "allow", duration_ms: 1, evidence: [{ rail: "citation_check", cited: ["A"], returned: ["A"], not_returned: [] }] }),
      ev({ type: "rail_checked", stage: "output", rail: "self_check_output", decision: "allow", duration_ms: 1 }),
    ]);
    const last = stepTech(row({ kind: "llm", name: "m" }), f, true);
    expect(last.checks.find((c) => c.name === "Citation grounding")?.result).toBe("pass");
    expect(last.checks.find((c) => c.name.startsWith("Output safety"))?.result).toBe("pass");
    expect(stepTech(row({ kind: "llm", name: "m" }), f, false).checks.some((c) => c.name === "Citation grounding")).toBe(false);
  });
});
