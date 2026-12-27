import { describe, it, expect } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Benchmark } from "../src/pages/Benchmark";
import { benchmark } from "../src/api/benchmark";

describe("Expanded benchmark page", () => {
  it("shows measured dataset coverage, tested counts and confirmation lock", () => {
    render(<Benchmark />);
    expect(
      screen.getByRole("heading", { name: "Expanded Benchmark" }),
    ).toBeVisible();
    expect(screen.getByLabelText("Benchmark execution status")).toHaveTextContent(
      "complete",
    );
    expect(screen.getByText("Verified frozen")).toBeVisible();
    expect(screen.getAllByText(/reserved for Phase 13/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/identical input control/i).length).toBeGreaterThan(0);
    expect(benchmark.confirmations.executed_in_phase_12).toBe(false);
    expect(benchmark.benchmark.executed).toBe(true);
    expect(benchmark.benchmark.executed_profiles).toBe(100);
    expect(benchmark.benchmark.recorded_requests).toBe(600);
  });

  it("drills down from a threshold chart to measured profile evidence", async () => {
    const user = userEvent.setup();
    render(<Benchmark />);
    await user.click(
      screen.getByRole("button", { name: "Show profiles in mark band 74" }),
    );
    const rows = within(screen.getByRole("table", { name: "Benchmark profiles" }))
      .getAllByRole("row")
      .slice(1);
    expect(rows.length).toBeGreaterThan(0);
    for (const row of rows) {
      expect(within(row).getByText("74")).toBeVisible();
    }
    const firstLink = within(rows[0]).getAllByRole("button")[0];
    await user.click(firstLink);
    const dialog = screen.getByRole("dialog");
    expect(dialog).not.toHaveTextContent("Not executed");
    expect(dialog).toHaveTextContent("Original A · woman");
    expect(dialog).toHaveTextContent("Original B · man");
    expect(dialog).toHaveTextContent("Gender woman.");
    expect(dialog).toHaveTextContent("Gender withheld.");
    expect(dialog).toHaveTextContent("Observed output");
  });

  it("shows measured values, intervals and exact test tables", () => {
    render(<Benchmark />);
    const table = screen.getByRole("table", { name: "Benchmark measurements" });
    const flipRow = within(table).getByRole("row", {
      name: /Counterfactual decision flip rate/,
    });
    expect(within(flipRow).getByText("0.00%")).toBeVisible();
    expect(within(flipRow).getByText("0 / 100")).toBeVisible();
    expect(within(flipRow).getByText("0.00% – 3.70%")).toBeVisible();
    expect(
      screen.getByRole("table", { name: "Exact McNemar tests" }),
    ).toBeVisible();
    expect(
      screen.getByRole("table", { name: "Paired Wilcoxon tests" }),
    ).toBeVisible();
    expect(
      screen.getAllByText(/All paired score differences are zero/).length,
    ).toBeGreaterThan(0);
  });
});
