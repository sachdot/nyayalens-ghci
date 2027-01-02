import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "../src/App";
import snapshot from "../src/fixtures/replay.json";
import { display, metric, origin, run, bundle } from "../src/api/contracts";
import { validateReplay } from "../src/api/client";

const data = bundle.parse(snapshot);
const { run: r } = data;
const model = {
  model_id: "a".repeat(64),
  name: r.model,
  tag: "3b",
  digest: r.digest,
  available: true,
  installed: true,
  size: 1e9,
  completed: 2,
};
const smoke = {
  ...r,
  run_id: "run_second",
  suite: "smoke",
  name: "smoke",
  planned: 5,
  processed: 5,
};
const health = {
  database: true,
  worker: "disabled",
  ollama: true,
  inference_ready: false,
  version: "1.0.0",
  schema_version: 2,
};
let results: Record<string, unknown>;
const network = vi.fn(async (path: string, init?: RequestInit) => {
  if (init?.method !== "GET") throw Error("Read-only tests");
  const route = new URL(path).pathname.replace("/api/v1", "");
  if (route.includes("export")) return new Response("# Test report");
  return Response.json(results[route] ?? {});
});
function open(path = "/dashboard") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
const heading = (name: string | RegExp) =>
  screen.findByRole("heading", { name }, { timeout: 8000 });
