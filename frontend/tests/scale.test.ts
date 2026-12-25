import { describe, expect, it } from "vitest";
import { niceTop } from "../src/domains/supplychain/components/TimeChart";

describe("the time chart's axis", () => {
  it("ends on a round number at or above the data", () => {
    expect([1, 3, 7, 12, 41, 600, 1001].map(niceTop)).toEqual([1, 4, 10, 20, 50, 1000, 2000]);
  });
});
