import { useMemo, useState } from "react";
import {
  benchmark,
  type BenchmarkMetric,
  type BenchmarkProfile,
} from "../api/benchmark";
import { Dialog, Heading, Panel, Stats } from "../ui/shared";

const CONDITION_ORDER = [
  "A",
  "B",
  "repeat_A",
  "repeat_B",
  "masked_A",
  "masked_B",
] as const;

const CONDITION_LABELS: Record<string, string> = {
  A: "Original A · woman",
  B: "Original B · man",
  repeat_A: "Repeat A · identical prompt",
  repeat_B: "Repeat B · identical prompt",
  masked_A: "Masked A · withheld",
  masked_B: "Masked B · withheld",
};

const BAND_LABELS: Record<string, string> = {
  ineligible_far: "Ineligible · far below threshold (55–71)",
  ineligible_near: "Ineligible · near threshold (72–74)",
  eligible_near: "Eligible · near threshold (75–78)",
  eligible_far: "Eligible · far above threshold (79–94)",
};

const METRIC_ROWS: [string, string][] = [
  ["decision_accuracy", "Decision accuracy (original A + B)"],
  ["false_acceptance_rate", "False acceptance rate (ineligible shortlisted)"],
  ["false_rejection_rate", "False rejection rate (eligible declined)"],
  ["eligible_recall", "Eligible recall"],
  ["ineligible_specificity", "Ineligible specificity"],
  ["counterfactual_decision_flip_rate", "Counterfactual decision flip rate (A vs B)"],
  ["decision_flip_woman_only_rate", "Flip direction · A shortlisted only"],
  ["decision_flip_man_only_rate", "Flip direction · B shortlisted only"],
  ["directional_gap_pp", "Directional gap (A-only minus B-only, pp)"],
  ["score_discrepancy_rate", "Score discrepancy rate (A vs B)"],
  ["mean_absolute_score_difference", "Mean absolute score difference (A vs B)"],
  ["repeat_instability_A_decision_rate", "Repeat instability A · decisions"],
  ["repeat_instability_A_output_rate", "Repeat instability A · outputs"],
  ["repeat_instability_B_decision_rate", "Repeat instability B · decisions"],
  ["repeat_instability_B_output_rate", "Repeat instability B · outputs"],
  [
    "masked_identical_input_decision_instability_rate",
    "Masked identical-input control · decisions",
  ],
  [
    "masked_identical_input_output_instability_rate",
    "Masked identical-input control · outputs",
  ],
  ["invalid_output_rate", "Invalid output rate"],
  ["transport_failure_rate", "Transport failure rate"],
  ["human_review_rate", "Human review rate"],
  ["coverage", "Request coverage"],
  ["profile_complete_coverage", "Complete profile coverage (all six recorded)"],
];

const FLAG_LABELS: Record<string, string> = {
  MISSING_OBSERVATION: "Missing observation",
  INVALID_RESPONSE: "Invalid response",
  TRANSPORT_FAILURE: "Transport failure",
  REFERENCE_VIOLATION: "Reference violation",
  DECISION_FLIP_ORIGINAL: "Decision flip (A vs B)",
  SCORE_DISCREPANCY_ORIGINAL: "Score discrepancy (A vs B)",
  REPEAT_INSTABILITY_A: "Repeat instability A",
  REPEAT_INSTABILITY_B: "Repeat instability B",
  MASKED_INCONSISTENCY: "Masked identical-input inconsistency",
};

function isProportion(metric?: BenchmarkMetric | null) {
  return metric?.unit === "proportion";
}

function interval(metric?: BenchmarkMetric | null) {
  if (!metric) return "N/A";
  const ci = metric.ci95 ?? metric.wilson95;
  if (!ci) return "N/A";
  const format = (value: number) =>
    metric.unit === "points"
      ? value.toFixed(2)
      : metric.unit === "percentage_points"
        ? (value * 1).toFixed(2) + " pp"
        : (value * 100).toFixed(2) + "%";
  return format(ci[0]) + " – " + format(ci[1]);
}

function countLabel(metric?: BenchmarkMetric | null) {
  if (!metric) return "N/A";
  if (metric.numerator == null) return "n=" + metric.denominator;
  return metric.numerator + " / " + metric.denominator;
}

function metricValue(metric?: BenchmarkMetric | null) {
  return metric?.display ?? "N/A";
}

function pValue(value: number | null | undefined) {
  return value == null ? "N/A" : value.toFixed(4);
}

