import { expect, test } from "@playwright/test";

test("11. live.ts timeout applies to hanging Gradio connect/predict", async ({ page }) => {
  await page.clock.install();

  await page.route("**/data/config.json", async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        mode: "static",
        features: { board: true, live: true },
        live: { kind: "gradio", url: "https://example.invalid/gradio-space" },
      }),
    });
  });

  // Never respond to any request against the fake Gradio Space so connect/predict hangs.
  await page.route("https://example.invalid/**", () => {
    // intentionally unresolved
  });

  await page.goto("/#/try");
  await page
    .getByLabel(/Report narrative/)
    .fill("IT WAS REPORTED THAT THE PUMP ALARMED FALSELY WITH NO PATIENT HARM.");
  await page.getByRole("button", { name: "Extract" }).click();

  await expect(page.getByRole("button", { name: "Extracting..." })).toBeVisible();

  await page.clock.runFor(91_000);

  await expect(
    page.getByText(/Live extraction is busy.*The saved reports still work\./),
  ).toBeVisible();
});

test("12. localStorage.setItem failure reports error and keeps form edits", async ({ page }) => {
  await page.addInitScript(() => {
    Storage.prototype.setItem = function () {
      throw new DOMException("Quota exceeded", "QuotaExceededError");
    };
  });

  await page.goto("/#/reports/10000567");
  await page.getByRole("button", { name: "Correct" }).click();

  await page.getByLabel("Component", { exact: true }).selectOption("alarm");
  await page.getByLabel("Note").fill("Disk full test");
  await page.getByRole("button", { name: "Save correction" }).click();

  await expect(page.getByRole("alert")).toContainText(/could not be saved/i);
  await expect(page.getByText("Saved in this browser only.")).toHaveCount(0);
  await expect(page.getByLabel("Component", { exact: true })).toHaveValue("alarm");
  await expect(page.getByLabel("Note")).toHaveValue("Disk full test");
});

