import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { HELP } from "../src/help/help-content";

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? files(p) : p.endsWith(".tsx") ? [p] : [];
  });
}

const sources = files(join(__dirname, "..", "src")).map((p) => ({ p, text: readFileSync(p, "utf8") }));

describe("HelpTip registry", () => {
  it("every id used in a HelpTip exists in help-content.ts", () => {
    const used = new Set(sources.flatMap(({ text }) => [...text.matchAll(/HelpTip[^>]*\bid="([^"]+)"/g)].map((m) => m[1])));
    const missing = [...used].filter((id) => id && !(id in HELP));
    expect(missing).toEqual([]);
  });

  it("warns (does not fail) on switches, tiles and status chips without a HelpTip", () => {
    const warnings: string[] = [];
    for (const { p, text } of sources) {
      for (const m of text.matchAll(/<(Toggle|Tile|StatusChip)\b/g)) {
        const before = text.slice(Math.max(0, (m.index ?? 0) - 160), m.index);
        if (!/HelpTip/.test(before) && !/function (Toggle|Tile|StatusChip)/.test(before)) warnings.push(`${p}: <${m[1]}>`);
      }
    }
    if (warnings.length) console.warn(`Controls without a nearby HelpTip:\n${warnings.join("\n")}`);
    expect(true).toBe(true);
  });

  it("every entry names the component behind it", () => {
    for (const [id, e] of Object.entries(HELP)) expect(e.behind.length, id).toBeGreaterThan(3);
  });
});
