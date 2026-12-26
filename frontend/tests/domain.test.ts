import { describe, expect, it } from "vitest";
import { DOMAINS } from "../src/domains";
import { available, domainAt, navPaths, type Domain } from "../src/shell/domain";

const first = DOMAINS[0] as Domain;
const other: Domain = { ...first, id: "other", base: "/other" };
const both = [first, other];

describe("domains", () => {
  it("keeps FieldOps at the root and adds Exception Desk under its own path", () => {
    expect(DOMAINS.map((d) => [d.id, d.base])).toEqual([["fieldops", ""], ["supplychain", "/supplychain"]]);
    expect(navPaths(first)).toEqual(["/", "/dashboard", "/copilot", "/work-orders", "/equipment", "/architecture", "/under-the-hood", "/traces", "/how-it-works", "/guardrails", "/hacked-model", "/evaluation", "/data"]);
  });

  it("gives every menu entry and the start page a route", () => {
    for (const d of DOMAINS) for (const to of [...navPaths(d), d.home]) expect(d.routes.map((r) => r.path)).toContain(to);
  });

  it("keeps clear of the paths the deployed server uses for files and data", () => {
    // The image serves the built scripts from /assets, so a page there works in development and is a 404 when deployed.
    for (const r of DOMAINS.flatMap((d) => d.routes)) expect(r.path).not.toMatch(/^\/(assets|api)(\/|$)/);
  });

  it("finds the domain from the path", () => {
    expect(domainAt("/work-orders/WO-1", both).id).toBe("fieldops");
    expect(domainAt("/other/desk", both).id).toBe("other");
    expect(domainAt("/otherwise", both).id).toBe("fieldops");
  });

  it("shows only what the API loaded, and always the current domain", () => {
    expect(available(both, null, first).map((d) => d.id)).toEqual(["fieldops"]);
    expect(available(both, ["fieldops"], first).map((d) => d.id)).toEqual(["fieldops"]);
    expect(available(both, ["fieldops", "other"], first).map((d) => d.id)).toEqual(["fieldops", "other"]);
  });
});
