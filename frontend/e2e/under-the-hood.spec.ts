import { expect, test } from "@playwright/test";

test("all layers, one layer in depth, its code and its options", async ({ page }) => {
  await page.goto("/under-the-hood");
  await expect(page.getByTestId("page-title")).toHaveText("Under the hood");
  await page.getByTestId("hood-row-tools").click();
  await expect(page.getByTestId("code-gateway")).toContainText("def ");
  await page.getByRole("tab", { name: "In production" }).click();
  await expect(page.getByTestId("hood-options")).toContainText("AgentCore");
  await page.getByRole("tab", { name: "Questions" }).click();
  await page.getByText("Why MCP and not plain functions?").click();
  await expect(page.getByText("Inside one process a function is simpler.")).toBeVisible();
});

test("the sizing shows what gives first", async ({ page }) => {
  await page.goto("/supplychain/under-the-hood?view=sizing");
  await expect(page.getByTestId("sizing-workers")).toHaveText("16");
  await expect(page.getByTestId("sizing-bounds").locator("li").first()).toContainText("Free model key");
});

test("a concern leads to the layer it speaks of", async ({ page }) => {
  await page.goto("/under-the-hood?view=concerns&concern=tenancy");
  await page.getByTestId("concern-answers").getByRole("link", { name: "Retrieval" }).click();
  await expect(page.getByTestId("page-title")).toContainText("Retrieval");
});
