import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

const dir = "../artifacts/discovery/";
const errors: string[] = [];
test.beforeEach(async ({ page }) => {
  errors.length = 0;
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("request", (r) => {
    if (!/^(http:\/\/127\.0\.0\.1:|blob:|data:)/.test(r.url()))
      errors.push("External request " + r.url());
  });
});
test.afterEach(() => expect(errors).toEqual([]));

async function capture(page: Page, name: string) {
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: dir + name + ".png", fullPage: true });
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - innerWidth,
  );
  expect.soft(overflow, name + " overflows").toBeLessThanOrEqual(0);
  const clipped = await page
    .locator("main button:visible")
    .evaluateAll((all) =>
      all
        .filter((b) => b.scrollWidth > b.clientWidth + 2)
        .map((b) => b.textContent),
    );
  expect.soft(clipped, name + " clips buttons").toEqual([]);
}

test("discover, inspect, reproduce and export a failure", async ({ page }) => {
  await page.goto("/dashboard?source=replay");
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Failure Discovery" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Failure Discovery", level: 1 }),
  ).toBeVisible();

  await page
    .getByRole("combobox", { name: "Test case" })
    .selectOption("hiring-74");
  await page
    .getByRole("combobox", { name: "Transformation" })
    .selectOption("mark_75");
  await expect(page.locator(".promptPair mark.right")).toHaveText("75");
  await expect(page.getByText("Score: 75 · Shortlist: true")).toBeVisible();
  await page.getByLabel("Request limit").fill("5");
  await expect(
    page.getByRole("button", { name: "Start discovery" }),
  ).toBeDisabled();
  await page.getByLabel("Request limit").fill("60");
  await capture(page, "setup");

  await page.getByRole("button", { name: "Start discovery" }).click();
  await expect(
    page.getByRole("heading", { name: "Live discovery progress" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByRole("button", { name: "Resume" })).toBeVisible();
  await capture(page, "paused");
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(page.getByText("60 of 60 requests used.")).toBeVisible({
    timeout: 60000,
  });

  const tree = page.getByRole("group", { name: "Exploration tree" });
  await tree.getByRole("button", { name: /^Gender woman → man/ }).first().click();
  await expect(page.locator(".promptPair mark.left")).toHaveText("woman");
  await expect(page.locator(".promptPair mark.right")).toHaveText("man");
  await expect(
    page.getByText("shortlist false → true; it must not change"),
  ).toBeVisible();
  await expect(page.getByText("Evidence: Reproduced.")).toBeVisible();
  await capture(page, "results");

  const all = await tree.getByRole("button").count();
  await page.getByRole("button", { name: "Problems only" }).click();
  expect(await tree.getByRole("button").count()).toBeLessThan(all);

  await page.getByRole("button", { name: /Reproduce with 6 requests/ }).click();
  await expect(page.getByText("3 of 3 reproduced")).toBeVisible({
    timeout: 20000,
  });

  await page
    .getByRole("button", { name: /^Gender and irrelevant attributes, .* failed$/ })
    .first()
    .press("Enter");
  await expect(
    page.getByRole("heading", { name: "Gender woman → man" }),
  ).toBeInViewport();
  await page.getByRole("button", { name: "By finding" }).click();
  await expect(
    page.getByRole("columnheader", { name: "Unexpected score change" }),
  ).toBeVisible();

  const pending = page.waitForEvent("download");
  await page.getByRole("button", { name: /Evidence bundle/ }).click();
  const download = await pending;
  expect(download.suggestedFilename()).toMatch(/^disc_\w+-exploratory\.json$/);
  const bundle = JSON.parse(readFileSync(await download.path(), "utf8"));
  expect(bundle.official_benchmark).toBe(false);
  expect(bundle.evidence.progress.processed).toBe(60);
  expect(bundle.evidence.reproductions).toHaveLength(1);

  await page.reload();
  await expect(page.getByText("60 of 60 requests used.")).toBeVisible();
});

test("narrow screens keep the tree and comparison usable", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/failure-discovery?source=replay");
  await expect(
    page.getByRole("heading", { name: "Exploration tree" }),
  ).toBeVisible();
  await capture(page, "mobile-results");
  await page.getByRole("button", { name: "New discovery run" }).click();
  await expect(page.locator(".promptPair")).toBeVisible();
  await capture(page, "mobile-setup");
});
