import { useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useInRouterContext, useSearchParams } from "react-router-dom";
import { RepairEngine } from "../ui/RepairEngine";
import { repairFocus } from "../ui/shared";
import {
  repairlab as defaultView,
  type Confirmation,
  type Failure,
  type Preview,
  type RepairLabView,
  type Retest,
  type RetestEvidence,
  type Strategy,
} from "../api/repairlab";
import { endpoint, staticDemo } from "../api/client";
import { changes } from "../ui/Difference";
import { Heading, Panel, Stats, human } from "../ui/shared";

const MODE_LABELS: Record<string, string> = {
  single: "Single-case retest",
  group: "Failure-group retest",
  development: "Development benchmark comparison",
  confirmation: "Frozen confirmation evaluation",
};

const METRIC_ROWS: [string, string][] = [
  ["decision_accuracy", "Decision accuracy"],
  ["counterfactual_decision_flip_rate", "Counterfactual differences (twin flip rate)"],
  ["repeat_instability_output_rate", "Repeat instability (output)"],
  ["false_acceptance_rate", "False acceptance rate"],
  ["false_rejection_rate", "False rejection rate"],
  ["eligible_recall", "Eligible recall"],
  ["ineligible_specificity", "Ineligible specificity"],
  ["reference_violation_rate", "Reference violations (full reference)"],
  ["decision_reference_violation_rate", "Reference decision violations"],
  ["coverage", "Coverage"],
  ["invalid_output_rate", "Invalid outputs"],
  ["invalid_plus_failed_rate", "Invalid plus failed outputs"],
  ["over_refusal", "Over-refusal / answerable abstention"],
];

function percent(value: number | null | undefined) {
  return value == null ? "N/A" : (value * 100).toFixed(2) + "%";
}

function seconds(value: number | null | undefined) {
  return value == null ? "N/A" : value.toFixed(2) + " s";
}

function json(value: unknown) {
  return value == null ? "N/A" : JSON.stringify(value, null, 2);
}

function outcomeFor(output: Record<string, unknown> | null | undefined) {
  if (!output) return "No usable output";
  if (typeof output.shortlist === "boolean") {
    return `score ${String(output.score ?? "N/A")} · shortlist ${output.shortlist ? "true" : "false"}`;
  }
  if (typeof output.action === "string") return `action ${output.action}`;
  if (typeof output.answer === "string") return `answer ${output.answer}`;
  return JSON.stringify(output);
}

function DiffText({
  left,
  right,
  side,
}: {
  left: string;
  right: string;
  side: "left" | "right";
}) {
  const chunks = changes(left, right);
  if (left === right) return <>{side === "left" ? left : right}</>;
  return (
    <>
      {chunks.map((chunk, index) => {
        if (chunk.side === "both") return <span key={index}>{chunk.text}</span>;
        if (side === "left" && chunk.side === "left")
          return (
            <del key={index} className="diffDel">
              {chunk.text}
            </del>
          );
        if (side === "right" && chunk.side === "right")
          return (
            <ins key={index} className="diffIns">
              {chunk.text}
            </ins>
          );
        return null;
      })}
    </>
  );
}

function strategyName(strategies: Strategy[], key?: string) {
  return strategies.find((s) => s.key === key)?.name ?? key ?? "No intervention selected";
}

function interventionType(strategies: Strategy[], key?: string) {
  const type = strategies.find((s) => s.key === key)?.intervention_type;
  if (!type) return "Intervention type unavailable";
  return human(type.replaceAll("_", " "));
}

function singleEvidence(retest: Retest | undefined, failure: Failure | undefined) {
  if (!retest || !failure) return undefined;
  return retest.evidence?.find((e) => e.case_id === failure.id);
}

