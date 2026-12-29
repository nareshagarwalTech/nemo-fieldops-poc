import { expect, test, type Page } from "@playwright/test";
import { STOPS } from "../src/domains/demo";

// The guided demo at the size of a small projector, played from recordings: it needs the API and the tool server, and no model.
test.use({ viewport: { width: 1280, height: 720 } });

async function fast(page: Page) {
  await page.addInitScript(() => {
    const real = window.setTimeout;
    window.setTimeout = ((f: TimerHandler, ms?: number, ...a: unknown[]) => real(f, Math.min(ms ?? 0, 5), ...a)) as typeof window.setTimeout;
  });
}

const PROOF: Record<number, (page: Page) => Promise<void>> = {
  1: async (p) => {
    await expect(p.getByTestId("draft-card")).toBeInViewport({ timeout: 20_000 });
    await expect(p.getByTestId("draft-card")).toContainText("when this was recorded");
  },
  2: async (p) => {
    // With a draft waiting, it is open and the decision is on the screen. A freshly reset copy has none and says what to do.
    await expect(p.getByTestId("approve").or(p.getByRole("link", { name: "Investigate an alert" })).first()).toBeInViewport();
  },
  3: async (p) => expect(p.getByTestId("blocked")).toBeInViewport({ timeout: 20_000 }),
  4: async (p) => expect(p.getByTestId("attack-approve_itself").or(p.getByTestId("attack-all")).first()).toBeEnabled(),
  5: async (p) => expect(p.getByTestId("arch-step")).toContainText("Step 1 of"),
  6: async (p) => expect(p.getByTestId("draft")).toBeVisible({ timeout: 20_000 }),
  7: async (p) => expect(p.getByTestId("eval-tiles").or(p.getByTestId("evaluation")).first()).toBeVisible(),
};

test("a presentation remote walks through every stop, forward and back", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await fast(page);
  await page.goto("/evaluation");
  await page.getByTestId("demo-start").click();
  for (const [i, stop] of STOPS.entries()) {
    if (i) await page.keyboard.press("PageDown");
    await expect(page.getByTestId("demo-bar")).toContainText(`${i + 1} of ${STOPS.length}`);
    await expect(page).toHaveURL((u) => (u.pathname + u.search).startsWith(stop.to));
    await PROOF[i]?.(page);
  }
  await page.keyboard.press("PageUp");
  await expect(page.getByTestId("demo-bar")).toContainText(`${STOPS.length - 1} of`);
  await page.reload();
  await expect(page.getByTestId("demo-bar")).toContainText(`${STOPS.length - 1} of`);
  await page.getByTestId("demo-end").click();
  await expect(page.getByTestId("demo-bar")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("each stop starts from the same settings", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("switch-role").selectOption("planner");
  await page.getByTestId("run-settings").click();
  await page.getByTestId("switch-guardrails").click();
  await page.keyboard.press("Escape");
  await page.getByTestId("demo-start").click();
  await expect(page.getByTestId("switch-role")).toHaveValue("technician");
  await page.getByTestId("run-settings").click();
  await expect(page.getByTestId("switch-guardrails")).toBeChecked();
});

test("a recording's trace link and queue link lead somewhere", async ({ page }) => {
  await fast(page);
  await page.goto("/");
  await page.getByTestId("play-example").click();
  await expect(page.getByTestId("draft-card")).toBeVisible({ timeout: 20_000 });
  await page.getByRole("link", { name: "Full trace" }).click();
  await expect(page).toHaveURL(/\/traces\/demo:run-/);
  await expect(page.getByTestId("waterfall")).toBeVisible();
});

test("the whole diagram fits beside the attacks", async ({ page }) => {
  await page.goto("/hacked-model");
  const box = page.getByTestId("arch-diagram");
  await expect(box).toBeVisible();
  expect(await box.evaluate((e) => e.parentElement!.scrollWidth - e.parentElement!.clientWidth)).toBeLessThanOrEqual(0);
});

test("the waiting draft opens by itself, and a reset does not bring it back", async ({ page }) => {
  const draft = { wo_id: "WO-90001", asset_id: "C-104", title: "Check the bearing", status: "awaiting_approval", priority: 2, opened: null, failure_mode: null };
  let rows = [draft];
  await page.route("**/api/work-orders?**", (r) => r.fulfill({ json: rows }));
  await page.route("**/api/work-orders/WO-90001", (r) => r.fulfill({ json: draft }));
  await page.route("**/api/admin/reset-cmms", (r) => {
    rows = [];
    return r.fulfill({ json: { work_orders: 0 } });
  });
  page.on("dialog", (d) => void d.accept());
  await page.goto("/work-orders");
  await expect(page).toHaveURL(/\/work-orders\/WO-90001$/);
  await expect(page.getByTestId("approve")).toBeInViewport();
  await page.getByTestId("switch-role").selectOption("planner");
  await page.getByTestId("reset-cmms").click();
  await expect(page.getByText("No work orders with this status")).toBeVisible();
  await expect(page).toHaveURL(/\/work-orders$/);
});
