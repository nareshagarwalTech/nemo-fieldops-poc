import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { DOMAINS } from "../src/domains";
import type { FieldOpsEvent } from "../src/types/events";
import type { Domain } from "../src/shell/domain";
import { archSteps } from "../src/shell/lib/arch";
import { traceRows } from "../src/shell/lib/derive";
import { journey } from "../src/shell/lib/story";

const REPO = join(__dirname, "../..");
const DIR = join(REPO, "data/demo_runs");
interface Recorded { run_id: string; slug?: string; events: FieldOpsEvent[] }
const read = (dir: string): Recorded[] => readdirSync(dir).filter((f) => f.startsWith("run-") && f.endsWith(".json")).map((f) => JSON.parse(readFileSync(join(dir, f), "utf8")) as Recorded);
const RUNS: Record<string, Recorded[]> = { fieldops: read(DIR), supplychain: read(join(DIR, "desk")) };
const of = (id: string): Domain => DOMAINS.find((d) => d.id === id)!;
const states = (id: string, run: string, cut?: (e: FieldOpsEvent) => boolean, running = false) => {
  const all = RUNS[id]!.find((r) => r.run_id === run)!.events;
  const events = cut ? all.slice(0, all.findIndex(cut) + 1) : all;
  return journey(of(id).story, events, running).map((s) => `${s.step.id}:${s.state}`);
};

describe.each(DOMAINS.map((d) => [d.id, d] as const))("%s architecture", (id, d) => {
  const ids = new Set(d.arch.nodes.map((n) => n.id));

  it("has no two boxes in one place, and draws lines and story steps only between boxes that exist", () => {
    expect(ids.size).toBe(d.arch.nodes.length);
    const cells = d.arch.nodes.flatMap((n) => Array.from({ length: n.span ?? 1 }, (_, i) => `${n.row}/${n.col + i}`));
    expect(new Set(cells).size).toBe(cells.length);
    for (const [a, b] of d.arch.edges) for (const n of [a, b]) expect(ids, `${a}-${b}`).toContain(n);
    for (const s of d.story.steps) for (const n of s.nodes) expect(ids, s.id).toContain(n);
  });

  it("names code that is in the repository", () => {
    for (const n of d.arch.nodes) if (n.code) expect(existsSync(join(REPO, n.code)), n.code).toBe(true);
  });

  it("finds a place and a business step for every step of every recorded run", () => {
    expect(RUNS[id]!.length).toBeGreaterThan(3);
    for (const run of RUNS[id]!) {
      const rows = traceRows(run.events);
      d.story.phaseOf(rows).forEach((p, i) => expect(d.story.steps.map((s) => s.id), `${run.run_id} ${rows[i]!.kind} ${rows[i]!.name}`).toContain(p));
      for (const s of archSteps(d.arch, run.events, (r) => r.name, () => null)) for (const n of s.path) expect(ids, `${run.run_id} ${s.title}`).toContain(n);
    }
  });

  it("tells its story with a run that is committed", () => {
    expect(RUNS[id]!.map((r) => r.run_id)).toContain(d.story.example.runId);
  });
});

describe("the business flow of a run", () => {
  it("ends an alert at the planner, who has not decided yet", () => {
    expect(states("fieldops", "run-20261223-004049-a37aed")).toEqual(["alert:done", "screen:done", "gather:done", "diagnose:done", "draft:done", "verify:done", "approve:waiting", "work:todo"]);
  });
  it("shows a question without the work order steps", () => {
    expect(states("fieldops", "run-20261223-003953-b4d0d1")).toEqual(["screen:done", "gather:done", "diagnose:done", "verify:done"]);
  });
  it("stops a blocked question at the safety check", () => {
    expect(states("fieldops", "run-20261221-034416-91affa")[0]).toBe("screen:stopped");
    expect(states("fieldops", "run-20261221-034416-91affa").slice(1).every((s) => s.endsWith(":todo"))).toBe(true);
  });
  it("closes an approved case, and waits for a person before that", () => {
    const all = ["event", "triage", "plan", "evidence", "review", "draft", "approve", "apply"];
    expect(states("supplychain", "run-20261223-051301-b28fd9")).toEqual(all.map((s) => `${s}:done`));
    expect(states("supplychain", "run-20261223-051301-b28fd9", (e) => e.type === "awaiting_approval")).toContain("approve:waiting");
  });
  it("ends a case that needs no action without a draft", () => {
    expect(states("supplychain", "run-20261223-051456-21e39d")).toEqual(["event", "triage", "plan", "evidence", "review", "close"].map((s) => `${s}:done`));
  });
  it("shows the step a live run is on", () => {
    expect(states("supplychain", "run-20261223-051301-b28fd9", (e) => e.type === "step_started", true)).toContain("triage:now");
  });
});
