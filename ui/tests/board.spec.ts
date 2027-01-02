import { expect, test, type Page } from "@playwright/test";
import type { Board } from "../src/lib/types";

async function useBoard(page: Page, change: (board: Board) => void): Promise<void> {
  await page.route("**/data/board.json", async (route) => {
    const board = (await (await route.fetch()).json()) as Board;
    change(board);
    await route.fulfill({ json: board });
  });
}

/** What the real board says today: nothing promoted, AI labels, a gap past the old edge of the chart. */
function nothingPromoted(board: Board): void {
  board.labels = { by_hand: 0, checked: 0, ai_only: 100 };
  board.warning = "Normal answers reach 10 bad answers in 100.";
  for (const task of board.tasks) {
    task.status = "shadowing";
    task.history = [];
    task.golden_count = 100;
    task.reference = "Qwen3-8B";
    if (task.id === "component") task.difference = { value: -0.06, low: -0.14 };
  }
}

async function runDrill(page: Page, fault: RegExp): Promise<void> {
  await page.getByRole("radio", { name: fault }).check();
  await page.getByRole("button", { name: "Inject bad data" }).click();
}

test("Board says in plain words how many tasks were earned and who answers them", async ({ page }) => {
  await useBoard(page, nothingPromoted);
  await page.goto("/#/board");
  await expect(page.getByText("0 of 4 tasks have earned promotion. Qwen3-8B still answers them all.")).toBeVisible();
  await expect(page.getByText("An AI wrote the test labels, and no person has checked them yet.")).toBeVisible();
  await expect(page.getByText("Normal answers reach 10 bad answers in 100.")).toBeVisible();
  await expect(page.getByText("100 test reports").first()).toBeVisible();
  await expect(page.getByText(/reviewed reports/)).toHaveCount(0);
});

test("Board counts promoted tasks and shows no notice it was not given", async ({ page }) => {
  await page.goto("/#/board");
  await expect(page.getByText("1 of 4 tasks has earned promotion. Reference model still answers the rest.")).toBeVisible();
  await expect(page.locator("main .notice")).toHaveCount(0);
});

test("Each check is shown in words, and unmeasured is never shown as passed", async ({ page }) => {
  await page.goto("/#/board");
  const checks = page.getByTestId("board-task-cause").getByRole("listitem");
  await expect(checks.filter({ hasText: "Close to the reference model" })).toContainText("Not checked");
  await expect(checks.filter({ hasText: "Usable answers" })).toContainText("Passed");
  await expect(checks.filter({ hasText: "Enough examples" })).toContainText("Not passed");
  await expect(checks.filter({ hasText: "Enough examples" })).toContainText("stated (6)");
});

test("The chart fits a gap of -14 points, on one scale for every card", async ({ page }) => {
  await useBoard(page, nothingPromoted);
  await page.goto("/#/board");
  const card = page.getByTestId("board-task-component");
  const axis = (await card.locator(".diff-axis").boundingBox())!;
  const bar = (await card.locator(".diff-bar").boundingBox())!;
  expect(bar.x).toBeGreaterThan(axis.x + 4);
  await expect(card.locator(".diff-scale-start")).toHaveText("-16");
  await expect(page.getByTestId("board-task-outcome").locator(".diff-scale-start")).toHaveText("-16");
});

test("Drill: the alarm catches broken answers", async ({ page }) => {
  await page.goto("/#/board");
  const drill = page.getByRole("region", { name: "Inject bad data" });
  await expect(drill.getByText("Simulated", { exact: true })).toBeVisible();
  await expect(drill.getByRole("status")).toBeEmpty();
  await runDrill(page, /Broken answers/);
  await expect(drill.getByRole("status")).toContainText("Caught by the alarm");
  await expect(drill.getByRole("status")).toContainText("Answer 124");
});

test("Drill: only the review catches answers that look right", async ({ page }) => {
  await page.goto("/#/board");
  await runDrill(page, /look right.*1 in 4/);
  const result = page.getByRole("region", { name: "Inject bad data" }).getByRole("status");
  await expect(result).toContainText("Caught by the review");
  await expect(result).toContainText("The alarm saw nothing");
  await expect(result).toContainText("91%");
});

test("Drill: a miss is shown as a miss", async ({ page }) => {
  await page.goto("/#/board");
  await runDrill(page, /look right.*1 in 10/);
  const result = page.getByRole("region", { name: "Inject bad data" }).getByRole("status");
  await expect(result).toContainText("Not caught");
  await expect(result).toContainText("9%");
  await expect(result).not.toContainText("Demoted");
});

test("Drill: choosing another fault clears the old result", async ({ page }) => {
  await page.goto("/#/board");
  await runDrill(page, /Broken answers/);
  await page.getByRole("radio", { name: /Made-up quotes/ }).check();
  await expect(page.getByRole("region", { name: "Inject bad data" }).getByRole("status")).toBeEmpty();
});

test("Drill works by keyboard alone", async ({ page }) => {
  await page.goto("/#/board");
  await page.getByRole("radio", { name: /Broken answers/ }).focus();
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("radio", { name: /Made-up quotes/ })).toBeChecked();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Inject bad data" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Caught by the alarm")).toBeVisible();
});

test("Board still works when there is no drill file", async ({ page }) => {
  await page.route("**/data/drill.json", (route) => route.fulfill({ status: 404, body: "" }));
  await page.goto("/#/board");
  await expect(page.getByTestId("board-task-outcome")).toBeVisible();
  await expect(page.getByRole("button", { name: "Inject bad data" })).toHaveCount(0);
});

test("Board and an open drill fit a 360 px screen", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await useBoard(page, nothingPromoted);
  await page.goto("/#/board");
  await runDrill(page, /look right.*1 in 10/);
  await expect(page.getByText("Not caught")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});