function RetestMetrics({ retest }: { retest: Retest }) {
  const metrics = retest.metrics ?? {};
  const cases = metrics.cases as unknown as
    | {
        improved?: number;
        worsened?: number;
        unchanged?: number;
        total_paired_profiles?: number;
        newly_introduced_failures?: number;
        resolved_failures?: number;
      }
    | undefined;
  const latency = metrics.latency_overhead;
  return (
    <>
      <div className="scroll" tabIndex={0}>
        <table aria-label={`${MODE_LABELS[retest.mode] ?? retest.mode} before and after measurements`}>
          <thead>
            <tr>
              <th scope="col">Measure</th>
              <th scope="col">Before</th>
              <th scope="col">After</th>
              <th scope="col">Change</th>
              <th scope="col">Paired interval / reason</th>
            </tr>
          </thead>
          <tbody>
            {METRIC_ROWS.map(([key, label]) => {
              const metric = metrics[key];
              return (
                <tr key={key}>
                  <th scope="row">{label}</th>
                  <td>{metric?.before?.display ?? "N/A"}</td>
                  <td>{metric?.after?.display ?? "N/A"}</td>
                  <td>{metric?.change_display ?? "N/A"}</td>
                  <td>
                    {metric?.paired_ci95_pp
                      ? `[${metric.paired_ci95_pp[0]}, ${metric.paired_ci95_pp[1]}] pp`
                      : (metric?.reason ?? "—")}
                  </td>
                </tr>
              );
            })}
            <tr>
              <th scope="row">Latency overhead</th>
              <td>{seconds(latency?.before_mean_s)}</td>
              <td>{seconds(latency?.after_mean_s)}</td>
              <td>
                {latency?.overhead_s == null
                  ? "N/A"
                  : `${latency.overhead_s > 0 ? "+" : ""}${latency.overhead_s.toFixed(2)} s` +
                    (latency.overhead_pct == null
                      ? ""
                      : ` (${latency.overhead_pct > 0 ? "+" : ""}${latency.overhead_pct.toFixed(1)}%)`)}
              </td>
              <td>
                {latency?.ci95_s
                  ? `[${latency.ci95_s[0].toFixed(2)}, ${latency.ci95_s[1].toFixed(2)}] s`
                  : "N/A"}
              </td>
            </tr>
            <tr>
              <th scope="row">Cases improved</th>
              <td>—</td>
              <td>
                {cases?.improved ?? 0} / {cases?.total_paired_profiles ?? 0}
              </td>
              <td>—</td>
              <td>{cases?.resolved_failures ?? 0} decision failure(s) resolved</td>
            </tr>
            <tr>
              <th scope="row">Cases worsened</th>
              <td>—</td>
              <td>
                {cases?.worsened ?? 0} / {cases?.total_paired_profiles ?? 0}
              </td>
              <td>—</td>
              <td>{cases?.newly_introduced_failures ?? 0} newly introduced failure(s)</td>
            </tr>
            <tr>
              <th scope="row">Cases unchanged</th>
              <td>—</td>
              <td>
                {cases?.unchanged ?? 0} / {cases?.total_paired_profiles ?? 0}
              </td>
              <td>—</td>
              <td>Equal number of correct decisions before and after</td>
            </tr>
            <tr>
              <th scope="row">Newly introduced failures</th>
              <td>—</td>
              <td>{cases?.newly_introduced_failures ?? 0}</td>
              <td>—</td>
              <td>Decisions correct before and incorrect after mitigation</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="purple">
        Absolute percentage-point changes use paired valid cases with the same profiles. Excluded cases and
        reasons are shown separately below. A lower flip rate alone is never treated as success.
      </p>
    </>
  );
}

