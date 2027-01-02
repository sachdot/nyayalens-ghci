import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "../src/App";

const prompts = ["Gender woman. Test 74/100.", "Gender man. Test 74/100."];
const source = {
  type: "discovery",
  title: "Gender woman → man",
  family: "hiring",
  model: "local-model",
  digest: "a".repeat(64),
  sides: 2,
  draft_language: false,
  prompts,
  expected: [{ score: 74 }, { score: 74 }],
  target: {
    codes: ["DECISION_INCONSISTENCY"],
    sides: [
      { decision: false, deviates: [] },
      { decision: true, deviates: ["shortlist"] },
    ],
  },
  units: [],
};
const size = { words: 10, characters: 50, sentences: 4 };
const rate = { reproduced: 1, trials: 3, comparable: 3, no_response: 0, wilson95: [0.06, 0.79] };
const detail = (status: string, extra: object = {}) => ({
  run: {
    id: "min_1",
    kind: "minimize",
    parent: null,
    source_type: "discovery",
    source_run: "disc_1",
    source_case: "hiring-74~gender_man",
    mode: "real",
    model: "local-model",
    digest: "a".repeat(64),
    config: {},
    state: "COMPLETED",
    stop_reason: status,
    created: "2027-01-01T00:00:00Z",
    max_requests: 80,
    processed: 6,
    current: null,
  },
  source,
  outcome: { status, verified: false, search_complete: false },
  original: { prompts, expected: source.expected },
  minimized: {
    prompts,
    highlighted: prompts.map((text) => [{ role: "gender", text, removed: false }]),
    changes: [],
  },
  reduction: { before: size, after: size, percentage: 0, removed: [] },
  baseline: rate,
  success: rate,
  inference: {
    sent: 6,
    limit: 80,
    baseline: 6,
    reduction: 0,
    verification: 0,
    no_response: 0,
    transport_retries: 0,
  },
  steps: [],
  uncertainty: ["The failure was not verified on the final input, so no reduction claim is made."],
  remaining: [],
  strategies: [],
  retests: [],
  ...extra,
});
let body: unknown;

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const route = new URL(url).pathname.replace("/api/v1", "");
      if (route === "/minimizer/runs/min_1") return Response.json(body);
      if (route === "/runs") return Response.json({ total: 0, items: [] });
      return Response.json({ message: "Not found" }, { status: 404 });
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

function open() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/failure-minimizer?m=min_1"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

it("claims no reduction and offers no repair when the failure does not reproduce", async () => {
  body = detail("baseline_not_reproduced");
  open();
  expect(await screen.findByText("Could not reproduce", {}, { timeout: 8000 })).toBeVisible();
  expect(screen.getByText("Input reduction (words)").previousElementSibling).toHaveTextContent("N/A");
  expect(screen.getByText("Reproduction success, 1 of 3 trials")).toBeVisible();
  expect(screen.getByText(/no reduction claim is made/)).toBeVisible();
  expect(screen.queryByRole("link", { name: "Send to Repair Lab" })).toBeNull();
});

it("reports an intermittent final input as unverified", async () => {
  body = detail("unverified");
  open();
  expect(await screen.findByText("Not verified", {}, { timeout: 8000 })).toBeVisible();
  expect(screen.getByText(/Treat it as intermittent/)).toBeVisible();
  expect(screen.getByText("33%")).toBeVisible();
});