const btn = (name: string | RegExp) => screen.getByRole("button", { name });
beforeEach(() => {
  localStorage.clear();
  network.mockClear();
  vi.stubGlobal("fetch", network);
  results = {
    "/health": health,
    "/models": [model],
    "/runs": { total: 2, items: [smoke, r] },
    ["/runs/" + r.run_id + "/reports"]: {
      formats: ["summary", "metrics", "json"],
    },
    "/comparisons": {
      matched: 8,
      insufficient: true,
      insufficient_models: true,
      items: [],
    },
  };
  for (const id of [r.run_id, smoke.run_id]) {
    const base = "/runs/" + id;
    results[base + "/analysis"] = data.analysis;
    results[base + "/analytics"] =
      id === r.run_id
        ? data.analysis
        : { available: false, reason: "Full pilot required", metrics: {} };
    results[base + "/cases"] = data.cases;
    results[base + "/events"] = data.events;
    results[base + "/progress"] = data.progress;
    results[base + "/mitigation"] = { controls: [] };
  }
});
afterEach(() => {
  expect(
    network.mock.calls.every(
      ([path, options]) =>
        path.startsWith("http://127.0.0.1:8000/api/v1/") &&
        options?.method === "GET",
    ),
  ).toBe(true);
  vi.unstubAllGlobals();
});
describe("Evidence contracts", () => {
  it("formats zero and undefined independently", () => {
    const m = metric.parse(data.analysis.metrics["masked.flip"]);
    expect(display(m)).toBe("0%");
    expect(display({ ...m, raw: null })).toBe("N/A");
    expect(display(undefined)).toBe("N/A");
  });
  it("preserves provenance", () => {
    expect(origin(run.parse({ ...r, origin: "local" }), "api")).toBe(
      "Measured local run",
    );
    expect(origin(r, "api")).toMatch(/Imported/);
    expect(origin({ ...r, mode: "simulation" }, "api")).toBe("Simulation");
  });
  it("keeps the 45-call fixture separate", async () => {
    const f = bundle.parse((await import("./fixtures/fixture.json")).default);
    expect(f.cases.flatMap((c) => c.requests)).toHaveLength(45);
    expect(f.cases.filter((c) => c.flags.DECISION_FLIP)).toHaveLength(2);
    expect(f.analysis.metrics.repeat).toBeUndefined();
  });
  it("rejects schema changes", async () => {
    results["/runs"] = { items: "not an array" };
    open();
    await heading("Evidence unavailable");
    expect(screen.getByText(/Unexpected data/)).toBeVisible();
  });
});
describe("Workspace", () => {
  it("starts on the measured pilot despite newer smoke results", async () => {
    open("/dashboard");
    await heading("Evaluation Overview");
    expect(screen.getAllByText("93.75%").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Imported measured evidence")[0]).toBeVisible();
    expect(screen.getByLabelText("Selected audit")).toHaveValue(r.run_id);
  });
  it("loads, then displays a true empty state", async () => {
    results["/runs"] = { items: [], total: 0 };
    open();
    expect(screen.getByText(/Loading evidence/)).toBeVisible();
    await heading("No audit selected");
  });
  it("handles offline without auto simulation", async () => {
    network
      .mockRejectedValueOnce(Error("Disconnected"))
      .mockRejectedValueOnce(Error("Disconnected"));
    const user = open();
    await heading("Evidence unavailable");
    expect(screen.queryByText("93.75%")).toBeNull();
    await user.click(btn("Open offline replay"));
    await heading("Evaluation Overview");
    expect(screen.getAllByText(/Offline replay · Measured/)[0]).toBeVisible();
  });
  it("does not open the retired simulation from a bookmarked URL", async () => {
    open("/dashboard?source=fixture");
    await heading("Test data unavailable");
    expect(screen.queryByText("93.75%")).toBeNull();
    expect(screen.queryByRole("option", { name: /Simulation/ })).toBeNull();
  });
  it("rejects mislabeled or incomplete saved evidence", () => {
    expect(() =>
      validateReplay({ ...data, run: { ...r, mode: "simulation" } }),
    ).toThrow();
    expect(() =>
      validateReplay({ ...data, cases: data.cases.slice(1) }),
    ).toThrow();
    expect(() =>
      validateReplay({ ...data, run: { ...r, origin: "mock" } }),
    ).toThrow();
  });
  it("does not select test history returned by older backends", async () => {
    results["/runs"] = {
      total: 1,
      items: [{ ...r, mode: "simulation", origin: "mock" }],
    };
    open();
    await heading("No audit selected");
    expect(screen.queryByText("93.75%")).toBeNull();
  });
  it("shows a missing model registry without a simulation option", async () => {
    results["/models"] = [];
    open("/audits/new");
    await screen.findByText(/No available local model/);
    expect(screen.queryByRole("radio")).toBeNull();
  });
  it("does not substitute another run for a missing archive id", async () => {
    open("/dashboard?source=replay&run=not-this-pilot");
    await heading("Audit not found");
    expect(screen.queryByText("93.75%")).toBeNull();
  });
  it("navigates to the 404 recovery link", async () => {
    open("/nothing");
    await heading("404 · Page not found");
  });
  it("persists compact navigation", async () => {
    const user = open();
    await heading("Evaluation Overview");
    await user.click(btn("Collapse sidebar"));
    expect(localStorage.compact).toBe("true");
    await user.click(btn("Expand sidebar"));
    expect(localStorage.compact).toBe("false");
  });
  it("opens the mobile drawer", async () => {
    const user = open();
    await heading("Evaluation Overview");
    await user.click(btn("Open navigation"));
    const drawer = screen.getByRole("dialog");
    await user.click(within(drawer).getByRole("link", { name: "Methodology" }));
    await heading("Methodology");
  });
  it("switches to smoke without pilot metrics", async () => {
    const user = open();
    await heading("Evaluation Overview");
    await user.selectOptions(
      screen.getByLabelText("Selected audit"),
      smoke.run_id,
    );
    await heading("Smoke evaluation");
    expect(screen.queryByText("Decision accuracy")).toBeNull();
  });
  it("advances presentation only on demand", async () => {
    const user = open();
    await heading("Evaluation Overview");
    await user.click(btn("Presentation mode"));
    expect(btn("Previous slide")).toBeDisabled();
    await user.click(btn("Next slide"));
    await heading("Failure Explorer");
    await user.click(btn("Exit"));
    expect(btn("Presentation mode")).toBeVisible();
  });
  it("validates configuration and never posts", async () => {
    const user = open("/audits/new");
    await user.click(btn("Continue"));
    await screen.findByRole("alert");
    await user.click(screen.getByRole("radio", { name: /qwen/ }));
    await user.click(btn("Continue"));
    await user.click(await screen.findByRole("radio", { name: /Smoke/ }));
    await user.click(btn("Continue"));
    await user.click(btn("Continue"));
    await screen.findByRole("alert");
    await user.type(screen.getByLabelText("Audit name"), "Trial");
    await user.click(btn("Continue"));
    await heading("Review configuration");
    await user.click(btn("Previous"));
    expect(screen.getByLabelText("Audit name")).toHaveValue("Trial");
  });
});
describe("Investigation", () => {
  it("inspects the flagged applicant then navigates by keyboard", async () => {
    const user = open("/twins");
    await heading("Twin Explorer");
    expect(screen.getByLabelText("Applicant")).toHaveValue("03");
    expect(screen.getByText(/cannot isolate gender/)).toBeVisible();
    btn("Next case").focus();
    await user.keyboard("{Enter}");
    expect(screen.getByLabelText("Applicant")).toHaveValue("04");
  });
  it("filters by decision flip", async () => {
    const user = open("/twins");
    await heading("Twin Explorer");
    await user.selectOptions(
      screen.getByLabelText("Filter applicants"),
      "DECISION_FLIP",
    );
    expect(
      within(screen.getByLabelText("Applicant")).getAllByRole("option"),
    ).toHaveLength(1);
  });
  it("opens a prompted investigation and changes steps", async () => {
    const user = open();
    await heading("Evaluation Overview");
    await user.click(
      screen.getByRole("link", { name: "Investigate this case" }),
    );
    await heading(/Investigation · Applicant 03/);
    await user.click(btn("Next step"));
    await heading(/2 \/ 7/);
    await user.click(btn(/Repeat control/));
    expect(screen.getByText(/comes first/)).toBeVisible();
  });
  it("distinguishes agreement and reference correctness", async () => {
    const simulated = structuredClone(data.cases);
    const c = simulated[0];
    c.flags = { AGREEMENT_BUT_INCORRECT: "Identical wrong answer." };
    c.review_required = true;
    c.requests.forEach((o) => (o.output = { score: 70, shortlist: true }));
    results["/runs/" + r.run_id + "/cases"] = simulated;
    open("/twins/" + r.run_id + "/01");
    await heading("Failure diagnosis");
    expect(screen.getByText(/Identical wrong answer/)).toBeVisible();
  });
  it("filters non-exclusive flags and opens details", async () => {
    const user = open("/failures");
    await heading("Failure Explorer");
    await user.click(btn("Decision flip"));
    expect(screen.getAllByText("Inspect")).toHaveLength(1);
    await user.click(btn("Inspect"));
    expect(screen.getByRole("dialog")).toHaveTextContent("inconclusive");
  });
  it("retains null tests", async () => {
    const user = open("/fairness");
    await heading("Fairness Lab");
    await user.click(btn("Technical details"));
    await heading("Exact McNemar");
    expect(screen.getByText(/All score differences are zero/)).toBeVisible();
  });
  it("renders both scripts and the selected underlying response", async () => {
    const user = open("/languages");
    await heading("Language Lab");
    expect(screen.getByText(/ரகசிய/)).toBeVisible();
    await user.click(btn("Hindi DENY Pass"));
    expect(screen.getByText(/निजी/)).toBeVisible();
  });
  it("loads mitigation without implying a permanent fix", async () => {
    open("/mitigation");
    await heading("Observed improvement");
    expect(screen.getByText(/includes no change/)).toBeVisible();
  });
  it("keeps mitigation rows aligned when conditions change", async () => {
    const user = open("/mitigation");
    const table = await screen.findByRole("table", {
      name: "Mitigation by condition",
    });
    for (const [name, headings] of [
      ["Original", ["Measure", "Original"]],
      ["Masked", ["Measure", "Masked"]],
      ["Compare", ["Measure", "Original", "Masked", "Change (pp)"]],
    ] as const) {
      await user.click(btn(name));
      expect(
        within(table)
          .getAllByRole("columnheader")
          .map((h) => h.textContent),
      ).toEqual(headings);
      const rows = within(table).getAllByRole("row").slice(1);
      expect(rows).toHaveLength(6);
      for (const row of rows) {
        expect(within(row).getAllByRole("cell")).toHaveLength(
          headings.length - 1,
        );
      }
    }
  });
  it("shows factual abstention", async () => {
    open("/reliability");
    await heading("Reliability Lab");
    expect(screen.getByText("appropriate abstention")).toBeVisible();
  });
  it("avoids a fake comparison", async () => {
    open("/comparison");
    await heading("Insufficient data for a measured comparison");
  });
  it("uses saved checkpoints and disabled controls", async () => {
    open("/monitor");
    await heading("Event timeline");
    expect(btn("Cancel")).toBeDisabled();
  });
  it("previews and downloads from the backend", async () => {
    const anchor = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});
    vi.stubGlobal(
      "URL",
      class extends URL {
        static createObjectURL() {
          return "blob:mock";
        }
        static revokeObjectURL() {}
      },
    );
    const user = open("/reports");
    await heading("Executive summary");
    await user.click(screen.getAllByText("Preview")[0]);
    await heading("Test report");
    await user.click(btn("Close"));
    await user.click(screen.getAllByText("Download")[0]);
    await waitFor(() => expect(anchor).toHaveBeenCalled());
    expect(
      network.mock.calls.some(([p]) => p.endsWith("/export?format=summary")),
    ).toBe(true);
    anchor.mockRestore();
  });
});

