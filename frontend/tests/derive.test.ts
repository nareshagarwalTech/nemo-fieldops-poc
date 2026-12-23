import { describe, expect, it } from "vitest";
import { causesOf } from "../src/domains/fieldops/components/Evidence";
import { blockOf, finalOf, toolBlocks, toolOutput, traceRows } from "../src/shell/lib/derive";
import type { FieldOpsEvent } from "../src/types/events";

const base = { run_id: "r1", trace_id: "t1" };
const events: FieldOpsEvent[] = [
  { ...base, ts: 100, type: "run_started", question: "q", options: { guardrails: true } },
  { ...base, ts: 100.3, type: "rail_checked", stage: "input", rail: "input_rails", decision: "allow", duration_ms: 300 },
  { ...base, ts: 101, type: "step_started", step_id: "s1", kind: "tool", name: "search_manuals", input: { query: "x" } },
  { ...base, ts: 102, type: "step_finished", step_id: "s1", kind: "tool", name: "search_manuals", duration_ms: 1000, is_error: false, output: { passages: [] } },
  { ...base, ts: 103, type: "blocked", rail: "loto_check", reason: "needs permit", stage: "tool_call", ends_run: false },
  { ...base, ts: 104, type: "final_answer", text: "ok", status: "succeeded", citations: [], tools_called: ["search_manuals"], work_order: null, work_order_ids: [], usage: null, duration_ms: 4000 },
];

describe("derive", () => {
  it("builds waterfall rows in order with offsets", () => {
    const rows = traceRows(events);
    expect(rows.map((r) => r.kind)).toEqual(["rail", "tool", "rail"]);
    expect(rows[1]).toMatchObject({ name: "search_manuals", status: "ok", startMs: 1000, durationMs: 1000 });
    expect(rows[2]).toMatchObject({ status: "blocked", name: "loto_check" });
  });

  it("separates run-ending blocks from tool refusals", () => {
    expect(blockOf(events)).toBeNull();
    expect(toolBlocks(events)).toHaveLength(1);
    expect(finalOf(events)?.text).toBe("ok");
    expect(toolOutput(events, "search_manuals")).toEqual({ passages: [] });
  });

  it("extracts ranked causes from the answer", () => {
    const text = "## Likely causes\n1. **NDE bearing wear** [MAN-CX400-BRG#s4]\n2. Misalignment\n3. Rotor imbalance\n\n## Next";
    expect(causesOf(text)).toEqual(["NDE bearing wear", "Misalignment", "Rotor imbalance"]);
  });
});
