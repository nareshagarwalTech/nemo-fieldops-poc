import { expect, test, type Page } from "@playwright/test";

// Exception Desk scenes, played from committed recordings, so they need the API but no model.
const API = process.env.FIELDOPS_API ?? "http://127.0.0.1:8077";

async function open(page: Page, slug: string) {
  // Recordings keep their real pace on screen; the test does not wait for it.
  await page.addInitScript(() => {
    const real = window.setTimeout;
    window.setTimeout = ((f: TimerHandler, ms?: number, ...a: unknown[]) => real(f, Math.min(ms ?? 0, 5), ...a)) as typeof window.setTimeout;
  });
  const runs = (await (await page.request.get(`${API}/api/supplychain/demo-runs`)).json()) as Array<{ run_id: string; slug?: string; title: string; exception_id: string }>;
  for (const r of runs) {
    const run = (await (await page.request.get(`${API}/api/supplychain/demo-runs/${r.run_id}`)).json()) as { slug: string };
    if (run.slug === slug) {
      await page.goto(`/supplychain/cases/${r.exception_id}?replay=${r.run_id}`);
      return;
    }
  }
  throw new Error(`no recording ${slug}`);
}

test("the inbox lists the 60 seeded exceptions and filters them", async ({ page }) => {
  await page.goto("/supplychain");
  await expect(page.getByTestId("inbox").locator("tbody tr")).toHaveCount(60);
  await page.getByTestId("filter-kind").selectOption("short_pay");
  await expect(page.getByTestId("inbox").locator("tbody tr").first()).toContainText("Short payment");
});

for (const slug of ["d1-late", "d2-stock", "d3-price"]) {
  test(`${slug}: event to proposal, approval and confirmation`, async ({ page }) => {
    await open(page, slug);
    await expect(page.getByTestId("draft")).toBeVisible();
    await expect(page.getByTestId("case-state").first()).toHaveText("Waits for a person");
    await page.getByTestId("evidence-chip").first().click();
    await expect(page.getByTestId("evidence-panel")).toBeVisible();
    await page.getByTestId("replay-on").click();
    await expect(page.getByTestId("outcome")).toContainText("confirmed it");
    await expect(page.getByTestId("case-state").first()).toHaveText("Confirmed");
  });
}

test("a hidden instruction is withheld from the agents and shown to the person", async ({ page }) => {
  await open(page, "d5-injection-on");
  await expect(page.getByTestId("withheld")).toContainText(/AI assistant/i);
});

test("a credit above the team's limit goes to a person, without a draft", async ({ page }) => {
  await open(page, "d4-over-limit");
  await expect(page.getByTestId("no-draft")).toBeVisible();
  await expect(page.getByTestId("decision")).toHaveCount(0);
});

test("a payment that was already credited is closed without a draft", async ({ page }) => {
  await open(page, "d6-no-action");
  await expect(page.getByTestId("no-draft")).toContainText("no action needed");
  await expect(page.getByTestId("decision")).toHaveCount(0);
});

test("the scale screen plays a recorded experiment without a cluster", async ({ page }) => {
  await page.goto("/supplychain/scale");
  await page.getByTestId("exp-kill").click();
  await expect(page.getByTestId("exp-answer")).toContainText("exactly once");
  await page.getByTestId("exp-play").click();
  await expect(page.getByTestId("scale-tiles")).toBeVisible();
});

test("the choices say what was measured, and the architecture says what was not built", async ({ page }) => {
  await page.goto("/supplychain/why");
  for (const id of ["models", "guardrails", "orchestration", "serving"]) await expect(page.getByTestId(`decision-${id}`)).toBeVisible();
  await page.goto("/supplychain/architecture");
  await expect(page.getByTestId("not-built")).toContainText("NIM");
});
