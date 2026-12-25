import { readdirSync, readFileSync } from "node:fs";
import { expect, test } from "vitest";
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
