import { expect, test } from "@playwright/test";

for (const [labels, text] of [
  [{ by_hand: 0, checked: 0, ai_only: 100 }, "no person has checked them yet"],
  [{ by_hand: 0, checked: 25, ai_only: 75 }, "25 drafted by AI and checked by a person, 75 labelled by AI only"],
] as const) {
  test(`Results say who made the labels: ${text}`, async ({ page }) => {
    await page.route("**/data/metrics.json", async (route) => {
      const real = await (await route.fetch()).json();
      await route.fulfill({ json: { ...real, labels } });
    });
    await page.goto("/#/results");
    await expect(page.getByText(text)).toBeVisible();
    await expect(page.getByText(/human-reviewed|reviewed reports/)).toHaveCount(0);
  });
}
