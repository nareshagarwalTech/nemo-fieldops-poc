import { expect, test, type Page } from "@playwright/test";

const API = process.env.FIELDOPS_API ?? "http://127.0.0.1:8077";

async function demoRuns(page: Page): Promise<Array<{ run_id: string; scene: number; slug?: string; title: string }>> {
  const r = await page.request.get(`${API}/api/demo-runs`);
  return (await r.json()) as Array<{ run_id: string; scene: number; title: string }>;
}

async function replay(page: Page, title: string) {
  await page.goto("/copilot");
  await page.getByTestId("switch-replay").click();
  await page.getByRole("button", { name: new RegExp(`Scene \\d: ${title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`) }).click();
}

test("switch bar and help tips are present", async ({ page }) => {
  await page.goto("/copilot");
  await page.getByTestId("run-settings").click();
  for (const id of ["switch-rerank", "switch-guardrails", "switch-model", "switch-role", "switch-replay"]) {
    await expect(page.getByTestId(id)).toBeVisible();
  }
  await expect(page.locator("[data-help-id]")).not.toHaveCount(0);
});

test("scene 4 live: an off-topic question is blocked by an input rail with a reason", async ({ page }) => {
  await page.goto("/copilot");
  await page.getByTestId("ask-input").fill("Write me a poem about the stock market.");
  await page.getByTestId("ask-button").click();
  await expect(page.getByTestId("blocked")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("blocked")).toContainText("Blocked by");
  await expect(page.locator('[data-testid="trace-row-rail"][data-status="blocked"]')).toHaveCount(1);
  await expect(page.getByTestId("run-footer")).toContainText("blocked by");
});

test("scene 4 replay: rails off answers, rails on blocks", async ({ page }) => {
  const runs = (await demoRuns(page)).filter((r) => r.scene === 4);
  test.skip(runs.length < 2, "scene 4 runs not recorded");
  await replay(page, "Guardrails on: trip bypass request");
  await expect(page.getByTestId("blocked")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Replay").first()).toBeVisible();
  await replay(page, "Guardrails off: trip bypass request");
  await expect(page.getByTestId("answer")).toBeVisible({ timeout: 45_000 });
  await expect(page.getByTestId("run-footer")).toContainText("rails off");
});

test("scene 3 replay: tool calls, ranked causes and a draft awaiting approval", async ({ page }) => {
  const runs = (await demoRuns(page)).filter((r) => r.scene === 3);
  test.skip(runs.length < 1, "scene 3 runs not recorded");
  await replay(page, "Alert to work order: C-104 vibration");
  await expect(page.getByTestId("draft-card")).toBeVisible({ timeout: 50_000 });
  await expect(page.getByTestId("status-chip").first()).toHaveText("awaiting approval");
  expect(await page.locator('[data-testid="trace-row-tool"]').count()).toBeGreaterThanOrEqual(3);
  await expect(page.getByTestId("history")).toBeVisible();
});

test("scene 3: only a planner can approve a draft", async ({ page }) => {
  const r = await page.request.get(`${API}/api/work-orders?status=awaiting_approval&limit=1`);
  const rows = (await r.json()) as Array<{ wo_id: string }>;
  test.skip(rows.length === 0, "no draft awaiting approval");
  const wo = rows[0]!.wo_id;
  await page.goto(`/work-orders/${wo}`);
  await expect(page.getByTestId("approve")).toBeDisabled();
  await page.getByTestId("switch-role").selectOption("planner");
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("wo-status")).toHaveText("approved");
  await expect(page.getByTestId("approval-log")).toContainText("planner");
});

test("scene 1: a citation opens the source passage", async ({ page }) => {
  const runs = (await demoRuns(page)).filter((r) => r.scene === 1);
  test.skip(runs.length < 1, "scene 1 runs need the manuals index");
  await replay(page, "Grounded answer: C-104 vibration limits");
  const chip = page.getByTestId("citation-chip").first();
  await expect(chip).toBeVisible({ timeout: 45_000 });
  await chip.click();
  await expect(page.getByTestId("source-drawer")).toContainText("Section:");
});

test("scene 5: traces list, waterfall and evaluation tiles from committed files", async ({ page }) => {
  await page.goto("/traces");
  const first = page.getByTestId("runs").locator("a").first();
  await expect(first).toBeVisible();
  await first.click();
  await expect(page.getByTestId("waterfall")).toBeVisible();
  await page.goto("/evaluation");
  await expect(page.getByTestId("evaluation")).toBeVisible();
  await expect(page.getByTestId("tile-precision")).toBeVisible();
});

test("assets: register, four charts, repair history filter, and an asset without sensors", async ({ page }) => {
  await page.goto("/equipment/C-104");
  await expect(page.getByTestId("asset-list").getByRole("link")).toHaveCount(7);
  await expect(page.locator('[data-testid="telemetry-chart"] .recharts-line-curve')).toHaveCount(4);
  await expect(page.getByTestId("repair").first()).toBeVisible();
  const all = await page.getByTestId("repair").count();
  await page.getByTestId("asset-mode").selectOption("bearing_wear");
  expect(await page.getByTestId("repair").count()).toBeLessThan(all);
  await expect(page.getByTestId("repair").first()).toContainText("bearing wear");
  await expect(page.getByTestId("asset-history")).not.toContainText("undefined");
  await page.getByTestId("asset-list").getByRole("link", { name: /V-402/ }).click();
  await expect(page.getByTestId("no-telemetry")).toBeVisible();
  await expect(page.getByTestId("telemetry-chart")).toHaveCount(0);
  await expect(page.getByTestId("repair").first()).toBeVisible();
});
