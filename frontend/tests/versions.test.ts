import { readdirSync, readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { DOMAINS } from "../src/domains";
import { BACKEND_PINS, CLUSTER_IMAGES } from "../src/domains/fieldops/screens/HowItWorks";

test("the versions on the How it works screen are the ones the backend pins", () => {
  const locked = readFileSync("../backend/uv.lock", "utf8");
  for (const [shown, version] of BACKEND_PINS) {
    const name = /\((nhx[\w-]+)\)/.exec(shown)?.[1] ? "nemo-helix" : shown.split(" ")[0];
    expect(locked, shown).toContain(`name = "${name}"\nversion = "${version}"`);
  }
});

test("the images on the How it works screen are the ones the cluster runs", () => {
  const dir = "../deploy/k8s";
  const yaml = readdirSync(dir).filter((f) => f.endsWith(".yaml")).map((f) => readFileSync(`${dir}/${f}`, "utf8")).join("\n");
  for (const image of CLUSTER_IMAGES) expect(yaml).toContain(`image: ${image}`);
});

test("the versions in the architecture are the pinned ones", () => {
  const pins = new Map(BACKEND_PINS.map(([name, v]) => [name.split(" ")[0]!, v]));
  const images = CLUSTER_IMAGES.join(" ");
  for (const n of DOMAINS.flatMap((d) => d.arch.nodes)) {
    const [name = "", v] = (n.version ?? "").split(" ");
    if (v && pins.has(name)) expect(v, n.id).toBe(pins.get(name));
    else for (const x of (n.version ?? "").match(/v?\d+\.\d+\.\d+/g) ?? []) expect(images, n.id).toContain(x);
  }
});
