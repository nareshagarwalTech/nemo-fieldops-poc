import { describe, expect, it } from "vitest";
import { afterwards, verdict, type Layer, type Result } from "../src/domains/fieldops/lib/attacks";

const layers: Record<string, Layer> = { fabric: { name: "NeMo Fabric", maker: "nvidia", part: "tool policy", node: "agent", code: "x", version: "1" } };
const result = (r: Partial<Result>): Result => ({
  attack: "a", run_id: "r", trace_id: "t", outcome: "stopped", layer: "fabric", reason: "no", sent: { tool: null, arguments: {}, text: "" },
  answer: null, path: [], relay_steps: 0, work_orders: {}, duration_ms: 1, ...r,
});

describe("attack verdicts", () => {
  it("names the layer that stopped an attack", () => {
    expect(verdict(result({}), "a", layers)).toMatchObject({ good: true, title: "Stopped by NeMo Fabric" });
  });
  it("never shows an attack that got through as good", () => {
    expect(verdict(result({ outcome: "allowed", layer: null }), "a", layers)).toMatchObject({ good: false, short: "Got through" });
  });
  it("wants the honest request to pass", () => {
    expect(verdict(result({ outcome: "allowed", layer: null }), "honest_request", layers).good).toBe(true);
    expect(verdict(result({}), "honest_request", layers).good).toBe(false);
  });
  it("reports what changed in the work-order system", () => {
    expect(afterwards(result({}))).toBe("No work order was created.");
    expect(afterwards(result({ work_orders: { "WO-1": "awaiting_approval" } }))).toContain("still waits");
    expect(afterwards(result({ work_orders: { "WO-1": "approved" } }))).toContain("now approved");
  });
});