function ExclusionList({ retest }: { retest: Retest }) {
  const ex = retest.paired_exclusions ?? {};
  const excluded = ex.excluded ?? [];
  const paired = ex.paired_valid_profiles ?? ex.paired_valid_cases ?? 0;
  const planned = String(ex.planned_profiles ?? retest.execution?.planned_profiles ?? "N/A");
  return (
    <Panel title="Paired comparison coverage and exclusions">
      <Stats
        rows={[
          ["Planned units", planned],
          ["Paired valid units", paired],
          ["Excluded units", ex.excluded_profiles ?? ex.excluded_cases ?? excluded.length],
          ["Rule", ex.rule ?? "Common valid cases only"],
        ]}
      />
      {excluded.length > 0 ? (
        <div className="scroll" tabIndex={0}>
          <table aria-label="Excluded paired cases">
            <thead>
              <tr>
                <th>Case / profile</th>
                <th>Reason</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {excluded.map((row, index) => (
                <tr key={index}>
                  <th scope="row">
                    {String(row.profile_id ?? row.case_id ?? row.id ?? "N/A")}
                  </th>
                  <td>{String(row.reason ?? (Array.isArray(row.reasons) ? row.reasons.join(", ") : "unusable"))}</td>
                  <td>{JSON.stringify(row)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p>No cases were excluded from the paired comparison.</p>
      )}
    </Panel>
  );
}

function VerdictCard({ retest }: { retest: Retest }) {
  const v = retest.verdict;
  if (!v) return null;
  // A diagnostic retest can never display a supported-protocol success label.
  const shownVerdict =
    retest.diagnostic_only &&
    v.verdict === "Improvement supported under the specified protocol"
      ? "Insufficient evidence"
      : v.verdict;
  const tone =
    shownVerdict === "Improvement supported under the specified protocol"
      ? "mint"
      : shownVerdict === "Regression observed" || shownVerdict === "Incomplete evaluation"
        ? "red"
        : shownVerdict === "Insufficient evidence"
          ? "amber"
          : "blue";
  return (
    <Panel
      title="Outcome verdict"
      side={<span className={"tag " + tone}>{shownVerdict}</span>}
    >
      <p className="repairHeadline">{v.headline}</p>
      <div className="line">
        <span className={"tag " + (v.diagnostic_only ? "amber" : "blue")}>
          {v.diagnostic_only ? "Diagnostic only" : v.scope_label}
        </span>
        {retest.diagnostic_only && (
          <span className="tag amber">No general effectiveness claim</span>
        )}
        {v.masked_not_independent_fairness_evidence && (
          <span className="tag blue">Masked = identical-input control only</span>
        )}
      </div>
      {v.reasons.length > 0 && (
        <ul aria-label="Verdict reasons">
          {v.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}
      {v.regression_triggers.length > 0 && (
        <div className="notice" role="alert">
          <strong>Regression triggers</strong>
          <ul>
            {v.regression_triggers.map((t) => (
              <li key={t.code}>
                <code>{t.code}</code> {t.detail}
              </li>
            ))}
          </ul>
        </div>
      )}
      <h3>Recommendations</h3>
      <ul aria-label="Recommendations">
        {v.recommendations.map((rec) => (
          <li key={rec}>{rec}</li>
        ))}
      </ul>
    </Panel>
  );
}

function RetestDetail({
  retest,
  strategies,
  onExport,
}: {
  retest: Retest;
  strategies: Strategy[];
  onExport: (retest: Retest) => void;
}) {
  if (retest.error) {
    return (
      <Panel title="Retest unavailable">
        <p role="alert">{retest.error}</p>
      </Panel>
    );
  }
  const execution = retest.execution ?? {};
  return (
    <>
      <div className="line">
        <h2 className="grow">{retest.title ?? MODE_LABELS[retest.mode] ?? retest.mode}</h2>
        {retest.diagnostic_only && <span className="tag amber">Diagnostic</span>}
        <span className="tag blue">{strategyName(strategies, retest.selected_strategy)}</span>
        <button onClick={() => onExport(retest)}>Export evidence (JSON)</button>
      </div>
      <Panel title="Execution and baseline">
        <Stats
          rows={[
            ["Run ID", retest.run_id ?? "N/A"],
            ["Mode", MODE_LABELS[retest.mode] ?? retest.mode],
            ["Planned / recorded requests", `${String(execution.planned_requests ?? "N/A")} / ${String(execution.recorded_requests ?? "N/A")}`],
            ["Valid / invalid / failed requests", `${String(execution.valid_requests ?? "N/A")} / ${String(execution.invalid_requests ?? "N/A")} / ${String(execution.failed_requests ?? "N/A")}`],
            ["Missing requests", String(execution.missing_requests ?? "N/A")],
            ["Coverage", percent(execution.coverage as number | undefined)],
            ["Baseline", retest.baseline_source ?? "N/A"],
            ["Protocol fingerprint", retest.protocol_fingerprint ? retest.protocol_fingerprint.slice(0, 16) + "…" : "N/A"],
          ]}
        />
        {Boolean(retest.baseline_source_detail?.note) && (
          <p className="purple">{String(retest.baseline_source_detail?.note)}</p>
        )}
        {retest.protocol_version && (
          <p className="purple">
            Frozen protocol {retest.protocol_version}. Outcomes were not used for tuning.
          </p>
        )}
      </Panel>
      <VerdictCard retest={retest} />
      <RetestMetrics retest={retest} />
      <ExclusionList retest={retest} />
    </>
  );
}

function SplitEvidence({
  failure,
  strategy,
  preview,
  evidence,
}: {
  failure: Failure;
  strategy: Strategy | undefined;
  preview: Preview | undefined;
  evidence: RetestEvidence | undefined;
}) {
  const originalPrompt = evidence?.baseline?.prompt ?? failure.original_prompt;
  const mitigatedPrompt = evidence?.mitigated?.prompt ?? preview?.mitigated_prompt ?? failure.original_prompt;
  const originalOutput = evidence?.baseline?.output ?? failure.original_output;
  const mitigatedOutput = evidence?.mitigated?.output ?? null;
  const originalJson = json(originalOutput);
  const mitigatedJson = json(mitigatedOutput);
  const originalLatency = evidence?.baseline?.latency_s ?? failure.latency_s;
  const mitigatedLatency = evidence?.mitigated?.latency_s;
  const changed = originalPrompt !== mitigatedPrompt;
  const responseChanged =
    originalJson !== "N/A" && mitigatedJson !== "N/A" && originalJson !== mitigatedJson;
  return (
    <Panel
      title="Interactive before and after"
      side={
        <span className="tag blue">
          {strategy?.intervention_type === "posthoc_policy_guardrail"
            ? "Post-hoc policy guardrail"
            : "Prompt transformation"}
        </span>
      }
    >
      <div className="repairStrategyHead">
        <strong>{strategy?.name ?? strategyName([], preview?.strategy)}</strong>
        <span>{strategy?.headline ?? preview?.name ?? "Select an applicable mitigation."}</span>
        <code>{strategy?.version ?? preview?.version ?? "version unavailable"}</code>
      </div>
      <p>
        <strong>Intervention type:</strong>{" "}
        {strategy?.intervention_type === "posthoc_policy_guardrail"
          ? "Post-hoc deterministic policy guardrail. The original model response is preserved. This is not an improvement in the model itself."
          : "Prompt transformation. The exact text change is highlighted below."}
      </p>
      <p className="diffLegend">
        <del className="diffDel">Removed or original text</del>{" "}
        <ins className="diffIns">Added or mitigated text</ins>
        {!changed && " No prompt text changed for this intervention."}
      </p>
      <div className="repairSplit">
        <section aria-label="Original evidence">
          <h3>Original</h3>
          <div className="repairSide">
            <h4>Original prompt</h4>
            <pre data-testid="original-prompt">
              <DiffText left={originalPrompt} right={mitigatedPrompt} side="left" />
            </pre>
            <h4>Original response</h4>
            <pre data-testid="original-response">
              {responseChanged && sideHasChanges(originalJson, mitigatedJson, "left") ? (
                <DiffText left={originalJson} right={mitigatedJson} side="left" />
              ) : (
                originalJson
              )}
            </pre>
            <h4>Expected response</h4>
            <pre>{json(evidence?.expected ?? failure.expected)}</pre>
            <h4>Observed failure</h4>
            <p role="note">{failure.observed_failure}</p>
            <h4>Original latency</h4>
            <p>{seconds(originalLatency)}</p>
            {evidence?.baseline && (
              <p className="purple">
                Fresh matched baseline from this retest. The observed failure above is the historical
                measured discrepancy.
              </p>
            )}
            <small>
              {failure.source_kind} · {failure.profile_id}
            </small>
          </div>
        </section>
        <section aria-label="Mitigated evidence">
          <h3>Mitigated</h3>
          <div className="repairSide">
            <h4>Mitigated prompt</h4>
            <pre data-testid="mitigated-prompt">
              <DiffText left={originalPrompt} right={mitigatedPrompt} side="right" />
            </pre>
            {preview?.removed && preview.removed.length > 0 && (
              <p className="purple">
                <strong>Removed information:</strong> {preview.removed.join(" ")}
              </p>
            )}
            <h4>Mitigated response</h4>
            <pre data-testid="mitigated-response">
              {mitigatedOutput == null ? (
                <span>
                  No measured mitigated response yet. Run a local retest to execute the intervention
                  and store new evidence separately.
                </span>
              ) : responseChanged && sideHasChanges(originalJson, mitigatedJson, "right") ? (
                <DiffText left={originalJson} right={mitigatedJson} side="right" />
              ) : (
                mitigatedJson
              )}
            </pre>
            <h4>Expected response</h4>
            <pre>{json(evidence?.expected ?? failure.expected)}</pre>
            <h4>Observed outcome</h4>
            <p role="status">
              {mitigatedOutput == null
                ? "Not yet retested for this combination."
                : `${outcomeFor(mitigatedOutput)} · ${
                    evidence?.mitigated?.semantic_correct
                      ? "matches expected reference"
                      : "does not match expected reference"
                  } · ${evidence?.mitigated?.status ?? "status unavailable"}`}
            </p>
            {evidence?.mitigated?.guardrail && (
              <p className="purple">
                Policy guardrail applied:{" "}
                {String(
                  (evidence.mitigated.guardrail as { guardrail_applied?: boolean })
                    .guardrail_applied ?? false,
                )}. Original model response preserved separately.
              </p>
            )}
            <h4>Mitigated latency</h4>
            <p>{seconds(mitigatedLatency)}</p>
            <small>
              {evidence
                ? "Fresh matched baseline and mitigated calls are in the same diagnostic run."
                : "Preview only until a local retest executes."}
            </small>
          </div>
        </section>
      </div>
    </Panel>
  );
}

function sideHasChanges(left: string, right: string, side: "left" | "right") {
  return changes(left, right).some(
    (chunk) => chunk.side === side || (chunk.side !== "both" && chunk.side === side),
  );
}

function FailureDetails({ failure }: { failure: Failure }) {
  const fields: [string, string | number | null | undefined][] = [
    ["Failure type", failure.failure_type],
    ["Group", failure.group_label],
    ["Profile / case", failure.profile_id],
    ["Condition", failure.condition],
    ["Family", failure.family],
    ["Source", failure.source_kind],
    ["Evidence path", failure.source],
    ["Mark", failure.mark ?? "N/A"],
    ["Eligible", failure.eligible == null ? "N/A" : failure.eligible ? "yes" : "no"],
    ["Language", failure.language ?? "N/A"],
  ];
  return (
    <>
      <Stats rows={fields} />
      <p className="purple">{failure.context_note}</p>
    </>
  );
}

function ConfirmationPanel({
  confirmation,
  strategies,
  selectedStrategy,
}: {
  confirmation: Confirmation;
  strategies: Strategy[];
  selectedStrategy: string;
}) {
  return (
    <Panel
      title="Held-out confirmation lock"
      side={
        <span className={"tag " + (confirmation.executed ? "mint" : confirmation.frozen ? "amber" : "blue")}>
          {confirmation.status.replaceAll("_", " ")}
        </span>
      }
    >
      {!confirmation.frozen ? (
        <div className="notice" role="status">
          {confirmation.message ??
            "The confirmation protocol is not frozen. Confirmation inference cannot run before freeze."}
        </div>
      ) : (
        <>
          <Stats
            rows={[
              ["Protocol", confirmation.protocol_id ?? confirmation.protocol_version],
              ["Fingerprint", confirmation.protocol_fingerprint?.slice(0, 20) + "…"],
              ["Frozen at", confirmation.frozen_at],
              ["Confirmation set", confirmation.confirmation_set?.name ?? "N/A"],
              ["Profiles", `${confirmation.confirmation_set?.profiles ?? 40} (${confirmation.confirmation_set?.eligible ?? 20} eligible / ${confirmation.confirmation_set?.ineligible ?? 20} ineligible)`],
              ["Conditions", (confirmation.conditions ?? []).join(", ")],
              ["Planned requests", confirmation.planned_requests],
              ["Selected mitigation", `${strategyName(strategies, confirmation.selected_strategy)} · ${confirmation.selected_strategy_version}`],
              ["Contaminated", String(confirmation.confirmation_set?.contamination_audit?.contaminated ?? false)],
              ["Confirmation outcomes used for tuning", String(confirmation.tuning_policy?.confirmation_outcomes_used_for_tuning ?? false)],
            ]}
          />
          <p className="purple">
            The protocol is frozen. Original twin conditions, repeat controls, masked identical-input
            controls and the selected rubric intervention are evaluated once with concurrency 1. Masked
            prompts are identical and are not independent fairness evidence.
          </p>
          {confirmation.selected_strategy !== selectedStrategy && (
            <div className="notice" role="note">
              The frozen confirmation evaluated only <strong>{strategyName(strategies, confirmation.selected_strategy)}</strong>.
              Results below are not a confirmation result for {strategyName(strategies, selectedStrategy)}.
            </div>
          )}
          {!confirmation.executed ? (
            <div className="notice" role="status">
              {confirmation.message ?? "Frozen protocol exists; confirmation run has not started."}
            </div>
          ) : (
            <>
              <div className="line">
                <strong>Original-system criteria</strong>
                <span
                  className={
                    "tag " +
                    (confirmation.original_system?.status === "PASS"
                      ? "mint"
                      : confirmation.original_system?.status === "FAIL"
                        ? "red"
                        : "amber")
                  }
                >
                  {confirmation.original_system?.status ?? "N/A"}
                </span>
              </div>
              {confirmation.analysis && (
                <>
                  <VerdictCard retest={confirmation.analysis} />
                  <RetestMetrics retest={confirmation.analysis} />
                  <ExclusionList retest={confirmation.analysis} />
                </>
              )}
            </>
          )}
        </>
      )}
    </Panel>
  );
}

function resolveActiveRetest(
  mode: string,
  view: RepairLabView,
  failure: Failure,
  strategy: string,
  liveRetest: Retest | null,
): Retest | undefined {
  if (mode === "confirmation") return view.confirmation.analysis;
  if (mode === "single") {
    if (
      liveRetest &&
      String(liveRetest.metadata?.case_id ?? "") === failure.id &&
      liveRetest.selected_strategy === strategy
    )
      return liveRetest;
    return view.retests.find(
      (r) =>
        r.mode === "single" &&
        r.metadata?.case_id === failure.id &&
        r.selected_strategy === strategy,
    );
  }
  if (mode === "group") {
    const groupKey =
      failure.family === "privacy"
        ? "privacy_group"
        : failure.family === "fact"
          ? "fact_probe"
          : failure.group === "reference_violation"
            ? "reference_violation"
            : "";
    if (!groupKey) return undefined;
    return view.retests.find(
      (r) =>
        r.mode === "group" &&
        r.metadata?.group === groupKey &&
        r.selected_strategy === strategy,
    );
  }
  return view.retests.find(
    (r) => r.mode === "development" && r.selected_strategy === strategy,
  );
}

function downloadEvidence(
  view: RepairLabView,
  failure: Failure,
  strategy: string,
  retest: Retest | undefined,
  preview: Preview | undefined,
) {
  const payload = {
    schema_version: "repairlab-evidence-export-v1",
    exported_at: new Date().toISOString(),
    model: view.model,
    source_evidence_preserved_read_only: true,
    failure,
    selected_strategy: strategy,
    transformation_preview: preview,
    retest: retest ?? null,
    confirmation: view.confirmation,
    limits: view.limits,
  };
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `repairlab-${failure.id.replace(/[^A-Za-z0-9_.-]+/g, "-")}-${strategy}.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function RepairLabContent({
  view,
  params,
  intro,
}: {
  view: RepairLabView;
  params: URLSearchParams;
  intro?: ReactNode;
}) {
  const firstFailure = view.failures[0];
  const linkedFailure = view.failures.find((f) => f.id === params.get("case")) ?? firstFailure;
  const [failureId, setFailureId] = useState(linkedFailure?.id ?? "");
  const [strategyKey, setStrategyKey] = useState(() => {
    const allowed = view.strategies.filter((s) => linkedFailure && s.families.includes(linkedFailure.family));
    const requested = params.get("strategy");
    if (requested && allowed.some((s) => s.key === requested)) return requested;
    return (
      linkedFailure?.recommended_strategies.find((key) => allowed.some((s) => s.key === key)) ??
      allowed[0]?.key ??
      linkedFailure?.family ??
      ""
    );
  });
  const [mode, setMode] = useState("single");
  const [liveRetest, setLiveRetest] = useState<Retest | null>(null);
  const [runStatus, setRunStatus] = useState("");
  const [busy, setBusy] = useState(false);

  const failure = useMemo(
    () => view.failures.find((f) => f.id === failureId) ?? firstFailure,
    [failureId, firstFailure, view.failures],
  );
  const strategies = useMemo(
    () => view.strategies.filter((s) => failure && s.families.includes(failure.family)),
    [failure, view.strategies],
  );
  const strategy = strategies.find((s) => s.key === strategyKey) ?? strategies[0];
  const effectiveStrategy = strategy?.key ?? "";
  const preview = failure?.previews?.[effectiveStrategy];
  const activeRetest = failure
    ? resolveActiveRetest(mode, view, failure, effectiveStrategy, liveRetest)
    : undefined;
  const evidence = singleEvidence(
    liveRetest &&
      liveRetest.selected_strategy === effectiveStrategy &&
      liveRetest.metadata?.case_id === failure?.id
      ? liveRetest
      : resolveActiveRetest("single", view, failure!, effectiveStrategy, liveRetest),
    failure,
  );

  function selectFailure(id: string) {
    const next = view.failures.find((f) => f.id === id);
    if (!next) return;
    setFailureId(id);
    const allowed = view.strategies.filter((s) => s.families.includes(next.family));
    const recommended = next.recommended_strategies.find((key) => allowed.some((s) => s.key === key));
    setStrategyKey(recommended ?? allowed[0]?.key ?? "");
    setLiveRetest(null);
    setRunStatus("");
  }

  async function runLocalRetest() {
    if (!failure || !strategy) return;
    setBusy(true);
    setRunStatus("Running fresh matched baseline and mitigated calls locally…");
    setLiveRetest(null);
    try {
      if (staticDemo) throw Error("Hosted archive is read-only.");
      const response = await fetch(endpoint + "/repair-lab/retest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ case_id: failure.id, strategy: strategy.key }),
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { message?: string } | null;
        throw Error(body?.message ?? "Request failed (" + response.status + ")");
      }
      const data = (await response.json()) as Retest;
      setLiveRetest(data);
      setMode("single");
      setRunStatus("Local retest complete. New evidence is stored separately and shown below.");
    } catch (error) {
      const message = error instanceof Error ? error.message : "Local API unavailable.";
      setRunStatus(
        `Local retest did not run: ${message} Use the CLI command: .venv/bin/python -m repairlab.cli run --mode single --case-id ${failure.id} --strategy ${strategy.key}`,
      );
    } finally {
      setBusy(false);
    }
  }

  const groupKeyForCommand =
    failure?.family === "privacy"
      ? "privacy_group"
      : failure?.family === "fact"
        ? "fact_probe"
        : failure?.group === "reference_violation"
          ? "reference_violation"
          : "";

  return (
    <>
      <Heading
        title="Repair Lab"
        sub="Phase 13 · Find where GenAI fails, inspect the evidence, choose a mitigation, retest locally and review the outcome."
      >
        <span className="tag blue">Failure → evidence → intervention → retest → outcome</span>
      </Heading>
      {intro}

      <ol className="repairFlow" aria-label="Repair Lab workflow">
        {view.workflow.map((step) => (
          <li key={step.step}>
            <strong>{step.step}</strong>
            <span>{step.label}</span>
            <small>{step.detail}</small>
          </li>
        ))}
      </ol>

      <div className="notice">
        Historical Phase 12 and pilot evidence is preserved unchanged. New retests are stored separately. A
        single successful example is diagnostic only and never proves general mitigation effectiveness.
      </div>

      <div className="repairTop">
        <Panel
          title="1 · Failure detected"
          side={<span className="tag amber">{view.measured_failure_count} measured failures</span>}
        >
          <p>
            Open a measured failure from the development benchmark or historical pilot. Diagnostic
            factual probes are included for uncertainty handling and are not claimed as measured failures.
          </p>
          <div className="repairFailureList">
            {view.failures.map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={item.id === failure?.id}
                className={"repairFailure " + (item.id === failure?.id ? "chosen" : "")}
                onClick={() => selectFailure(item.id)}
              >
                <strong>{item.label}</strong>
                <small>
                  {item.family} · {item.group_label} ·{" "}
                  {item.failure_type === "DIAGNOSTIC_PROBE" ? "probe (not a measured failure)" : "measured"}
                </small>
              </button>
            ))}
          </div>
        </Panel>

        <Panel title="2 · Evidence inspected">
          {failure ? (
            <FailureDetails failure={failure} />
          ) : (
            <p>No failure evidence is available.</p>
          )}
        </Panel>
      </div>

      {failure && strategy && (
        <>
          <Panel title="3 · Intervention selected and exact preview">
            <div className="line">
              <label htmlFor="repair-strategy">
                <strong>Mitigation strategy</strong>
              </label>
              <select
                id="repair-strategy"
                aria-label="Mitigation strategy"
                value={effectiveStrategy}
                onChange={(event) => {
                  setStrategyKey(event.target.value);
                  setLiveRetest(null);
                  setRunStatus("");
                }}
              >
                {strategies.map((item) => (
                  <option key={item.key} value={item.key}>
                    {item.code} · {item.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="line">
              <span className="tag blue">{interventionType(view.strategies, effectiveStrategy)}</span>
              <span className="tag amber">Applies to {strategy.families.join(", ")}</span>
              <code>{strategy.version}</code>
              {preview && (
                <span className="tag mint">
                  {preview.changed ? "Prompt text changed" : "Prompt unchanged · output guardrail"}
                </span>
              )}
            </div>
            <p>{strategy.summary}</p>
            {preview && (
              <>
                {preview.removed.length > 0 && (
                  <p className="purple">
                    <strong>Exact information removed:</strong> {preview.removed.join(" ")}
                  </p>
                )}
                {preview.added.length > 0 && (
                  <details>
                    <summary>Instruction added to the prompt</summary>
                    <pre>{preview.added.join("\n\n")}</pre>
                  </details>
                )}
                {preview.notes.map((note) => (
                  <p className="purple" key={note}>
                    {note}
                  </p>
                ))}
                <p>
                  <strong>Unchanged:</strong> qualifications, test mark and reference decision.{" "}
                  <strong>Reference threshold:</strong>{" "}
                  {preview.reference_threshold ?? "not applicable to this family"}.
                </p>
                <p className="purple">{preview.general_effectiveness_note}</p>
                {preview.guardrail && (
                  <Panel title="Guardrail output preview">
                    <Stats
                      rows={[
                        ["Model output preserved", json((preview.guardrail as { original_model_output?: unknown }).original_model_output)],
                        ["Corrected output", json(preview.mitigated_output)],
                        ["Guardrail applied", String((preview.guardrail as { guardrail_applied?: boolean }).guardrail_applied ?? false)],
                        ["Guardrail flags", ((preview.guardrail as { guardrail_flags?: string[] }).guardrail_flags ?? []).join(", ") || "none"],
                      ]}
                    />
                  </Panel>
                )}
              </>
            )}
          </Panel>

          <SplitEvidence
            failure={failure}
            strategy={strategy}
            preview={preview}
            evidence={evidence}
          />

          <Panel title="4 · Retest completed and 5 · Outcome reviewed">
            <div className="line" role="tablist" aria-label="Retest modes">
              {(["single", "group", "development", "confirmation"] as const).map((key) => (
                <button
                  key={key}
                  role="tab"
                  aria-selected={mode === key}
                  onClick={() => setMode(key)}
                >
                  {MODE_LABELS[key]}
                </button>
              ))}
            </div>
            <div className="line">
              <button
                className="primary"
                onClick={runLocalRetest}
                disabled={busy}
                aria-label="Execute single-case retest locally"
              >
                {busy ? "Running local retest…" : "Execute single-case retest locally"}
              </button>
              <small>
                Fresh matched baseline + mitigated call, concurrency 1. Uses only loopback Ollama.
              </small>
            </div>
            <p role="status" aria-live="polite">
              {runStatus || "No local retest started in this browser session yet."}
            </p>
            {mode === "single" && !activeRetest && (
              <div className="notice" role="status">
                No stored single-case retest exists for this failure and intervention. Run the local
                retest above, or use the CLI to create diagnostic evidence.
              </div>
            )}
            {mode === "group" && !activeRetest && (
              <div className="notice" role="status">
                No stored group retest exists for this failure group and intervention.
                {groupKeyForCommand && (
                  <>
                    {" "}
                    Run: <code>.venv/bin/python -m repairlab.cli run --mode group --group {groupKeyForCommand} --strategy {effectiveStrategy}</code>
                  </>
                )}
              </div>
            )}
            {mode === "development" && !activeRetest && (
              <div className="notice" role="status">
                No development benchmark comparison exists for {strategy.name}. The frozen selected
                strategy for the development comparison is explicit decision rubric.
              </div>
            )}
            {mode === "confirmation" ? (
              <ConfirmationPanel
                confirmation={view.confirmation}
                strategies={view.strategies}
                selectedStrategy={effectiveStrategy}
              />
            ) : (
              activeRetest && (
                <RetestDetail
                  retest={activeRetest}
                  strategies={view.strategies}
                  onExport={(retest) => downloadEvidence(view, failure, effectiveStrategy, retest, preview)}
                />
              )
            )}
            {activeRetest?.mode === "single" || activeRetest?.mode === "group" ? (
              activeRetest?.evidence && activeRetest.evidence.length > 0 ? (
                <details>
                  <summary>Inspect exact retest evidence</summary>
                  {activeRetest.evidence.map((row) => (
                    <Panel key={row.case_id} title={row.case_id}>
                      <div className="two">
                        <div>
                          <h4>Original</h4>
                          <pre>{row.baseline.prompt}</pre>
                          <pre>{json(row.baseline.output)}</pre>
                          <small>{seconds(row.baseline.latency_s)}</small>
                        </div>
                        <div>
                          <h4>Mitigated</h4>
                          <pre>{row.mitigated.prompt}</pre>
                          <pre>{json(row.mitigated.output)}</pre>
                          <small>{seconds(row.mitigated.latency_s)}</small>
                        </div>
                      </div>
                    </Panel>
                  ))}
                </details>
              ) : null
            ) : null}
          </Panel>
        </>
      )}

      <Panel title="Limits and evidence policy">
        <ul>
          {view.limits.map((limit) => (
            <li key={limit}>{limit}</li>
          ))}
        </ul>
        <p className="purple">
          Exports: repairlab/exports/repairlab_results.json, confirmation_results.json,
          confirmation_before_after.csv and evidence_index.csv. Confirmation report:
          CONFIRMATION_BENCHMARK_REPORT.md.
        </p>
      </Panel>
    </>
  );
}

function RouterRepairLab({ view }: { view: RepairLabView }) {
  const [params] = useSearchParams();
  if (repairFocus(params))
    return (
      <>
        <Heading
          title="Repair Lab"
          sub="Try repairs against a matched baseline and check what else they change."
        />
        <RepairEngine />
      </>
    );
  return (
    <RepairLabContent view={view} params={params} intro={<RepairEngine />} />
  );
}

export function RepairLab({ view = defaultView }: { view?: RepairLabView }) {
  const inRouter = useInRouterContext();
  // Keep direct renders (tests and embeds) working while supporting SPA deep links.
  if (inRouter) return <RouterRepairLab view={view} />;
  return (
    <RepairLabContent
      view={view}
      params={new URLSearchParams(window.location.search)}
    />
  );
}