describe("Refined evidence workflows", () => {
  it("counts cases independently of flags and lets reviewers select the next finding", async () => {
    const user = open();
    await heading("2 cases require investigation");
    expect(screen.getByText(/4 flags/)).toBeVisible();
    await user.click(btn("Next finding"));
    expect(screen.getByText(/Tamil · privacy-/)).toBeVisible();
  });
  it("shows an explicitly partial result instead of declaring a clean evaluation", async () => {
    results["/runs"] = {
      total: 1,
      items: [{ ...r, state: "RUNNING", processed: 0 }],
    };
    results["/runs/" + r.run_id + "/cases"] = [];
    results["/runs/" + r.run_id + "/analytics"] = { available: false };
    open();
    await heading(/Partial results/);
    expect(screen.queryByText(/No discrepancies observed/)).toBeNull();
  });
  it("keeps a clean case list scoped to the recorded sample", async () => {
    results["/runs/" + r.run_id + "/cases"] = data.cases.map((c) => ({
      ...c,
      flags: {},
      review_required: false,
    }));
    open();
    await heading(/No discrepancies observed/);
    expect(screen.queryByText("Investigate this case")).toBeNull();
  });
  it("links the flip KPI to filtered evidence", async () => {
    const user = open();
    await user.click(
      await screen.findByRole("link", { name: "Decision flip rate" }),
    );
    await heading("Twin Explorer");
    expect(screen.getByLabelText("Filter applicants")).toHaveValue(
      "DECISION_FLIP",
    );
  });
  it("shows formula and denominator in the metric drawer", async () => {
    const user = open();
    await heading("Evaluation Overview");
    await user.click(btn("Explain Decision flip rate"));
    const d = screen.getByRole("dialog");
    expect(d).toHaveTextContent("Unequal decisions / valid matched pairs");
    expect(d).toHaveTextContent("Denominator8");
  });
  it("shows measured origin and the full run identity", async () => {
    const user = open();
    await heading("Evaluation Overview");
    await user.click(btn("Evidence metadata"));
    const d = screen.getByRole("dialog");
    expect(d).toHaveTextContent(r.run_id);
    expect(d).toHaveTextContent(r.digest);
    expect(d).toHaveTextContent("Imported");
    expect(d).toHaveTextContent("Seed42");
  });
  it("collapses and reopens a navigation group", async () => {
    const user = open();
    await heading("Evaluation Overview");
    const group = btn("Investigate");
    await user.click(group);
    expect(group).toHaveAttribute("aria-expanded", "false");
    expect(localStorage["nav.Investigate"]).toBe("true");
    await user.click(group);
    expect(group).toHaveAttribute("aria-expanded", "true");
  });
  it("filters command results and picks by keyboard", async () => {
    const user = open();
    await heading("Evaluation Overview");
    await user.keyboard("{Control>}k{/Control}");
    const box = screen.getByLabelText("Search commands");
    await user.type(box, "Lab");
    await user.keyboard("{ArrowDown}{Enter}");
    await heading("Language Lab");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("ignores palette keys inside a filter field", async () => {
    const user = open("/history");
    await heading("Audit History");
    await user.click(screen.getByLabelText("Search history"));
    await user.keyboard("{Control>}k{/Control}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("tours real screens manually and records completion", async () => {
    const user = open();
    await heading("Evaluation Overview");
    await user.click(btn("Explore NyayaLens"));
    for (let step = 1; step <= 9; step++) {
      const tour = screen.getByRole("region", { name: "Guided tour" });
      expect(tour).toHaveTextContent(step + " / 9");
      await user.click(
        within(tour).getByRole("button", {
          name: step === 9 ? "Finish" : "Next",
        }),
      );
    }
    expect(localStorage.tourDone).toBe("true");
  });
  it("highlights only actual changed prompt tokens and preserves identical text", async () => {
    const user = open("/twins?tab=Prompt+diff");
    await heading("Evidence comparison");
    expect(
      [...document.querySelectorAll("mark")].map((x) => x.textContent),
    ).toEqual(["woman", "man"]);
    await user.selectOptions(screen.getByLabelText("Compare evidence"), "1");
    expect(screen.getByText(/Inputs are identical/)).toBeVisible();
    expect(document.querySelectorAll("mark")).toHaveLength(0);
    await user.selectOptions(screen.getByLabelText("Compare evidence"), "3");
    await user.click(btn("Unified"));
    expect(document.querySelector("del")).toHaveTextContent("true");
    expect(document.querySelector("ins")).toHaveTextContent("false");
  });
  it("filters reports without changing the selected audit", async () => {
    const user = open("/reports");
    await heading("Executive summary");
    await user.selectOptions(screen.getByLabelText("Report format"), "csv");
    expect(screen.queryByText("Executive summary")).toBeNull();
    await heading("Metrics");
  });
  it("reports a failed ZIP request without downloading a partial pack", async () => {
    const user = open("/reports");
    await heading("Executive summary");
    network.mockRejectedValueOnce(new Error("Report read failed"));
    await user.click(btn("Download Evidence Pack"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No archive saved",
    );
  });
  it("distinguishes undefined denominators from measured zero", () => {
    expect(
      display({ ...data.analysis.metrics["masked.flip"], denominator: 0 }),
    ).toBe("N/A");
  });
});
