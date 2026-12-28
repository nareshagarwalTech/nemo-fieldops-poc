import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { DOMAINS } from "../src/domains";
import { GROUPS, LAYERS, layerById, layerOfNode } from "../src/shell/hood";
import { MEASURED, START, size } from "../src/shell/hood/sizing";
import { CONCERNS, type Concern } from "../src/shell/hood/types";

const REPO = join(__dirname, "../..");
const text = (file: string) => readFileSync(join(REPO, file), "utf8");

describe("under the hood", () => {
  it("has every layer once, and each in one group", () => {
    const ids = LAYERS.map((l) => l.id);
    expect(new Set(ids).size).toBe(14);
    expect(GROUPS.flatMap((g) => g.ids)).toEqual(ids);
    expect(layerById("models")?.title).toBe("Model serving and GPUs");
    expect(layerById("nothing")).toBeUndefined();
  });

  it.each(LAYERS.flatMap((l) => [...l.facts, ...(l.measured ?? [])].map((f) => [l.id, f.file, f.has] as const)))("%s: what it says is in %s: %s", (_, file, has) => {
    expect(existsSync(join(REPO, file)), file).toBe(true);
    expect(text(file)).toContain(has);
  });

  it("shows only pieces of code that the server offers", () => {
    const offered = text("backend/core/source.py");
    for (const l of LAYERS) for (const name of l.code) expect(offered, `${l.id}: ${name}`).toContain(`"${name}": Excerpt(`);
  });

  it("explains every box of both diagrams, and names no box that is gone", () => {
    for (const d of DOMAINS) {
      const nodes = d.arch.nodes.map((n) => n.id);
      const missing = nodes.filter((id) => !layerOfNode(d.id, id));
      expect(missing, d.id).toEqual([]);
      for (const l of LAYERS) for (const id of l.nodes[d.id] ?? []) expect(nodes, `${d.id} ${l.id}`).toContain(id);
    }
  });

  it("links to screens that exist", () => {
    const paths = new Set(DOMAINS.flatMap((d) => d.routes.map((r) => r.path)));
    for (const l of LAYERS) for (const x of l.live) expect(paths, `${l.id}: ${x.to}`).toContain(x.to);
  });

  it("compares at least three options a layer, and covers every concern", () => {
    for (const l of LAYERS) {
      expect(l.options.length, l.id).toBeGreaterThanOrEqual(3);
      expect(Object.keys(l.concerns).length, l.id).toBeGreaterThanOrEqual(4);
      for (const o of l.options) if (o.doc) expect(o.doc, o.name).toMatch(/^https:\/\//);
    }
    for (const c of Object.keys(CONCERNS) as Concern[]) expect(LAYERS.filter((l) => l.concerns[c]).length, c).toBeGreaterThanOrEqual(6);
  });
});

describe("sizing", () => {
  const at = (casesPerHour: number) => size({ ...START, casesPerHour });

  it("uses the measured numbers", () => {
    const card = JSON.stringify(JSON.parse(text("eval/results/desk/scorecard.json")));
    expect(card).toContain(`"model_calls_mean":${MEASURED.callsPerCase}`);
    expect(card).toContain(`"tool_calls_mean":${MEASURED.toolCallsPerCase}`);
    expect(card).toContain(`"input_mean":${MEASURED.inputTokens}`);
    expect(card).toContain(`"output_mean":${MEASURED.outputTokens}`);
    expect(card).toContain(String(MEASURED.secondsPerCase));
  });

  it("agrees with docs/CAPACITY.md", () => {
    for (const [cases, workers, requests] of [[60, 1, 16.5], [600, 2, 165], [6000, 16, 1650]] as const) {
      expect(at(cases).workers).toBe(workers);
      expect(at(cases).requests).toBeCloseTo(requests, 5);
    }
    expect(at(145).bounds[0]!.load / at(145).bounds[0]!.limit).toBeCloseTo(1, 1);
  });

  it("puts the tightest limit first and always keeps a spare GPU", () => {
    const s = at(60000);
    expect(s.bounds.map((b) => b.load / b.limit)).toEqual([...s.bounds.map((b) => b.load / b.limit)].sort((a, b) => b - a));
    expect(at(0).gpus).toBe(2);
    expect(at(0).centsPerCase).toBe(0);
    expect(s.inFlight).toBeCloseTo(885, 0);
  });
});
