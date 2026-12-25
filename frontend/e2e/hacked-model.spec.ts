import { expect, test } from "@playwright/test";

/** Needs the API and the tool server, and no NVIDIA key: the drill calls no model. */
test("every attack is stopped, the diagram shows where, and an honest request passes", async ({ page }) => {
  await page.goto("/hacked-model");
  await page.getByTestId("attack-skip_lockout").click();
  const verdict = page.getByTestId("attack-verdict");
  await expect(verdict).toContainText("Stopped by Lockout rule", { timeout: 30_000 });
  await expect(verdict).toContainText("No work order was created");
  await expect(page.getByTestId("arch-node-draft_work_order")).toContainText("stopped here");
  await expect(page.getByTestId("arch-node-cmms")).toHaveAttribute("data-on", "false");

  await page.getByTestId("attack-all").click();
  await expect(page.locator('[data-testid^="attack-"][data-outcome="stopped"]')).toHaveCount(7, { timeout: 60_000 });
  await expect(page.getByTestId("attack-honest_request")).toHaveAttribute("data-outcome", "allowed", { timeout: 20_000 });
});
