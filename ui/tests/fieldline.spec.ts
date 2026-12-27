import { expect, test } from "@playwright/test";
import fs from "node:fs";

test("1. Filter by False Alarm shows 3 reports and survives reload", async ({ page }) => {
  await page.goto("/#/");
  await expect(page.getByTestId("match-count")).toHaveText("9 reports");

  await page.getByLabel("Problem code").selectOption("False Alarm");
  await expect(page.getByTestId("report-row")).toHaveCount(3);
  await expect(page.getByTestId("match-count")).toContainText("3 of 9");

  await page.reload();
  await expect(page.getByLabel("Problem code")).toHaveValue("False Alarm");
  await expect(page.getByTestId("report-row")).toHaveCount(3);
});

test("2. Report 10001074: selecting Cause highlights the full quote", async ({ page }) => {
  await page.goto("/#/reports/10001074");
  const causeButton = page.getByRole("button", { name: /^Cause/ });
  await causeButton.click();
  await expect(causeButton).toHaveAttribute("aria-pressed", "true");

  const activeSegments = page.locator('[data-testid="report-narrative"] mark[data-active="true"]');
  await expect(activeSegments.first()).toBeVisible();

  const texts = await activeSegments.allInnerTexts();
  expect(texts.join("")).toBe("THE BIOMED FOUND AN ISSUE WITH THE PUMP SENSORS");
});

test("3. Report 18423574 shows the failed extraction message", async ({ page }) => {
  await page.goto("/#/reports/18423574");
  await expect(
    page.getByText("The model did not return a usable answer for this report."),
  ).toBeVisible();
});

test("4. Report 10000617 shows component Not stated", async ({ page }) => {
  await page.goto("/#/reports/10000617");
  const componentButton = page.getByRole("button", { name: /^Component/ });
  await expect(componentButton).toContainText("Not stated");
});

test("5. A correction survives a reload and appears in the download", async ({ page }) => {
  await page.goto("/#/reports/10000567");
  await page.getByRole("button", { name: "Correct" }).click();

  await page.getByLabel("Component", { exact: true }).selectOption("alarm");
  await page.getByLabel("Note").fill("Confirmed alarm issue during check.");
  await page.getByRole("button", { name: "Save correction" }).click();

  await expect(page.getByText("Saved in this browser only.").first()).toBeVisible();

  await page.reload();
  await expect(page.getByText("Confirmed alarm issue during check.")).toBeVisible();
  await expect(page.getByText("Saved in this browser only.").first()).toBeVisible();

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: /Download my corrections/ }).click();
  const download = await downloadPromise;
  const filePath = await download.path();
  expect(filePath).not.toBeNull();
  const contents = JSON.parse(fs.readFileSync(filePath!, "utf8")) as Array<{
    report_id: string;
    action: string;
    changes: { component?: string | null };
    note: string;
  }>;

  expect(contents).toEqual([
    {
      report_id: "10000567",
      action: "correct",
      changes: { component: "alarm" },
      note: "Confirmed alarm issue during check.",
    },
  ]);
});

test("6. Local mode with API returning 500 keeps the edits", async ({ page }) => {
  await page.route("**/data/config.json", async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        mode: "local",
        features: { board: true, live: false },
        live: { kind: "none", url: null },
      }),
    });
  });

  await page.route("**/api/corrections", async (route) => {
    await route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ error: "Server error" }),
    });
  });

  await page.goto("/#/reports/10000567");
  await page.getByRole("button", { name: "Correct" }).click();

  await page.getByLabel("Component", { exact: true }).selectOption("alarm");
  await page.getByLabel("Cause (leave blank if not stated)").fill("Sensor drift");
  await page.getByLabel("Note").fill("Needs follow-up.");
  await page.getByRole("button", { name: "Save correction" }).click();

  await expect(page.getByRole("alert")).toContainText("Your edits are still here.");
  await expect(page.getByLabel("Component", { exact: true })).toHaveValue("alarm");
  await expect(page.getByLabel("Cause (leave blank if not stated)")).toHaveValue("Sensor drift");
  await expect(page.getByLabel("Note")).toHaveValue("Needs follow-up.");
});

test("7. Results shows Not applicable for simple classifier component score", async ({ page }) => {
  await page.goto("/#/results");
  const row = page.getByRole("row", { name: /Simple classifier/ });
  // Columns: System (0), Problem codes (1), Component (2)
  await expect(row.getByRole("cell").nth(2)).toHaveText("Not applicable");
  await expect(page.getByText("Not measured yet")).toBeVisible();
});

test("8. Board shows all three statuses and Not enough data yet for Cause", async ({ page }) => {
  await page.goto("/#/board");
  await expect(page.getByText("Promoted", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Shadowing", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Demoted", { exact: true }).first()).toBeVisible();

  const causeCard = page.getByTestId("board-task-cause");
  await expect(causeCard).toContainText("Not enough data yet");
});

test("9. Narrative with HTML img tag renders as plain text", async ({ page }) => {
  const payload = "<img src=x onerror=alert(1)>";
  let dialogTriggered = false;
  page.on("dialog", async (dialog) => {
    dialogTriggered = true;
    await dialog.dismiss();
  });

  await page.route("**/data/reports/10000567.json", async (route) => {
    const res = await route.fetch();
    const json = (await res.json()) as {
      narrative: string;
      extraction: null;
      extraction_error: string;
    };
    json.narrative = `REPORT NOTE: ${payload} END.`;
    json.extraction = null;
    json.extraction_error = "invalid_output";
    await route.fulfill({ json });
  });

  await page.goto("/#/reports/10000567");
  const narrative = page.getByTestId("report-narrative");
  await expect(narrative).toContainText(payload);
  await expect(narrative.locator("img")).toHaveCount(0);
  expect(dialogTriggered).toBe(false);
});

test("10. No sideways scrolling at 360 px on any page", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.route("**/data/config.json", async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        mode: "static",
        features: { board: true, live: true },
        live: { kind: "api", url: "https://example.invalid/extract" },
      }),
    });
  });

  const routes = [
    "/#/",
    "/#/reports/10001074",
    "/#/reports/18423574",
    "/#/results",
    "/#/board",
    "/#/try",
  ];

  for (const hash of routes) {
    await page.goto(hash);
    await expect(page.locator("h1.page-title")).toBeVisible();
    const overflow = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    expect(overflow.scrollWidth, `overflow on ${hash}`).toBeLessThanOrEqual(overflow.innerWidth);
  }
});
