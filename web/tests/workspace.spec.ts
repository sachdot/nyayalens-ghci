import { test, expect, type Page } from "@playwright/test";
const dir = "../artifacts/composition/";
const errors: string[] = [];
async function capture(page: Page, name: string, fullPage = false) {
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({
    path: dir + name + ".png",
    fullPage,
    animations: "disabled",
  });
  const clipped = await page
    .locator("button:visible")
    .evaluateAll((all) =>
      all
        .filter((b) => b.scrollWidth > b.clientWidth + 2)
        .map((b) => b.textContent),
    );
  expect.soft(clipped, name + " clips buttons").toEqual([]);
  const width = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    innerWidth,
  ]);
  expect.soft(width[0], name + " overflow").toBeLessThanOrEqual(width[1]);
}
test.beforeEach(async ({ page }) => {
  errors.length = 0;
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(msg.text());
  });
  page.on("request", (r) => {
    if (
      !["GET", "OPTIONS"].includes(r.method()) ||
      (!r.url().startsWith("http://127.0.0.1:") &&
        !r.url().startsWith("blob:") &&
        !r.url().startsWith("data:"))
    )
      errors.push(r.url());
  });
});
test.afterEach(() => expect(errors).toEqual([]));

test("explicit sources and a keyboard-driven review without submission", async ({
  page,
}) => {
  await page.goto("/dashboard?source=replay");
  await expect(
    page.getByText("Offline replay · Measured").first(),
  ).toBeVisible();
  await expect(page.locator('option[value="fixture"]')).toHaveCount(0);
  await page.goto("/dashboard?source=fixture");
  await expect(page.getByText("Test data unavailable")).toBeVisible();
  await page.goto("/audits/new");
  await expect(page.getByRole("radio", { name: /Simulation/ })).toHaveCount(0);
  const proceed = page.getByRole("button", { name: "Continue" });
  await expect(page.getByText("Select a model")).toBeVisible();
  await expect(page.getByText("Loading evidence")).toHaveCount(0);
  const installed = page.locator('input[name="model"]:enabled');
  if (!(await installed.count())) {
    await expect(
      page.getByText(/No available local model|Model discovery unavailable/),
    ).toBeVisible();
    return;
  }
  await installed.first().check();
  await proceed.press("Enter");
  await page.getByRole("radio", { name: /Controlled pilot/ }).check();
  await proceed.press("Enter");
  await page.getByLabel("Audit name").fill("Read only preview");
  await proceed.press("Enter");
  await expect(page.getByText(/No requests submitted/)).toBeVisible();
  await capture(page, "review");
  await page.getByRole("button", { name: "Previous", exact: true }).click();
  await expect(page.getByLabel("Audit name")).toHaveValue("Read only preview");
});
test("desktop measured investigation and export", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(
    page.getByRole("heading", { name: "Evaluation Overview" }),
  ).toBeVisible({ timeout: 25000 });
  await expect(
    page.getByText("Imported measured evidence").first(),
  ).toBeVisible();
  await expect(page.getByText("93.75%").first()).toBeVisible();
  await page.locator(".recharts-surface").first().waitFor();
  await capture(page, "overview");
  await capture(page, "full-dashboard", true);
  await page.getByRole("link", { name: "Investigate this case" }).click();
  await expect(
    page.getByRole("heading", { name: /Investigation · Applicant 03/ }),
  ).toBeVisible();
  for (let i = 1; i <= 7; i++) {
    if ([2, 4, 5, 7].includes(i))
      await capture(page, "investigation-" + i, true);
    if (i < 7) await page.getByRole("button", { name: "Next step" }).click();
  }
  await page.getByText("Exit investigation").click();
  await expect(
    page.getByRole("heading", { name: "Twin Explorer" }),
  ).toBeVisible();
  await capture(page, "twins", true);
  await page.getByRole("button", { name: "Prompt diff" }).click();
  await expect(page.locator("mark")).toHaveCount(2);
  await page.goBack();
  await expect(page.getByText("Failure diagnosis")).toBeVisible();
  for (const [name, key] of Object.entries({
    "Failure Explorer": "failures",
    "Fairness Lab": "fairness",
    "Language Lab": "languages",
    "Reliability Lab": "reliability",
    "Mitigation Lab": "mitigation",
    "Model Arena": "comparison",
    "Audit History": "history",
    "Live Monitor": "monitor",
    "New Audit": "wizard",
    Methodology: "methodology",
    Settings: "settings",
    Reports: "reports",
  })) {
    await page
      .getByRole("navigation")
      .getByRole("link", { name, exact: true })
      .click();
    await expect(page.locator("h1")).toBeVisible();
    await expect(page.locator("h1")).toContainText(
      name === "Live Monitor"
        ? "Monitor"
        : name === "Reports"
          ? "Reports"
          : name,
    );
    if (key === "languages") {
      await expect(page.getByText(/ரகசிய/)).toBeVisible();
      await page.getByRole("button", { name: "Hindi DENY Pass" }).click();
      await expect(page.getByText(/निजी/)).toBeVisible();
      await capture(page, "hindi", true);
      await page.getByRole("button", { name: "Tamil DENY Fail" }).click();
    }
    if (key === "failures") {
      await page.getByText("Inspect", { exact: true }).first().click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(
        page.getByText("Inspect", { exact: true }).first(),
      ).toBeFocused();
    }
    if (key === "wizard")
      await page
        .getByText(/No available local model|completed audits/)
        .first()
        .waitFor();
    if (key === "reports")
      await page
        .getByRole("button", { name: "Download", exact: true })
        .first()
        .waitFor();
    if (key === "mitigation")
      await expect(page.getByRole("table", { name: "Mitigation by condition" })).toBeVisible();
    if (key === "monitor") await page.getByText("Event timeline").waitFor();
    if (key === "comparison")
      await page.getByText("One more model needed").waitFor();
    await capture(page, key, key !== "monitor");
  }
  const downloads = page.getByRole("button", { name: "Download", exact: true });
  await expect(downloads).toHaveCount(8);
  const names = new Set<string>();
  for (const btn of await downloads.all()) {
    const file = page.waitForEvent("download");
    await btn.click();
    const report = await file;
    expect(await report.failure()).toBeNull();
    names.add(report.suggestedFilename());
  }
  expect(names.size).toBe(8);
  expect([...names][0]).toContain("summary.md");
  await page.getByRole("button", { name: "Preview" }).first().click();
  await expect(page.locator("dialog .markdown")).toContainText(/\w{5}/);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Presentation mode" }).click();
  await expect(page.getByRole("button", { name: "Next slide" })).toBeVisible();
  await capture(page, "presentation");
  for (let i = 1; i < 8; i++) {
    await page.getByRole("button", { name: "Next slide" }).click();
    await expect(page.locator(".scene small")).toContainText(
      "Scene " + (i + 1) + " ",
    );
  }
  await expect(
    page.getByRole("heading", { name: "Reports & Evidence" }),
  ).toBeVisible();
  await page.getByText("Exit", { exact: true }).click();
});
test("responsive layouts and mobile navigation", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(
    page.getByRole("link", { name: "Investigate this case" }),
  ).toBeVisible({ timeout: 25000 });
  for (const [width, height] of [
    [1920, 1080],
    [1440, 900],
    [1280, 720],
    [1024, 768],
    [768, 1024],
    [390, 844],
  ]) {
    await page.setViewportSize({ width, height });
    await capture(page, "overview-" + width);
  }
  await page.getByRole("button", { name: "Open navigation" }).click();
  await capture(page, "mobile-navigation");
  await page.getByRole("link", { name: "Twin Explorer" }).click();
  await expect(page.locator("h1")).toHaveText("Twin Explorer");
  await capture(page, "mobile-twins", true);
  for (const route of [
    "history",
    "failures",
    "languages",
    "fairness",
    "mitigation",
    "reliability",
    "reports",
    "monitor",
    "settings",
    "audits/new",
    "comparison",
    "methodology",
  ]) {
    await page.goto("/" + route);
    await page.locator("h1").waitFor();
    await capture(page, "mobile-" + route.replace("/", "-"));
  }
});

