import { describe, expect, it } from "vitest";
import { traceRows } from "../src/shell/lib/derive";
import { describeStep, resultSummary } from "../src/shell/lib/describe";
import type { FieldOpsEvent } from "../src/types/events";

const base = { run_id: "r1", trace_id: "t1" };
const events: FieldOpsEvent[] = [
  { ...base, ts: 0, type: "run_started", question: "q", options: {} },
  { ...base, ts: 0.1, type: "rail_checked", stage: "input", rail: "input_rails", decision: "allow", duration_ms: 400 },
  { ...base, ts: 0.5, type: "step_started", step_id: "l1", kind: "llm", name: "nvidia/m", input: { message_count: 2, new_messages: [{ role: "human", content: "Investigate C-104" }] } },
  { ...base, ts: 2, type: "step_finished", step_id: "l1", kind: "llm", name: "nvidia/m", duration_ms: 1500, is_error: false, output: { text: "", tool_calls: [{ name: "get_telemetry", args: { asset_id: "C-104" } }] } },
  { ...base, ts: 2.1, type: "step_started", step_id: "t1", kind: "tool", name: "get_telemetry", input: { asset_id: "C-104", hours: 72 } },
  { ...base, ts: 2.5, type: "step_finished", step_id: "t1", kind: "tool", name: "get_telemetry", duration_ms: 400, is_error: false, output: { signals: { vibration: { latest: 8.63, alarm: 7.1 } } } },
  { ...base, ts: 2.6, type: "step_started", step_id: "t2", kind: "tool", name: "draft_work_order", input: { asset_id: "C-104", failure_mode: "bearing_wear" } },
];

describe("live run descriptions", () => {
  const rows = traceRows(events);

  it("says what each step does in plain words", () => {
    expect(describeStep(rows[0]!)).toBe("Checking the question: passed");
    expect(describeStep(rows[1]!, 1)).toBe("Model decided to call get_telemetry");
    expect(describeStep(rows[2]!)).toBe("Read 72 h of telemetry for C-104");
    expect(describeStep(rows[3]!)).toBe("Drafting a work order for C-104 (bearing_wear)");
  });

  it("summarises tool results", () => {
    expect(resultSummary(rows[2]!)).toBe("Latest: vibration 8.63 (alarm 7.1)");
    expect(resultSummary(rows[3]!)).toBeNull(); // still running
  });

  it("keeps the model's input and output on the row", () => {
    expect((rows[1]!.input as { new_messages: unknown[] }).new_messages).toHaveLength(1);
    expect(rows[0]!.input).toEqual({ stage: "input" });
  });
});

describe("switched-off rails", () => {
  it("shows a skipped rail as skipped, never as passed", () => {
    const rows = traceRows([
      { ...base, ts: 0, type: "run_started", question: "q", options: {} },
      { ...base, ts: 0.01, type: "rail_checked", stage: "input", rail: "topic_safety_check_input", decision: "skip", reason: "switched off for this run", duration_ms: 0 },
    ] as FieldOpsEvent[]);
    expect(rows[0]!.status).toBe("skipped");
    expect(describeStep(rows[0]!)).toBe("Skipped topic check (switched off)");
  });

  it("says why the topic check was not needed on a question the app wrote", () => {
    const rows = traceRows([
      { ...base, ts: 0, type: "run_started", question: "q", options: {} },
      { ...base, ts: 0.01, type: "rail_checked", stage: "input", rail: "topic_safety_check_input", decision: "skip", reason: "not needed: the app wrote this question from its own maintenance records", duration_ms: 0 },
    ] as FieldOpsEvent[]);
    expect(describeStep(rows[0]!)).toBe("Skipped topic check (not needed: the app wrote this question)");
  });
});
