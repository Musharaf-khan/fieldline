import { expect, test } from "@playwright/test";

test("Event type stays on one line in the reports table", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/#/");
  const cell = page.getByRole("cell", { name: "malfunction", exact: true }).first();
  await expect(cell).toBeVisible();
  const lines = await cell.evaluate((td) => {
    const range = document.createRange();
    range.selectNodeContents(td);
    return range.getClientRects().length;
  });
  expect(lines).toBe(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
