import { expect, test } from "@playwright/test";

// Hugging Face refuses cross-site requests that carry cookies, so "Try it" must not send them.
test("Live extraction sends no cookies to the Space", async ({ page }) => {
  const live = "https://space.example.test";
  await page.route("**/data/config.json", async (route) => {
    const real = await (await route.fetch()).json();
    await route.fulfill({
      json: { ...real, features: { ...real.features, live: true }, live: { kind: "gradio", url: live } },
    });
  });
  await page.route(`${live}/**`, (route) => route.abort());
  await page.addInitScript(() => {
    const seen: string[] = [];
    Object.assign(window, { seen });
    const real = window.fetch;
    window.fetch = (input, init) => {
      const url = input instanceof Request ? input.url : String(input);
      if (url.includes("space.example.test")) seen.push(init?.credentials ?? "same-origin");
      return real(input, init);
    };
  });
  await page.goto("/#/try");
  await page.locator("#live-text").fill("THE PUMP ALARMED AND THE SCREEN WENT BLANK.");
  await page.getByRole("button", { name: "Extract" }).click();
  await expect(page.getByText("Live extraction is busy")).toBeVisible();
  const seen = await page.evaluate(() => (window as unknown as { seen: string[] }).seen);
  expect(seen.length).toBeGreaterThan(0);
  expect(seen).not.toContain("include");
});