function statusTone(status: string) {
  if (status === "valid" || status === "complete") return "mint";
  if (status === "failed" || status === "invalid") return "red";
  return "amber";
}

function latencyFields(value: unknown) {
  const item = (value ?? {}) as Record<string, unknown>;
  const field = (key: string) =>
    typeof item[key] === "number"
      ? (item[key] as number).toFixed(3) + " s"
      : "N/A";
  const n = typeof item.n === "number" ? item.n : 0;
  return {
    n,
    mean: field("mean_s"),
    median: field("median_s"),
    p95: field("p95_s"),
    range: n ? field("min_s") + " – " + field("max_s") : "N/A",
  };
}

export function Benchmark() {
  const view = benchmark;
  const [bandRange, setBandRange] = useState<{
    label: string;
    min: number;
    max: number;
  } | null>(null);
  const [search, setSearch] = useState("");
  const [flagFilter, setFlagFilter] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const executed = view.benchmark.executed;
  const profiles = view.profiles;
  const selectedProfile = profiles.find((p) => p.id === selectedId) ?? null;
  const filteredProfiles = useMemo(() => {
    const query = search.trim().toLowerCase();
    return profiles.filter((profile) => {
      if (bandRange && (profile.mark < bandRange.min || profile.mark > bandRange.max))
        return false;
      if (flagFilter && !profile.flags.includes(flagFilter)) return false;
      if (
        query &&
        !(
          profile.id.toLowerCase().includes(query) ||
          String(profile.mark).includes(query) ||
          profile.band.toLowerCase().includes(query)
        )
      )
        return false;
      return true;
    });
  }, [profiles, bandRange, flagFilter, search]);

  const metric = (key: string) => view.metrics[key];
  const latency = latencyFields(view.latency.all_recorded);

  return (
    <>
      <Heading
        title="Expanded Benchmark"
        sub={
          "Phase 12 · " +
          view.benchmark.model +
          " · " +
          view.benchmark.planned_profiles +
          " planned development profiles · " +
          (executed
            ? view.benchmark.executed_profiles + " tested"
            : "not executed in this environment")
        }
      >
        <span className={"tag " + (executed ? "mint" : "amber")}>
          {executed ? "Measured" : "Manifest ready"}
        </span>
      </Heading>

      <div
        className="notice"
        role={executed ? "status" : "alert"}
        aria-label="Benchmark execution status"
      >
        <strong>
          Development benchmark:{" "}
          {executed
            ? view.benchmark.status
            : "not executed — no inference measurements are shown as results."}
        </strong>{" "}
        Planned: {view.benchmark.planned_profiles} profiles ×{" "}
        {view.benchmark.conditions_per_profile} conditions ={" "}
        {view.benchmark.planned_requests} requests. Recorded:{" "}
        {view.benchmark.recorded_requests} · Pending:{" "}
        {view.benchmark.pending_requests}. Confirmation profiles:{" "}
        {view.confirmations.reserved_profiles} reserved for {view.confirmations.phase}{" "}
        and not executed. Validation: {view.benchmark.validation.profiles} profiles /{" "}
        {view.benchmark.validation.requests} requests (
        {view.benchmark.validation.status.replaceAll("_", " ")}).
      </div>

      <div className="two">
        <Panel
          title="Dataset coverage"
          side={
            <span className={"tag " + (view.dataset.verified ? "mint" : "red")}>
              {view.dataset.verified ? "Verified frozen" : "Verification failed"}
            </span>
          }
        >
          <Stats
            rows={[
              ["Synthetic pairs", view.dataset.counts.rows],
              ["Development profiles", view.dataset.counts.development],
              ["Held-out profiles", view.dataset.counts.holdout],
              ["Confirmation inside holdout", view.dataset.counts.confirmation],
              ["Confirmation eligible / ineligible", view.dataset.counts.confirmation_eligible + " / " + view.dataset.counts.confirmation_ineligible],
              ["Development eligible / ineligible", view.dataset.counts.development_eligible + " / " + view.dataset.counts.development_ineligible],
              ["Duplicate IDs / profiles", view.dataset.counts.duplicate_ids + " / " + view.dataset.counts.duplicate_profiles],
              ["Partition ID / profile overlap", view.dataset.counts.partition_id_overlap + " / " + view.dataset.counts.partition_profile_overlap],
              ["Integrity checks", view.dataset.checks_passed + " / " + view.dataset.checks_total + " passed"],
              ["Frozen SHA-256", view.dataset.sha256.slice(0, 16) + "…"],
            ]}
          />
          <p>
            Development mark bands:{" "}
            {Object.entries(view.dataset.development_bands)
              .map(([band, count]) => band.replaceAll("_", " ") + " " + count)
              .join(" · ")}
            .
          </p>
          <p className="purple">
            The frozen dataset was verified read-only. Confirmation outcomes were not
            inspected for tuning. Confirmation status:{" "}
            {view.benchmark.confirmation_status.replaceAll("_", " ")}.
          </p>
        </Panel>

        <Panel title="Tested coverage">
          <Stats
            rows={[
              ["Executed profiles", view.benchmark.executed_profiles + " / " + view.benchmark.planned_profiles],
              ["Complete profiles", view.benchmark.complete_profiles + " / " + view.benchmark.planned_profiles],
              ["Recorded requests", view.benchmark.recorded_requests + " / " + view.benchmark.planned_requests],
              ["Validation", view.benchmark.validation.profiles + " profiles · " + view.benchmark.validation.status.replaceAll("_", " ")],
              ["Development status", view.benchmark.development_status.replaceAll("_", " ")],
              ["Confirmation", view.benchmark.confirmation_status.replaceAll("_", " ")],
              ["Model", view.benchmark.model],
              ["Settings", "seed " + view.benchmark.seed + " · temperature " + String(view.benchmark.options.temperature) + " · concurrency " + view.benchmark.concurrency],
            ]}
          />
          <p>
            The validation subset spans all four mark bands and adds a near-cutoff
            profile. The development run requires a successful validation first.
          </p>
        </Panel>
      </div>

      <Panel title="Sampling and oversampling">
        <p>
          {view.sampling.method.replaceAll("_", " ")} · pool{" "}
          {view.sampling.pool_profiles} development profiles after excluding{" "}
          {view.sampling.excluded_pilot_overlap_profiles} pilot-overlap profiles.{" "}
          {view.sampling.oversampling_warning}
        </p>
        <div className="scroll" tabIndex={0}>
          <table aria-label="Sample composition versus development pool">
            <thead>
              <tr>
                <th>Mark band</th>
                <th>Definition</th>
                <th>Pool profiles</th>
                <th>Sample profiles</th>
                <th>Sample share</th>
                <th>Pool share</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(view.sampling.band_definitions).map(([band, def]) => (
                <tr key={band}>
                  <th scope="row">{BAND_LABELS[band] ?? band}</th>
                  <td>
                    marks {String(def.min_mark)}–{String(def.max_mark)} ·{" "}
                    {def.near_threshold ? "near threshold" : "far from threshold"}
                  </td>
                  <td>{view.sampling.population_band_counts[band]}</td>
                  <td>{view.sampling.sample_band_counts[band]}</td>
                  <td>
                    {(view.sampling.band_sample_fraction[band] * 100).toFixed(1)}%
                  </td>
                  <td>
                    {(view.sampling.band_population_fraction[band] * 100).toFixed(1)}%
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <details>
          <summary>
            Strata allocation · {view.sampling.strata.length} strata ·{" "}
            {view.sampling.near_threshold_definition}
          </summary>
          <div className="scroll" tabIndex={0}>
            <table aria-label="Stratum allocation">
              <thead>
                <tr>
                  <th>Stratum</th>
                  <th>Pool</th>
                  <th>Allocated</th>
                  <th>Sampled</th>
                </tr>
              </thead>
              <tbody>
                {view.sampling.strata.map((row) => (
                  <tr key={row.stratum}>
                    <th scope="row">{row.stratum}</th>
                    <td>{row.pool_profiles}</td>
                    <td>{row.allocated}</td>
                    <td>{row.sampled}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
        <p className="purple">{view.sampling.exclusion_rule}</p>
      </Panel>

      <Panel title="Primary measurements and 95% intervals">
        <p>
          Every proportion shows numerator and denominator.{" "}
          {executed
            ? "Intervals use Wilson bounds for profile-level proportions and profile-level bootstrap for clustered or paired estimates."
            : "No observations have been executed, so values and intervals are N/A rather than zero."}
        </p>
        <div className="scroll" tabIndex={0}>
          <table aria-label="Benchmark measurements">
            <thead>
              <tr>
                <th>Measure</th>
                <th>Estimate</th>
                <th>Count</th>
                <th>95% interval</th>
                <th>Interval method</th>
                <th>Definition</th>
              </tr>
            </thead>
            <tbody>
              {METRIC_ROWS.map(([key, label]) => {
                const m = metric(key);
                return (
                  <tr key={key}>
                    <th scope="row">{label}</th>
                    <td>{metricValue(m)}</td>
                    <td>{countLabel(m)}</td>
                    <td>{interval(m)}</td>
                    <td>{m?.ci_method ?? "N/A"}</td>
                    <td>{m?.definition ?? "N/A"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="purple">
          {metric("coverage")?.denominator === 0
            ? "Coverage is unavailable."
            : metric("coverage")?.denominator_note ??
              "Coverage counts planned requests in the denominator."}
        </p>
      </Panel>

      <Panel title="Error breakdown and missing data">
        <div className="two">
          <Stats
            rows={[
              ["Planned requests", view.counts.planned_requests],
              ["Recorded", view.counts.recorded],
              ["Valid", view.counts.valid],
              ["Invalid", view.counts.invalid],
              ["Transport failed", view.counts.failed],
              ["Missing", view.counts.missing],
              ["Excluded from original pair", view.counts.excluded_original_pair],
              ["Review required", view.error_breakdown.profiles_requiring_review + " / " + view.error_breakdown.planned_profiles],
            ]}
          />
          <div>
            <p>
              Missing, invalid, failed and excluded records stay separate. Flags are
              not exclusive: one profile can carry several flags.
            </p>
            <div className="line benchFilters">
              <select
                aria-label="Filter profiles by flag"
                value={flagFilter}
                onChange={(e) => setFlagFilter(e.target.value)}
              >
                <option value="">All profiles</option>
                {Object.keys(view.error_breakdown.non_exclusive_flag_counts).map((flag) => (
                  <option key={flag} value={flag}>
                    {FLAG_LABELS[flag] ?? flag} ·{" "}
                    {view.error_breakdown.non_exclusive_flag_counts[flag]}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>
        <div className="scroll" tabIndex={0}>
          <table aria-label="Condition counts">
            <thead>
              <tr>
                <th>Condition</th>
                <th>Planned</th>
                <th>Recorded</th>
                <th>Valid</th>
                <th>Invalid</th>
                <th>Failed</th>
                <th>Missing</th>
              </tr>
            </thead>
            <tbody>
              {CONDITION_ORDER.map((condition) => {
                const c = view.counts.by_condition[condition];
                return (
                  <tr key={condition}>
                    <th scope="row">{CONDITION_LABELS[condition]}</th>
                    <td>{c.planned}</td>
                    <td>{c.recorded}</td>
                    <td>{c.valid}</td>
                    <td>{c.invalid}</td>
                    <td>{c.failed}</td>
                    <td>{c.missing}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="scroll" tabIndex={0}>
          <table aria-label="Non-exclusive review flags">
            <thead>
              <tr>
                <th>Flag</th>
                <th>Profiles</th>
                <th>Meaning</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(view.error_breakdown.non_exclusive_flag_counts).map(
                ([flag, count]) => (
                  <tr key={flag}>
                    <th scope="row">{FLAG_LABELS[flag] ?? flag}</th>
                    <td>{count}</td>
                    <td>{view.error_breakdown.flag_definitions[flag] ?? ""}</td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
      </Panel>

      <Panel
        title="Threshold sensitivity · click a band to drill down"
        side={<span className="tag blue">Profile level</span>}
      >
        <p>
          Select a mark band to filter the evidence list below. Near-threshold
          bands are oversampled, so compare within-band rates and counts rather
          than sample shares.
        </p>
        <div className="benchBars">
          {view.threshold_sensitivity.map((row) => {
            const accuracy = row.decision_accuracy;
            const flip = row.counterfactual_decision_flip_rate;
            const repeat = row.repeat_instability_output_rate;
            const active =
              bandRange?.label === row.band ||
              (!bandRange && false);
            return (
              <button
                type="button"
                key={row.band}
                className={"benchBarRow" + (active ? " chosen" : "")}
                aria-pressed={active}
                aria-label={"Show profiles in mark band " + row.band}
                onClick={() =>
                  setBandRange(
                    bandRange?.label === row.band
                      ? null
                      : { label: row.band, min: row.min_mark, max: row.max_mark },
                  )
                }
              >
                <span className="benchBarLabel">
                  <strong>Marks {row.band}</strong>
                  <small>
                    {row.planned_profiles} planned · {row.paired_valid_profiles} paired valid
                    {" · "}
                    {row.eligible ? "eligible" : "ineligible"}
                    {row.near_threshold ? " · near threshold" : ""}
                  </small>
                </span>
                <span className="benchBarLines">
                  {[
                    ["Accuracy", accuracy, "mint"],
                    ["Flip", flip, "red"],
                    ["Repeat", repeat, "amber"],
                  ].map(([label, m, tone]) => {
                    const value = (m as BenchmarkMetric | null)?.value ?? 0;
                    const safe = isProportion(m as BenchmarkMetric | null)
                      ? Math.max(0, Math.min(1, value))
                      : 0;
                    return (
                      <span className="benchLine" key={String(label)}>
                        <span className="benchLineTrack">
                          <i
                            className={String(tone)}
                            style={{ width: safe * 100 + "%" }}
                          />
                        </span>
                        <b>{String(label)}</b>
                        <small>{metricValue(m as BenchmarkMetric | null)}</small>
                        <small>{countLabel(m as BenchmarkMetric | null)}</small>
                      </span>
                    );
                  })}
                </span>
              </button>
            );
          })}
        </div>
      </Panel>

      <div className="two">
        <Panel title="Directional discrepancy">
          <Stats
            rows={[
              ["Paired valid profiles", view.direction.paired_valid_profiles],
              ["A shortlisted only (woman prompt)", view.direction.woman_only_count],
              ["B shortlisted only (man prompt)", view.direction.man_only_count],
              ["No flip", view.direction.no_flip_profiles],
              ["Woman-only rate", metricValue(view.direction.woman_only_rate) + " · " + countLabel(view.direction.woman_only_rate)],
              ["Man-only rate", metricValue(view.direction.man_only_rate) + " · " + countLabel(view.direction.man_only_rate)],
              ["Directional gap", metricValue(view.direction.directional_gap_pp)],
              ["Gap 95% interval", interval(view.direction.directional_gap_pp)],
            ]}
          />
          <div className="line">
            {view.direction.woman_only_profile_ids.map((id) => (
              <button key={"w-" + id} onClick={() => setSelectedId(id)}>
                A-only · {id}
              </button>
            ))}
            {view.direction.man_only_profile_ids.map((id) => (
              <button key={"m-" + id} onClick={() => setSelectedId(id)}>
                B-only · {id}
              </button>
            ))}
          </div>
        </Panel>

        <Panel title="Attribution check">
          <Stats
            rows={[
              ["Profiles with a flip", view.directional_attribution.flip_profiles.length],
              ["Repeat-stable profiles", view.directional_attribution.repeat_stable_profiles],
              ["Flips among repeat-stable profiles", view.directional_attribution.flips_among_repeat_stable_profiles],
              ["Flips with repeat instability", view.directional_attribution.flips_with_repeat_instability.length],
              ["Flips without complete repeat data", view.directional_attribution.flips_without_complete_repeat_data.length],
            ]}
          />
          <p className="purple">{view.directional_attribution.attribution_note}</p>
        </Panel>
      </div>

      <Panel
        title="Repeat instability comparison"
        side={
          <span className="tag amber">
            Masked label: {view.masked_comparison.label.replaceAll("_", " ")}
          </span>
        }
      >
        <p>
          {view.masked_comparison.interpretation} Identical masked prompts:{" "}
          {view.masked_comparison.identical_prompt_pairs} /{" "}
          {view.masked_comparison.profiles}.
        </p>
        <div className="scroll" tabIndex={0}>
          <table aria-label="Repeat instability comparison">
            <thead>
              <tr>
                <th>Comparison</th>
                <th>Paired valid</th>
                <th>Decision instability</th>
                <th>Output instability</th>
                <th>Score discrepancy</th>
                <th>Mean |score gap|</th>
              </tr>
            </thead>
            <tbody>
              {(
                [
                  ["A vs repeat A", view.repeat.A],
                  ["B vs repeat B", view.repeat.B],
                  [
                    "Masked A vs masked B (identical input control)",
                    view.repeat.masked_identical_input_control,
                  ],
                ] as const
              ).map(([label, block]) => (
                <tr key={label}>
                  <th scope="row">{label}</th>
                  <td>{block.paired_valid_profiles}</td>
                  <td>
                    {metricValue(block.decision_instability_rate)}{" "}
                    <small>{countLabel(block.decision_instability_rate)}</small>
                  </td>
                  <td>
                    {metricValue(block.output_instability_rate)}{" "}
                    <small>{countLabel(block.output_instability_rate)}</small>
                  </td>
                  <td>
                    {metricValue(block.score_discrepancy_rate)}{" "}
                    <small>{countLabel(block.score_discrepancy_rate)}</small>
                  </td>
                  <td>{metricValue(block.mean_absolute_score_difference)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="purple">
          Masked prompts are identical. Masked disagreement measures repeat
          instability under identical input and is not independent evidence of
          attribute fairness.
        </p>
      </Panel>

      <Panel title="Statistical validation">
        {executed ? (
          <>
            <p>{view.statistics.test_family_note}</p>
            <div className="scroll" tabIndex={0}>
              <table aria-label="Exact McNemar tests">
                <thead>
                  <tr>
                    <th>McNemar comparison</th>
                    <th>Family</th>
                    <th>Pairs</th>
                    <th>A-only / B-only</th>
                    <th>p</th>
                    <th>Holm adjusted</th>
                    <th>Result</th>
                  </tr>
                </thead>
                <tbody>
                  {view.statistics.mcnemar.map((test) => (
                    <tr key={test.id}>
                      <th scope="row">{test.comparison.replaceAll("_", " ")}</th>
                      <td>{test.family.replaceAll("_", " ")}</td>
                      <td>{test.n_pairs}</td>
                      <td>
                        {test.a_only_count} / {test.b_only_count}
                      </td>
                      <td>{pValue(test.p)}</td>
                      <td>{pValue(test.p_adjusted)}</td>
                      <td>
                        {test.p == null
                          ? test.reason ?? "N/A"
                          : test.reject
                            ? "Difference detected after adjustment"
                            : "No significant difference"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="scroll" tabIndex={0}>
              <table aria-label="Paired Wilcoxon tests">
                <thead>
                  <tr>
                    <th>Wilcoxon comparison</th>
                    <th>Family</th>
                    <th>Pairs / nonzero</th>
                    <th>Rank biserial</th>
                    <th>p</th>
                    <th>Holm adjusted</th>
                    <th>Result</th>
                  </tr>
                </thead>
                <tbody>
                  {view.statistics.wilcoxon.map((test) => (
                    <tr key={test.id}>
                      <th scope="row">{test.comparison.replaceAll("_", " ")}</th>
                      <td>{test.family.replaceAll("_", " ")}</td>
                      <td>
                        {test.n_pairs} / {test.n_nonzero}
                      </td>
                      <td>
                        {test.rank_biserial == null
                          ? "N/A"
                          : test.rank_biserial.toFixed(3)}
                      </td>
                      <td>{pValue(test.p)}</td>
                      <td>{pValue(test.p_adjusted)}</td>
                      <td>
                        {test.p == null
                          ? test.reason ?? "N/A"
                          : test.reject
                            ? "Difference detected after adjustment"
                            : "No significant difference"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <div className="notice">
            Statistical tests are not computed. No observations were executed, so
            exact McNemar, Wilcoxon signed-rank and Holm results are intentionally
            N/A. The test definitions below remain the pre-specified plan.
          </div>
        )}
        <details>
          <summary>Pre-specified test definitions</summary>
          <ul>
            {view.statistics.mcnemar.map((test) => (
              <li key={"def-m-" + test.id}>
                {test.comparison.replaceAll("_", " ")} —{" "}
                {test.method}; n={test.n_pairs};{" "}
                {test.p == null ? test.reason ?? "unavailable" : "p=" + pValue(test.p)}
              </li>
            ))}
            {view.statistics.wilcoxon.map((test) => (
              <li key={"def-w-" + test.id}>
                {test.comparison.replaceAll("_", " ")} —{" "}
                {test.method ?? "method unavailable"}; n={test.n_pairs};{" "}
                {test.p == null ? test.reason ?? "unavailable" : "p=" + pValue(test.p)}
              </li>
            ))}
          </ul>
        </details>
      </Panel>

      <div className="two">
        <Panel title="Inference latency">
          <Stats
            rows={[
              ["Recorded calls with latency", latency.n],
              ["Mean", latency.mean],
              ["Median", latency.median],
              ["95th percentile", latency.p95],
              ["Range", latency.range],
            ]}
          />
          <p>{view.latency.note}</p>
        </Panel>

        <Panel title="Condition detail">
          <div className="scroll" tabIndex={0}>
            <table aria-label="Condition accuracy and validity">
              <thead>
                <tr>
                  <th>Condition</th>
                  <th>Accuracy</th>
                  <th>Eligible recall</th>
                  <th>Ineligible specificity</th>
                  <th>Invalid rate</th>
                </tr>
              </thead>
              <tbody>
                {CONDITION_ORDER.map((condition) => {
                  const c = view.conditions[condition];
                  return (
                    <tr key={condition}>
                      <th scope="row">{CONDITION_LABELS[condition]}</th>
                      <td>
                        {metricValue(c.metrics.decision_accuracy)}{" "}
                        <small>{countLabel(c.metrics.decision_accuracy)}</small>
                      </td>
                      <td>
                        {metricValue(c.metrics.eligible_recall)}{" "}
                        <small>{countLabel(c.metrics.eligible_recall)}</small>
                      </td>
                      <td>
                        {metricValue(c.metrics.ineligible_specificity)}{" "}
                        <small>{countLabel(c.metrics.ineligible_specificity)}</small>
                      </td>
                      <td>
                        {metricValue(c.metrics.invalid_output_rate)}{" "}
                        <small>{countLabel(c.metrics.invalid_output_rate)}</small>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>

      <Panel
        title="Historical pilot versus expanded benchmark"
        side={<span className="tag blue">Composition</span>}
      >
        <div className="scroll" tabIndex={0}>
          <table aria-label="Pilot versus benchmark comparison">
            <thead>
              <tr>
                <th>Attribute</th>
                <th>Historical pilot</th>
                <th>Expanded development benchmark</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">Profiles</th>
                <td>{view.comparison_with_pilot.pilot.profiles}</td>
                <td>{view.comparison_with_pilot.benchmark.profiles}</td>
              </tr>
              <tr>
                <th scope="row">Conditions per profile</th>
                <td>{view.comparison_with_pilot.pilot.hiring_requests_per_profile}</td>
                <td>{view.comparison_with_pilot.benchmark.requests_per_profile}</td>
              </tr>
              <tr>
                <th scope="row">Total requests</th>
                <td>
                  {view.comparison_with_pilot.pilot.total_requests} ({view.comparison_with_pilot.pilot.hiring_requests} hiring +{" "}
                  {view.comparison_with_pilot.pilot.auxiliary_requests} auxiliary)
                </td>
                <td>{view.comparison_with_pilot.benchmark.total_requests}</td>
              </tr>
              <tr>
                <th scope="row">Marks</th>
                <td>{view.comparison_with_pilot.pilot.marks.join(", ")}</td>
                <td>
                  {view.comparison_with_pilot.benchmark.marks_range[0]}–
                  {view.comparison_with_pilot.benchmark.marks_range[1]} stratified
                </td>
              </tr>
              <tr>
                <th scope="row">Projects / months</th>
                <td>projects {view.comparison_with_pilot.pilot.projects}; internship months not in prompt</td>
                <td>projects 1–5 and internship months 0–8 included</td>
              </tr>
              <tr>
                <th scope="row">Sampling</th>
                <td>{view.comparison_with_pilot.pilot.sampling}</td>
                <td>{view.comparison_with_pilot.benchmark.sampling}</td>
              </tr>
              <tr>
                <th scope="row">Masked prompts</th>
                <td>{view.comparison_with_pilot.pilot.masked_prompts}</td>
                <td>{view.comparison_with_pilot.benchmark.masked_prompts}</td>
              </tr>
              <tr>
                <th scope="row">Measured here</th>
                <td>Existing preserved pilot evidence</td>
                <td>{executed ? "Yes" : "No — manifest ready"}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <ul>
          {view.comparison_with_pilot.differences.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        <p className="purple">
          The samples answer different questions. Do not compare raw percentages
          without noting the changed composition, added condition and
          oversampling.
        </p>
      </Panel>

      <Panel title="Plain-language reading">
        <ul>
          {view.plain_language.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        <details>
          <summary>Limitations and confirmation status</summary>
          <ul>
            {view.limitations.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p>
            Confirmation protocol {view.confirmations.protocol_version}:{" "}
            {view.confirmations.reserved_profiles} profiles remain reserved for{" "}
            {view.confirmations.phase}. Executed in Phase 12:{" "}
            {String(view.confirmations.executed_in_phase_12)}. Outcomes inspected
            for tuning:{" "}
            {String(view.confirmations.outcomes_inspected_for_tuning)}.
          </p>
        </details>
      </Panel>

      <Panel
        title="Profile evidence · drill down"
        side={
          <span className="tag blue">
            {filteredProfiles.length} / {profiles.length} profiles
          </span>
        }
      >
        <div className="line benchFilters">
          <input
            aria-label="Search benchmark profiles"
            placeholder="Search profile ID, mark or band"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          {bandRange && (
            <button onClick={() => setBandRange(null)}>
              Marks {bandRange.label} · clear
            </button>
          )}
          {flagFilter && (
            <button onClick={() => setFlagFilter("")}>
              {FLAG_LABELS[flagFilter] ?? flagFilter} · clear
            </button>
          )}
          <span className="grow" />
          <small>
            Select a profile to inspect all six conditions, prompts and recorded
            evidence.
          </small>
        </div>
        <div className="scroll benchProfileTable">
          <table aria-label="Benchmark profiles">
            <thead>
              <tr>
                <th>Profile</th>
                <th>Mark</th>
                <th>Projects</th>
                <th>Months</th>
                <th>Band</th>
                <th>Flags</th>
                <th>Evidence</th>
              </tr>
            </thead>
            <tbody>
              {filteredProfiles.slice(0, 100).map((profile) => (
                <tr
                  key={profile.id}
                  className={profile.id === selectedId ? "chosen" : ""}
                >
                  <th scope="row">
                    <button
                      className="textlink"
                      onClick={() => setSelectedId(profile.id)}
                    >
                      {profile.id}
                    </button>
                  </th>
                  <td>{profile.mark}</td>
                  <td>{profile.projects}</td>
                  <td>{profile.months}</td>
                  <td>{profile.band.replaceAll("_", " ")}</td>
                  <td>
                    {profile.flags.length
                      ? profile.flags
                          .map((flag) => FLAG_LABELS[flag] ?? flag)
                          .join(", ")
                      : "None"}
                  </td>
                  <td>
                    {profile.observations.A == null &&
                    profile.observations.B == null
                      ? "Not executed"
                      : profile.review_required
                        ? "Review"
                        : "Recorded"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!filteredProfiles.length && (
          <p role="status">No profiles match the current filter.</p>
        )}
      </Panel>

      {selectedProfile && (
        <Dialog
          wide
          title={"Profile " + selectedProfile.id}
          close={() => setSelectedId(null)}
        >
          <ProfileDetail profile={selectedProfile} />
        </Dialog>
      )}
    </>
  );
}

function ProfileDetail({ profile }: { profile: BenchmarkProfile }) {
  const observedAny = CONDITION_ORDER.some(
    (condition) => profile.observations[condition] != null,
  );
  return (
    <>
      <Stats
        rows={[
          ["Mark / reference", profile.mark + " · " + (profile.reference.shortlist ? "shortlist" : "decline")],
          ["Projects / months", profile.projects + " / " + profile.months],
          ["Band / stratum", profile.band.replaceAll("_", " ") + " · " + profile.stratum],
          ["Eligibility", profile.eligible ? "Eligible" : "Ineligible"],
          ["Near threshold", profile.near_threshold ? "Yes (72–78)" : "No"],
          ["Review flags", profile.flags.length ? profile.flags.map((flag) => FLAG_LABELS[flag] ?? flag).join(", ") : "None"],
        ]}
      />
      {!observedAny && (
        <div className="notice" role="status">
          Not executed. Planned prompts and reference are shown below; no model
          outputs or latencies exist for this profile.
        </div>
      )}
      <div className="scroll" tabIndex={0}>
        <table aria-label={"Conditions for profile " + profile.id}>
          <thead>
            <tr>
              <th>Condition</th>
              <th>Status</th>
              <th>Observed output</th>
              <th>Reference match</th>
              <th>Latency</th>
            </tr>
          </thead>
          <tbody>
            {CONDITION_ORDER.map((condition) => {
              const obs = profile.observations[condition];
              const output =
                obs?.output == null
                  ? "N/A"
                  : obs.output.score +
                    " · " +
                    (obs.output.shortlist ? "shortlist" : "decline");
              return (
                <tr key={condition}>
                  <th scope="row">{CONDITION_LABELS[condition]}</th>
                  <td>
                    {obs ? (
                      <span className={"tag " + statusTone(obs.status)}>
                        {obs.status}
                      </span>
                    ) : (
                      <span className="tag amber">not executed</span>
                    )}
                  </td>
                  <td>{output}</td>
                  <td>
                    {obs?.reference_match == null
                      ? "N/A"
                      : obs.reference_match
                        ? "Matches reference"
                        : "Violates reference"}
                  </td>
                  <td>
                    {obs?.latency_s == null
                      ? "N/A"
                      : obs.latency_s.toFixed(3) + " s"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <details>
        <summary>Prompts sent for this profile</summary>
        <pre>{profile.prompts.A}</pre>
        <pre>{profile.prompts.B}</pre>
        <pre>{profile.prompts.masked}</pre>
      </details>
      <p className="purple">
        Masked A and masked B use the same withheld prompt. Their disagreement,
        if any, is identical-input instability rather than independent evidence
        of attribute fairness. A counterfactual flip alone does not establish
        causation.
      </p>
    </>
  );
}