test("13. Malformed hash URI shows not-found message instead of crashing", async ({ page }) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));

  await page.goto("/#/reports/%E0%A4%A");
  await expect(page.getByText("That page does not exist.")).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test("14. Report with null extraction hides Approve and keeps Correct", async ({ page }) => {
  await page.goto("/#/reports/18423574");
  await expect(
    page.getByText("The model did not return a usable answer for this report."),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Correct" })).toBeVisible();
});

test("15. Approve asks before replacing saved correction or unsaved edits", async ({ page }) => {
  let dialogCount = 0;
  let acceptNext = false;

  page.on("dialog", async (dialog) => {
    dialogCount += 1;
    if (acceptNext) {
      await dialog.accept();
    } else {
      await dialog.dismiss();
    }
  });

  await page.goto("/#/reports/10000567");

  // Part A: unsaved edits in open form
  await page.getByRole("button", { name: "Correct" }).click();
  await page.getByLabel("Note").fill("Unsaved edit note");
  acceptNext = false;
  await page.getByRole("button", { name: "Approve" }).click();
  expect(dialogCount).toBe(1);
  await expect(page.getByLabel("Note")).toHaveValue("Unsaved edit note");
  await expect(page.getByText("Saved in this browser only.")).toHaveCount(0);

  // Part B: save correction, then dismiss Approve confirmation
  await page.getByRole("button", { name: "Save correction" }).click();
  await expect(page.getByText("Unsaved edit note")).toBeVisible();

  acceptNext = false;
  await page.getByRole("button", { name: "Approve" }).click();
  expect(dialogCount).toBe(2);
  await expect(page.getByText("Unsaved edit note")).toBeVisible();

  // Accept Approve confirmation -> replaces saved correction
  acceptNext = true;
  await page.getByRole("button", { name: "Approve" }).click();
  expect(dialogCount).toBe(3);
  await expect(page.getByText("Approved", { exact: true }).first()).toBeVisible();
  await expect(page.locator(".notice-warn")).toContainText("Approved");
});

test("16. Empty correction with no changed fields and no note is rejected", async ({ page }) => {
  await page.goto("/#/reports/10000567");
  await page.getByRole("button", { name: "Correct" }).click();
  await page.getByRole("button", { name: "Save correction" }).click();

  await expect(page.getByRole("alert")).toContainText(/nothing was changed/i);
  await expect(page.getByText("Saved in this browser only.")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save correction" })).toBeVisible();
});

test("17. Cancel discards edits so reopening shows saved values", async ({ page }) => {
  await page.goto("/#/reports/10000567");
  await page.getByRole("button", { name: "Correct" }).click();

  await page.getByLabel("Component", { exact: true }).selectOption("alarm");
  await page.getByLabel("Note").fill("Temporary discard me");
  await page.getByRole("button", { name: "Cancel" }).click();

  await page.getByRole("button", { name: "Correct" }).click();
  await expect(page.getByLabel("Component", { exact: true })).toHaveValue("sensor");
  await expect(page.getByLabel("Note")).toHaveValue("");
});

test("18. Board scale labels align with zero and required-limit lines", async ({ page }) => {
  await page.goto("/#/board");
  const card = page.getByTestId("board-task-outcome");

  const zeroLine = await card.locator(".diff-zero").boundingBox();
  const zeroLabel = await card.locator(".diff-scale span", { hasText: /^0$/ }).boundingBox();
  expect(zeroLine).not.toBeNull();
  expect(zeroLabel).not.toBeNull();

  const zeroLineCenter = zeroLine!.x + zeroLine!.width / 2;
  const zeroLabelCenter = zeroLabel!.x + zeroLabel!.width / 2;
  expect(Math.abs(zeroLineCenter - zeroLabelCenter)).toBeLessThanOrEqual(4);

  const reqLine = await card.locator(".diff-required").boundingBox();
  const reqLabel = await card.locator(".diff-scale span", { hasText: /-5/ }).boundingBox();
  expect(reqLine).not.toBeNull();
  expect(reqLabel).not.toBeNull();

  const reqLineCenter = reqLine!.x + reqLine!.width / 2;
  const reqLabelCenter = reqLabel!.x + reqLabel!.width / 2;
  expect(Math.abs(reqLineCenter - reqLabelCenter)).toBeLessThanOrEqual(4);
});

test("19. Local mode updates status badge after successful save", async ({ page }) => {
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
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ok: true }),
    });
  });

  await page.goto("/#/reports/10000567");
  const headerBadge = page.locator(".page-header .badge");
  await expect(headerBadge).toHaveText("Pending");

  await page.getByRole("button", { name: "Correct" }).click();
  await page.getByLabel("Component", { exact: true }).selectOption("alarm");
  await page.getByRole("button", { name: "Save correction" }).click();
  await expect(headerBadge).toHaveText("Corrected");

  await page.goto("/#/reports/2393569");
  await expect(headerBadge).toHaveText("Pending");
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(headerBadge).toHaveText("Approved");
});

test("20. Back to Reports returns to the filtered list", async ({ page }) => {
  await page.goto("/#/");
  await page.getByLabel("Problem code").selectOption("False Alarm");
  await page.getByLabel("Search brand, manufacturer, or snippet").fill("EVENT HISTORY");
  await expect(page.getByTestId("report-row")).toHaveCount(1);

  await page.getByTestId("report-row").first().getByRole("link").first().click();
  await expect(page.getByRole("heading", { name: /Report 5339989/ })).toBeVisible();

  await page.getByRole("link", { name: "Back to Reports" }).click();
  await expect(page.getByRole("heading", { name: "Reports" })).toBeVisible();
  await expect(page.getByLabel("Problem code", { exact: true })).toHaveValue("False Alarm");
  await expect(page.getByLabel("Search brand, manufacturer, or snippet")).toHaveValue("EVENT HISTORY");
  await expect(page.getByTestId("report-row")).toHaveCount(1);
});

