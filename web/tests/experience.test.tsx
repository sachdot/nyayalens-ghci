import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "../src/App";
import snapshot from "../src/fixtures/replay.json";
import { bundle } from "../src/api/contracts";
import { EvidenceLens } from "../src/ui/EvidenceLens";

const data = bundle.parse(snapshot);
const posts: string[] = [];
let state = "COMPLETED";

beforeEach(() => {
  localStorage.clear();
  posts.length = 0;
  state = "COMPLETED";
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const route = new URL(url).pathname.replace("/api/v1", "");
      const run = { ...data.run, origin: "local", state };
      if (init?.method === "POST") {
        posts.push(route);
        return Response.json(run);
      }
      const base = "/runs/" + data.run.run_id;
      const results: Record<string, unknown> = {
        "/health": {
          database: true,
          worker: "running",
          ollama: true,
          inference_ready: true,
          version: "1.0.0",
          schema_version: 5,
        },
        "/runs": { total: 1, items: [run] },
        [base + "/analytics"]: data.analysis,
        [base + "/cases"]: data.cases,
        [base + "/progress"]: { ...data.progress, state },
        [base + "/events"]: data.events,
      };
      return route in results
        ? Response.json(results[route])
        : Response.json({ message: "Not found" }, { status: 404 });
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

function open(path: string) {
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

describe("Introduction", () => {
  it("is the root page and reports only archived, measured figures", async () => {
    open("/");
    await heading("Can you trust the answers AI gives?");
    await heading("One applicant. Same score. Two answers.");
    // Values come from the archived pilot, not from copy.
    expect(screen.getAllByText("1 / 8").length).toBeGreaterThan(0);
    expect(screen.getByText("15 / 16")).toBeVisible();
    expect(
      screen.getByRole("link", { name: "View an Investigation" }),
    ).toHaveAttribute(
      "href",
      `/investigation/${data.run.run_id}/03?source=replay`,
    );
    for (const link of screen.getAllByRole("link", { name: "Open dashboard" }))
      expect(link).toHaveAttribute("href", "/dashboard");
  });
  it("keeps root links that name evidence pointing at the workspace", async () => {
    open("/?source=replay");
    await heading("Evaluation Overview");
  });
});

it("traces a changed field between the two prompts with the keyboard", async () => {
  render(
    <EvidenceLens>
      <pre>
        Gender <mark className="left">woman</mark>
      </pre>
      <pre>
        Gender <mark className="right">man</mark>
      </pre>
    </EvidenceLens>,
  );
  const user = userEvent.setup();
  await user.tab();
  expect(screen.getByText("woman", { selector: "mark" })).toHaveClass("lensOn");
  expect(screen.getByText("man", { selector: "mark" })).toHaveClass("lensOn");
  expect(screen.getByText("Gender", { selector: "strong" })).toBeVisible();
  await user.keyboard("{Escape}");
  expect(screen.getByText("man", { selector: "mark" })).not.toHaveClass("lensOn");
});

it("offers lifecycle controls only when they apply, and confirms cancelling", async () => {
  state = "RUNNING";
  const user = open("/monitor?run=" + data.run.run_id);
  await heading("Live Monitor");
  const pause = await screen.findByRole("button", { name: "Pause" });
  await vi.waitFor(() => expect(pause).toBeEnabled());
  expect(screen.getByRole("button", { name: "Resume" })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(posts).toEqual([]);
  await user.click(screen.getByRole("button", { name: "Cancel audit" }));
  await vi.waitFor(() =>
    expect(posts).toEqual([`/runs/${data.run.run_id}/cancel`]),
  );
});
