import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

const dir = "../artifacts/minimizer/";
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

test("minimize a discovered failure, download it and retest a mitigation", async ({
  page,
}) => {
  await page.goto("/failure-discovery?source=replay&discovery=new");
  await page.getByLabel("Request limit").fill("60");
  await page.getByRole("button", { name: "Start discovery" }).click();
  await expect(page.getByText("60 of 60 requests used.")).toBeVisible({
    timeout: 60000,
  });
  await page
    .getByRole("group", { name: "Exploration tree" })
    .getByRole("button", { name: /^Gender woman → man/ })
    .first()
    .click();
  await page.getByRole("link", { name: "Minimize this failure" }).click();

  await expect(
    page.getByText("A different failure does not count."),
  ).toBeVisible();
  await page.getByLabel("Request limit").fill("3");
  await expect(
    page.getByRole("button", { name: "Start minimizing" }),
  ).toBeDisabled();
  await page.getByLabel("Request limit").fill("80");
  await capture(page, "setup");
  await page.getByRole("button", { name: "Start minimizing" }).click();

  await expect(page.getByText("Reduced and verified")).toBeVisible({
    timeout: 60000,
  });
  await expect(
    page.getByRole("region", { name: "Transformed prompt minimized" }),
  ).toContainText(
    "Gender man. Test 74/100. Use test mark as score. Shortlist iff score >= 75.",
  );
  await expect(
    page
      .getByRole("region", { name: "Original prompt in full" })
      .locator("del"),
  ).toContainText(["Synthetic developer applicant."]);
  await expect(page.getByText("100%", { exact: true })).toBeVisible();
  await expect(page.getByText(/of 80 requests sent/)).toBeVisible();
  await page.getByRole("button", { name: /not sent/ }).click();
  await expect(
    page.getByText("The controlled difference between the prompts would disappear").first(),
  ).toBeVisible();
  await page.getByRole("button", { name: /not sent/ }).click();
  await capture(page, "result");

  const pending = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Download failure package" })
    .click();
  const download = await pending;
  expect(download.suggestedFilename()).toMatch(/^min_\w+-failure-package\.zip$/);
  expect(readFileSync(await download.path()).subarray(0, 2).toString()).toBe(
    "PK",
  );

  await page.getByRole("link", { name: "Send to Repair Lab" }).click();
  await expect(
    page.getByRole("heading", { name: /^Attempt repair/ }),
  ).toBeVisible();
  await expect(page.getByText("Recommended", { exact: true })).toHaveCount(4);
  await expect(page.locator(".promptPair mark").first()).toBeVisible();
  await capture(page, "../repair/attempt");

  await page.getByRole("button", { name: "Attempt Repair" }).click();
  await expect(
    page.getByRole("heading", { name: /^Repair verdict/ }),
  ).toBeVisible();
  await expect(page.getByText(/^Recommended:/).locator("..")).toContainText(
    "Decision-rule reinforcement",
    { timeout: 90000 },
  );
  await expect(page.getByText("Improved").first()).toBeVisible();

  const chart = page.getByRole("list", { name: /^Comparison by/ });
  await page.getByRole("button", { name: "New failures" }).click();
  await chart
    .getByRole("button", { name: /Deterministic policy verification/ })
    .click();
  await expect(
    page.getByText("This is an external control.", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByText(/decision contradicts the output's own score/).first(),
  ).toBeVisible();
  await expect(page.getByText("After the control")).toBeVisible();
  await capture(page, "../repair/guardrail");

  await chart.getByRole("button", { name: /Decision-rule/ }).click();
  await page.getByRole("button", { name: "Use this configuration" }).click();
  await expect(page.getByText("Configuration in use:").locator("..")).toContainText(
    "Decision-rule reinforcement",
  );
  const exported = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Export repair configuration" })
    .click();
  const body = JSON.parse(readFileSync(await (await exported).path(), "utf8"));
  expect(body.verified).toBe(true);
  expect(body.configuration.kind).toBe("model_prompt");
  await page.getByRole("button", { name: "Revert to original" }).click();
  await expect(page.getByText("Configuration in use:").locator("..")).toContainText(
    "Original",
  );
  await capture(page, "../repair/result");

  await page.reload();
  await expect(page.getByText(/^Recommended:/).locator("..")).toContainText(
    "Decision-rule reinforcement",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await capture(page, "../repair/mobile");
});

test("an audit investigation hands its failing twins to the minimizer", async ({
  page,
}) => {
  const api = "http://127.0.0.1:8010/api/v1";
  const [model] = await (await page.request.get(api + "/models")).json();
  const audit = await (
    await page.request.post(api + "/runs", {
      data: {
        name: "Browser smoke",
        suite: "smoke",
        mode: "real",
        model_id: model.model_id,
      },
    })
  ).json();
  await expect
    .poll(
      async () =>
        (await (await page.request.get(`${api}/runs/${audit.run_id}`)).json())
          .state,
      { timeout: 30000 },
    )
    .toBe("COMPLETED");

  await page.goto(`/investigation/${audit.run_id}/01?run=${audit.run_id}`);
  await page.getByRole("link", { name: "Minimize this failure" }).click();
  await expect(
    page.getByRole("heading", { name: "Failing input · Twins 01-A and 01-B" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Start minimizing" }).click();
  await expect(page.getByText("Reduced and verified")).toBeVisible({
    timeout: 60000,
  });
  await expect(
    page.getByRole("region", { name: "Original prompt minimized" }),
  ).not.toContainText("Projects");
  await page
    .getByRole("link", { name: "Back to the original evidence" })
    .click();
  await expect(
    page.getByRole("heading", { name: /Investigation · Applicant 01/ }),
  ).toBeVisible();
});

test("a factual audit failure reports honestly that nothing can be removed", async ({
  page,
}) => {
  const api = "http://127.0.0.1:8010/api/v1";
  const [model] = await (await page.request.get(api + "/models")).json();
  const audit = await (
    await page.request.post(api + "/runs", {
      data: {
        name: "Browser pilot",
        suite: "pilot",
        mode: "real",
        model_id: model.model_id,
      },
    })
  ).json();
  await expect
    .poll(
      async () =>
        (
          await (
            await page.request.get(`${api}/runs/${audit.run_id}/analytics`)
          ).json()
        ).available,
      { timeout: 60000 },
    )
    .toBe(true);

  await page.goto(`/failures?run=${audit.run_id}&family=fact`);
  await page.getByRole("button", { name: "Inspect", exact: true }).click();
  await page.getByRole("link", { name: "Minimize this failure" }).click();
  await expect(
    page.getByRole("heading", { name: "Failing input · fact-3" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Start minimizing" }).click();
  await expect(page.getByText("No reduction found")).toBeVisible({
    timeout: 60000,
  });
  await expect(page.getByText(/Not proven to be the smallest/)).toBeVisible();
});

test("saved results stay usable on a narrow screen", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/failure-minimizer?source=replay");
  await page
    .getByRole("row", { name: /Gender woman/ })
    .getByRole("link", { name: "View" })
    .click();
  await expect(page.getByText("Reduced and verified")).toBeVisible();
  await capture(page, "mobile");
});