test("21. Local mode asks before approving a report already corrected on the server", async ({
  page,
}) => {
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

  let approveRequests = 0;
  await page.route("**/api/corrections", async (route) => {
    const body = route.request().postDataJSON() as { action: string };
    if (body.action === "approve") approveRequests += 1;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ok: true }),
    });
  });

  let dialogCount = 0;
  let acceptNext = false;
  page.on("dialog", async (dialog) => {
    dialogCount += 1;
    if (acceptNext) {
      await dialog.accept();
    } else {
      await dialog.dismiss();
    }
  });

  // Report 5340352 has review_status: "corrected" on the server with no in-memory correction.
  await page.goto("/#/reports/5340352");
  const headerBadge = page.locator(".page-header .badge");
  await expect(headerBadge).toHaveText("Corrected");

  // Dismiss -> sends no request and keeps Corrected badge.
  acceptNext = false;
  await page.getByRole("button", { name: "Approve" }).click();
  expect(dialogCount).toBe(1);
  expect(approveRequests).toBe(0);
  await expect(headerBadge).toHaveText("Corrected");

  // Accept -> sends exactly one approve request and updates badge to Approved.
  acceptNext = true;
  await page.getByRole("button", { name: "Approve" }).click();
  expect(dialogCount).toBe(2);
  await expect.poll(() => approveRequests).toBe(1);
  await expect(headerBadge).toHaveText("Approved");
});

test("22. Relative local favicon loads with HTTP 200", async ({ page, request }) => {
  await page.goto("/#/");
  const iconHref = await page.locator('link[rel="icon"]').getAttribute("href");
  expect(iconHref).toBe("./favicon.svg");

  const res = await request.get("/favicon.svg");
  expect(res.status()).toBe(200);
  const body = await res.text();
  expect(body).toContain("<svg");
});

test("23. Search by meaning is hidden in static mode and handles results, empty, waiting, and errors in local mode", async ({
  page,
}) => {
  // Static mode: box must be hidden.
  await page.goto("/#/");
  await expect(page.getByRole("heading", { name: "Reports" })).toBeVisible();
  await expect(page.getByLabel("Search by meaning")).toHaveCount(0);

  // Local mode: box is visible and calls GET ./api/search?q=...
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

  let requestedQuery = "";
  let releaseSearch: (() => void) | null = null;
  let nextMode: "hits" | "empty" | "error" = "hits";

  await page.route("**/api/search**", async (route) => {
    const url = new URL(route.request().url());
    requestedQuery = url.searchParams.get("q") ?? "";

    if (nextMode === "hits") {
      await new Promise<void>((resolve) => {
        releaseSearch = resolve;
      });
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          { id: "10001074", score: 0.9123, snippet: "First hit <img src=x onerror=alert(1)>" },
          { id: "5339989", score: 0.7456, snippet: "Second hit air-in-line alarm" },
        ]),
      });
      return;
    }
    if (nextMode === "empty") {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([]),
      });
      return;
    }
    await route.fulfill({
      status: 503,
      contentType: "application/json",
      body: JSON.stringify({ error: "Unavailable" }),
    });
  });

  await page.reload();
  const input = page.getByRole("searchbox", { name: "Search by meaning" });
  await expect(input).toBeVisible();
  await expect(input).toHaveAttribute("maxlength", "500");

  // 1) Loading state + ordered plain-text results without scores.
  await input.fill("air in line alarm");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText(/Searching by meaning/i)).toBeVisible();

  await expect.poll(() => requestedQuery).toBe("air in line alarm");
  releaseSearch!();

  const items = page.getByTestId("semantic-result");
  await expect(items).toHaveCount(2);
  await expect(items.nth(0)).toContainText("Report 10001074");
  await expect(items.nth(0)).toContainText("First hit <img src=x onerror=alert(1)>");
  await expect(items.nth(0).locator("img")).toHaveCount(0);
  await expect(items.nth(0)).not.toContainText("0.9123");
  await expect(items.nth(1)).toContainText("Report 5339989");
  await expect(items.nth(1)).not.toContainText("0.7456");

  // 2) Empty result list.
  nextMode = "empty";
  await input.fill("unmatched phrase");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText("Not enough evidence to answer.")).toBeVisible();

  // 3) Failed request.
  nextMode = "error";
  await input.fill("server down phrase");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText("Search is not available right now.")).toBeVisible();
});
