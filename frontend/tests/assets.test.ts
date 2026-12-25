import { describe, expect, it } from "vitest";
import { byYear, failureModes, partsText, repairs, type Repair } from "../src/domains/fieldops/assets";

const wo = (wo_id: string, status: string, opened: string | null, failure_mode: string | null): Repair => ({
  wo_id, status, opened, failure_mode, title: wo_id, type: "corrective", closed: null, labour_hours: null, parts_used: [], technician_notes: null,
});
const rows = [
  wo("WO-1", "closed", "2025-02-01", "seal_leak"),
  wo("WO-2", "closed", "2026-03-01", "bearing_wear"),
  wo("WO-3", "closed", "2026-05-01", "bearing_wear"),
  wo("WO-4", "awaiting_approval", "2026-12-23T00:49:24Z", "bearing_wear"),
  wo("WO-5", "closed", "2026-04-01", null),
];

describe("asset repair history", () => {
  it("counts only finished work as a repair", () => {
    expect(repairs(rows).map((r) => r.wo_id)).toEqual(["WO-1", "WO-2", "WO-3", "WO-5"]);
  });

  it("ranks failure modes by how often they came back", () => {
    expect(failureModes(repairs(rows))).toEqual([{ mode: "bearing_wear", count: 2 }, { mode: "seal_leak", count: 1 }]);
  });

  it("writes parts with or without a quantity", () => {
    expect(partsText(["PT-1", { part_no: "PT-2", quantity: 3 }])).toBe("PT-1, PT-2 x3");
  });

  it("groups by year, newest first", () => {
    expect(byYear(repairs(rows)).map((g) => [g.year, g.rows.map((r) => r.wo_id)])).toEqual([["2026", ["WO-3", "WO-5", "WO-2"]], ["2025", ["WO-1"]]]);
  });
});
