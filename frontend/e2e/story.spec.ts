import { expect, test } from "@playwright/test";

// The guided story and the architecture, played from committed recordings, so they need the API but no model.
for (const [name, base, home, steps] of [["FieldOps", "", "/", 8], ["Exception Desk", "/supplychain", "/supplychain/overview", 8]] as const) {
  test(`${name}: the overview leads from a business step to the parts behind it`, async ({ page }) => {
    await page.goto(home);
    await expect(page.getByTestId("story").locator("li")).toHaveCount(steps);
    await page.getByTestId("story-next").click();
    await page.getByTestId("story-next").click();
    await expect(page.getByTestId("story-trace").locator("li").first()).toBeVisible();
    await page.getByTestId("story-trace").getByRole("link").first().click();
    await expect(page).toHaveURL(new RegExp(`${base}/architecture\\?run=demo`));
    await expect(page.locator('[data-testid^="arch-node-"][data-on="true"]')).not.toHaveCount(0);
    await expect(page.locator(".react-flow__edge.animated")).not.toHaveCount(0);
  });

  test(`${name}: the architecture steps through a run and explains a part`, async ({ page }) => {
    await page.goto(`${base}/architecture`);
    await expect(page.getByTestId("arch-step")).toContainText("Step 1 of");
    await page.getByTestId("arch-next").click();
    await expect(page.getByTestId("arch-step")).toContainText("Step 2 of");
    await page.getByTestId("arch-node-otel").click();
    await expect(page.getByTestId("arch-node-panel")).toContainText("backend/core/tracing.py");
    await expect(page.getByTestId("arch-node-panel")).toContainText("In this run");
  });
}

test("the architecture does not claim the embedding service while search uses keywords", async ({ page }) => {
  await page.goto("/architecture");
  const health = (await (await page.request.get("/api/health")).json()) as { checks: { manual_search: string } };
  test.skip(health.checks.manual_search !== "keyword", "this server searches with vectors");
  await expect(page.getByTestId("arch-node-embed")).toContainText("not in use now");
  await expect(page.getByTestId("arch-node-rerank")).toContainText("not in use now");
});

test("watching the example plays the recorded run on the work screen", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("play-example").click();
  await expect(page).toHaveURL(/\/copilot$/);
  await expect(page.getByTestId("journey-screen")).toHaveAttribute("data-state", "done", { timeout: 20_000 });
  // The timer counts the recorded seconds, not the days since the recording was made.
  await expect(page.getByTitle("Run took")).toHaveText(/^\d{1,2} s$/);
});

test("a phone can open the menu and reach every screen", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  for (const path of ["/", "/copilot", "/architecture", "/traces", "/supplychain/overview", "/supplychain"]) {
    await page.goto(path);
    await expect(page.getByTestId("page-title").first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), path).toBeLessThanOrEqual(0);
  }
});
// The diagram's lines must survive quick steps: each step rebuilds the boxes, and lines are drawn between their handles.
test("the lines stay drawn when somebody steps quickly", async ({ page }) => {
  await page.goto("/architecture");
  await expect(page.locator(".react-flow__edge")).not.toHaveCount(0);
  await page.waitForTimeout(500);
  const drawn = await page.locator(".react-flow__edge").count();
  for (let round = 0; round < 6; round++) {
    await page.getByTestId("arch-next").evaluate((b: HTMLElement) => { b.click(); requestAnimationFrame(() => b.click()); });
    await page.waitForTimeout(250);
    await expect(page.locator(".react-flow__edge"), `round ${round}`).toHaveCount(drawn, { timeout: 1000 });
  }
});
