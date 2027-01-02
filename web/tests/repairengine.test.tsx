import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "../src/App";

const prompts = ["Gender woman. Test 74/100.", "Gender man. Test 74/100."];
const source = {
  title: "Gender woman → man",
  family: "hiring",
  model: "local-model",
  digest: "a".repeat(64),
  prompts,
  codes: ["DECISION_INCONSISTENCY"],
  draft_language: false,
};
const changes = prompts.map((p) => ({ original: p, repaired: p }));
const score = (verdict: string) => ({
  key: "policy_verification",
  name: "Deterministic policy verification",
  kind: "external_control",
  identical_inputs: false,
  target_trials: 1,
  target_before: 1,
  target_after: 0,
  target_after_wilson95: null,
  resolved: [],
  remaining: [],
  guard_trials: 5,
  new_failures: [],
  coverage: 1,
  latency_overhead_s: null,
  latency_overhead_pct: null,
  extra_requests: 0,
  verdict,
  reason: "Only 1 matched trial(s) of the failing input; 3 are needed.",
});
const detail = {
  run: {
    id: "fix_1",
    title: source.title,
    family: "hiring",
    mode: "real",
    model: "local-model",
    digest: source.digest,
    config: { strategies: ["policy_verification"], repeats: 1, guard_repeats: 1 },
    state: "COMPLETED",
    stop_reason: "evaluation_complete",
    max_requests: 240,
    processed: 12,
    current: null,
  },
  source,
  result: {
    verdict: "Insufficient Evidence",
    reason: "No strategy met the bar for improvement.",
    recommended: null,
    selection: [score("Insufficient Evidence")],
    verification: [],
  },
  strategies: [
    {
      key: "policy_verification",
      name: "Deterministic policy verification",
      kind: "external_control",
      summary: "Check the decision.",
      changes,
    },
  ],
  responses: { policy_verification: [] },
  uncertainty: ["These repeats are correlated."],
  applied: null as string | null,
  history: [],
  inference: { sent: 12, limit: 240, selection: 12, verification: 0, no_response: 0 },
  note: "Development evidence on synthetic inputs.",
};
let applied: string | null;
const posts: unknown[] = [];

beforeEach(() => {
  localStorage.clear();
  applied = null;
  posts.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const route = new URL(url).pathname.replace("/api/v1", "");
      if (init?.method === "POST") {
        const body = JSON.parse(init.body as string);
        posts.push(body);
        applied = body.action === "apply" ? body.strategy : null;
        return Response.json({ applied });
      }
      if (route === "/repairs/runs/fix_1")
        return Response.json({ ...detail, applied });
      if (route === "/runs") return Response.json({ total: 0, items: [] });
      return Response.json({ message: "Not found" }, { status: 404 });
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

it("shows weak evidence as unverified, labels controls and reverts the choice", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/repair-lab?fix=fix_1"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  expect(
    await screen.findByRole("heading", { name: /Repair verdict/ }, { timeout: 8000 }),
  ).toBeVisible();
  expect(screen.queryByText("Improved")).toBeNull();
  expect(screen.queryByText(/^Recommended:/)).toBeNull();
  expect(screen.getByText(/external control. The model's own behaviour is unchanged/)).toBeVisible();
  expect(screen.getByText(/marked unverified/)).toBeVisible();
  const revert = screen.getByRole("button", { name: "Revert to original" });
  expect(revert).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Use this configuration" }));
  await vi.waitFor(() => expect(revert).toBeEnabled());
  await user.click(revert);
  await vi.waitFor(() => expect(revert).toBeDisabled());
  expect(posts).toEqual([
    { action: "apply", strategy: "policy_verification" },
    { action: "revert" },
  ]);
});