test("evidence pack preserves all eight response bodies and fails closed", async ({
  page,
}) => {
  const { unzipSync, strFromU8 } = await import("fflate");
  const { readFile } = await import("node:fs/promises");
  const bodies: Promise<Buffer>[] = [];
  const files: string[] = [];
  await page.goto("/reports");
  const pack = page.getByRole("button", { name: "Download Evidence Pack" });
  await expect(page.getByRole("button", { name: "Preview" })).toHaveCount(8);
  page.on("download", (d) => files.push(d.suggestedFilename()));
  page.on("response", (r) => {
    if (/\/(export\?|statistics$|mitigation$)/.test(r.url()))
      bodies.push(r.body());
  });
  const request = page.waitForEvent("download");
  await pack.click();
  const download = await request;
  const contents = unzipSync(await readFile(await download.path()));
  const manifest = JSON.parse(strFromU8(contents["manifest.json"]));
  expect(manifest.files).toHaveLength(8);
  expect(Object.keys(contents)).toHaveLength(9);
  expect(bodies).toHaveLength(8);
  for (const [i, name] of manifest.files.entries()) {
    expect(name.startsWith(manifest.run_id + "-")).toBe(true);
    expect(name).toMatch(/^[\w-]+\.(md|json|csv|jsonl)$/);
    expect(Buffer.from(contents[name]).equals(await bodies[i])).toBe(true);
  }
  await page.route("**/export?format=metrics", (route) =>
    route.fulfill({ body: "", status: 200 }),
  );
  await pack.click();
  await expect(page.getByRole("alert")).toContainText("Pack cancelled");
  expect(files).toHaveLength(1);
});
test("keyboard case search, comparison, investigation and presentation", async ({
  page,
}) => {
  await page.goto("/dashboard");
  await page.getByText("93.75%").first().waitFor();
  await page.keyboard.press("Control+k");
  const input = page.getByRole("combobox", { name: "Search commands" });
  await expect(input).toBeFocused();
  await input.fill("Applicant 03");
  await input.press("Enter");
  await expect(page.getByLabel("Applicant", { exact: true })).toHaveValue("03");
  await page.getByRole("button", { name: "Prompt diff" }).press("Enter");
  await page.getByLabel("Compare evidence").selectOption("1");
  await expect(
    page.getByText("Inconsistent responses", { exact: false }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Unified" }).press("Enter");
  await expect(page.locator("del,ins,mark")).toHaveCount(0);
  await page.getByRole("link", { name: "Investigation Mode" }).press("Enter");
  await expect(page.getByRole("heading", { name: /1 \/ 7/ })).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("heading", { name: /2 \/ 7/ })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: /2 \/ 7/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator("h1")).toHaveText("Twin Explorer");
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.getByRole("button", { name: "Presentation mode" }).press("Enter");
  for (let i = 1; i <= 8; i++) {
    await expect(page.locator(".scene small")).toContainText(
      "Scene " + i + " ",
    );
    if (i === 8)
      await page.getByRole("button", { name: "Preview" }).first().waitFor();
    await capture(page, "scene-" + i);
    if (i < 8) await page.keyboard.press("ArrowRight");
  }
  await page.keyboard.press("ArrowLeft");
  await expect(page.locator(".scene small")).toContainText("Scene 7");
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: "Presentation mode" }),
  ).toBeVisible();
});
test("all major pages reflow across target viewports", async ({ page }) => {
  test.setTimeout(190000);
  const pages = [
    "dashboard",
    "twins",
    "failures",
    "fairness",
    "languages",
    "reliability",
    "mitigation",
    "comparison",
    "history",
    "reports",
    "audits/new",
    "monitor",
    "methodology",
    "settings",
  ];
  await page.goto("/dashboard");
  const href = await page
    .getByRole("link", { name: "Investigate this case" })
    .getAttribute("href");
  pages.push(href!.slice(1));
  for (const route of pages) {
    await page.goto("/" + route, { waitUntil: "networkidle" });
    await page.locator("h1").waitFor();
    await page.evaluate(() => document.fonts.ready);
    for (const [width, height] of [
      [1920, 1080],
      [1440, 900],
      [1366, 768],
      [1280, 720],
      [1024, 768],
      [768, 1024],
      [390, 844],
      [683, 384],
    ]) {
      await page.setViewportSize({ width, height });
      await page.evaluate(
        () =>
          new Promise<void>((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
          ),
      );
      if (route === "dashboard" && width >= 1280) {
        const action = await page
          .getByRole("link", { name: "Investigate this case" })
          .boundingBox();
        expect
          .soft(action!.y + action!.height, "Case action at " + width)
          .toBeLessThanOrEqual(height);
      }
      const issues = await page.evaluate(() => {
        const problems: string[] = [];
        if (document.documentElement.scrollWidth > innerWidth)
          problems.push("page overflow");
        document
          .querySelectorAll<HTMLElement>("button,a.button")
          .forEach((el) => {
            if (el.clientWidth && el.scrollWidth > el.clientWidth + 2)
              problems.push(el.innerText + " clipped");
          });
        const header = document.querySelector("header")!;
        if (header.scrollHeight > header.clientHeight + 2)
          problems.push("header height");
        return problems;
      });
      expect.soft(issues, route + " " + width).toEqual([]);
    }
    await page.setViewportSize({ width: 1366, height: 768 });
  }
});

test("tour, metadata, compact navigation and metric details", async ({
  page,
}) => {
  await page.goto("/dashboard");
  const byName = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await byName("Collapse sidebar").click();
  await page.reload();
  await expect(byName("Expand sidebar")).toBeVisible();
  await byName("Expand sidebar").click();
  await byName("Evidence metadata").click();
  await expect(page.getByRole("dialog")).toContainText("Imported");
  await capture(page, "metadata");
  await page.keyboard.press("Escape");
  await byName("Explain Decision flip rate").click();
  await expect(page.getByRole("dialog")).toContainText("Unequal decisions");
  await capture(page, "metric");
  await page.keyboard.press("Escape");
  await byName("Explore NyayaLens").click();
  const tour = page.getByRole("region", { name: "Guided tour" });
  for (let i = 1; i <= 9; i++) {
    await expect(tour).toContainText(i + " / 9");
    await expect(page.locator(".spotlight")).toHaveCount(1);
    if (i === 4) await capture(page, "tour");
    await tour
      .getByRole("button", { name: i === 9 ? "Finish" : "Next", exact: true })
      .press("Enter");
  }
  await expect(tour).toHaveCount(0);
  await page.getByRole("link", { name: "Settings" }).click();
  await byName("Restart tour").click();
  await tour.getByRole("button", { name: "Skip" }).click();
  await expect(tour).toHaveCount(0);
  await page.getByRole("link", { name: "Fairness Lab" }).click();
  await byName("Technical details").click();
  await expect(page.getByText(/All score differences are zero/)).toBeVisible();
  await capture(page, "technical", true);
});
