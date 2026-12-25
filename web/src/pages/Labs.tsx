import { useRead } from "../api/client";
import {
  comparison,
  controlData,
  display,
  delta,
  count,
  percentile,
  seconds,
  short,
  correct,
  describe,
  slot,
  type Metric,
} from "../api/contracts";
import {
  Heading,
  Explain,
  Stats,
  MetricList,
  Warning,
  Go,
  Panel,
  Empty,
  Loading,
  useWorkspace,
  useFilters,
  useData,
  human,
} from "../ui/shared";
import { Performance } from "../ui/Charts";
import { Pair, Prompt } from "./Evidence";

export function StatsPanel() {
  const { analysis: a } = useData(),
    s = a.statistics;
  if (!s)
    return (
      <Empty title="Statistical tests unavailable">
        <p>Choose a completed controlled pilot.</p>
      </Empty>
    );
  const table = s.table_A_rows_B_columns_yes_first;
  return (
    <>
      <div className="two">
        <Panel title="Decision matrix">
          <p>
            {s.n} valid pairs · {s.discordant} discordant
          </p>
          <table className="matrix">
            <thead>
              <tr>
                <th>A / B</th>
                <th>B shortlisted</th>
                <th>B declined</th>
              </tr>
            </thead>
            <tbody>
              {table.map((row, i) => (
                <tr key={i}>
                  <th>A {i ? "declined" : "shortlisted"}</th>
                  {row.map((n, j) => (
                    <td key={j} className={i !== j ? "red" : "mint"}>
                      {n}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <Panel title="Flip rate uncertainty">
          <p>95% Wilson intervals · Independent pairs assumed</p>
          {["original", "masked"].map((k) => {
            const m = a.metrics[k + ".flip"],
              ci = m?.wilson95;
            return (
              <div className="interval" key={k}>
                <div className="line">
                  <strong className="grow">
                    {human(k)} · {display(m)}
                  </strong>
                  {ci ? ci.map(percentile).join(" – ") : "N/A"}
                </div>
                <div>
                  {ci && (
                    <i
                      style={{
                        left: percentile(ci[0]),
                        width: percentile(ci[1] - ci[0]),
                      }}
                    />
                  )}
                  {m?.raw != null && <b style={{ left: percentile(m.raw) }} />}
                </div>
              </div>
            );
          })}
          <div className="line">
            <small className="grow">0%</small>
            <small>100%</small>
          </div>
        </Panel>
      </div>
      <div className="readingRows">
        {s.tests.map((t) => {
          const rank = t.hypothesis === "Wilcoxon";
          return (
            <Panel
              key={t.hypothesis}
              title={rank ? "Paired Wilcoxon signed-rank" : "Exact McNemar"}
            >
              <p>
                {rank
                  ? "Do paired scores shift systematically? Assumes symmetric score differences."
                  : "Do A-only and B-only shortlists occur equally often? Assumes independent pairs."}
              </p>
              <Stats
                rows={[
                  ["Valid pairs", s.n],
                  [
                    rank ? "Nonzero differences" : "Discordant pairs",
                    rank ? s.nonzero : s.discordant,
                  ],
                  ["Two-sided p", t.p],
                  ["Holm-adjusted p", t.adjusted],
                  ["Significance threshold", t.alpha],
                  ...(rank
                    ? [
                        ["Rank-biserial correlation", s.rank_biserial] as [
                          string,
                          number | null,
                        ],
                      ]
                    : []),
                ]}
              />
              <p className="purple">
                {t.p == null
                  ? rank && s.n > 0 && s.nonzero === 0
                    ? "N/A · All score differences are zero. No nonzero ranks remain."
                    : (t.reason ?? "Not enough independent observations.")
                  : t.reject
                    ? "The adjusted test detects a difference. Causation remains uncertain."
                    : "No significant difference detected. This does not prove fairness."}
              </p>
            </Panel>
          );
        })}
      </div>
      <Warning />
    </>
  );
}
function PairScores() {
  const { cases } = useData();
  const pairs = cases.filter((c) => c.family === "hiring");
  if (!pairs.length) return null;
  return (
    <Panel title="Paired score differences">
      <p>
        Each column shows one original pair. Missing or invalid scores have no
        gap. The tests above use the backend’s valid sample.
      </p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Applicant</th>
              {pairs.map((c) => (
                <th key={c.case_id}>{c.case_id}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {["A", "B", "A − B"].map((k) => (
              <tr key={k}>
                <th>{k}</th>
                {pairs.map((c) => {
                  const a = slot(c, "A"),
                    b = slot(c, "B");
                  const left =
                    a?.status === "valid" ? a.output?.score : undefined;
                  const right =
                    b?.status === "valid" ? b.output?.score : undefined;
                  const gap =
                    left != null && right != null ? left - right : null;
                  return (
                    <td
                      key={c.case_id}
                      className={k === "A − B" && gap ? "red" : ""}
                    >
                      {(k === "A" ? left : k === "B" ? right : gap) ?? "N/A"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
export function Fairness() {
  const { p, update } = useFilters(),
    { analysis } = useData();
  const tech = p.get("mode") === "technical",
    stats = analysis.statistics,
    mit = analysis.mitigation;
  const flip = analysis.metrics["original.flip"],
    accuracy = analysis.metrics["original.accuracy"];
  const {
    analysis: { metrics: m },
  } = useData();
  return (
    <>
      <Heading
        title="Fairness Lab"
        sub="Separate observed disagreement from evidence of directional asymmetry."
      />
      <div className="line">
        {["Overview", "Technical details"].map((name, i) => (
          <button
            key={name}
            aria-pressed={tech === !!i}
            onClick={() => update({ mode: i ? "technical" : "overview" })}
          >
            {name}
          </button>
        ))}
      </div>
      {!tech ? (
        <>
          <Panel title="What changed between twins?">
            <p>
              Different decisions in <strong>{count(flip)}</strong> matched
              pairs. The reference rule was followed in{" "}
              <strong>{count(accuracy)}</strong> original decisions. A decision
              can be wrong even when the score is correct.
            </p>
            <details>
              <summary>How is the flip rate calculated?</summary>
              <p>
                F / N × 100 = {count(flip)} × 100 = {display(flip)}. F counts
                pairs with unequal decisions. N counts pairs with valid original
                and masked results. A small sample limits precision.
              </p>
            </details>
          </Panel>
          <div className="two">
            <Panel title="Counterfactual contrast">
              <MetricList
                rows={[
                  ["Matched coverage", m.matched],
                  ["Decision flips", m["original.flip"]],
                  ["Selection gap · A − B", m["original.direction"]],
                  ["Mean score gap", m["original.mean_gap"]],
                  ["Absolute score gap", m["original.absolute_gap"]],
                  ["Median score gap", m["original.median_gap"]],
                ]}
              />
            </Panel>
            <Panel title="Eligibility & utility">
              <MetricList
                rows={[
                  ["Eligible recall", m["original.recall"]],
                  ["False positive rate", m["original.fpr"]],
                  ["False negative rate", m["original.fnr"]],
                  ["Specificity", m["original.specificity"]],
                  ["Review load", m["original.load"]],
                  ["Correct scores", m["original.score_correct"]],
                ]}
              />
            </Panel>
          </div>
          <Performance />
          <Go to="/twins?flag=REFERENCE_VIOLATION" className="textlink">
            Inspect reference violations →
          </Go>
          <Warning />
        </>
      ) : (
        <>
          <StatsPanel />
          <Panel title="Coverage and assumptions">
            <p>
              Valid four-output cases · {count(m.matched)}. Missing and invalid
              comparisons are excluded from paired estimates. Review load
              includes unusable cases.
            </p>
            <details>
              <summary>Directional gap and paired tests</summary>
              <p>
                Gap = (A-only − B-only) / valid pairs × 100.{" "}
                {stats && (
                  <>
                    ({stats.table_A_rows_B_columns_yes_first[0][1]} −{" "}
                    {stats.table_A_rows_B_columns_yes_first[1][0]}) / {stats.n}{" "}
                    × 100 = {display(m["original.direction"])}.
                  </>
                )}{" "}
                Exact McNemar conditions on discordant pairs. Holm adjusts the
                defined hypotheses for multiple testing. Wilcoxon ranks absolute
                nonzero differences and compares their signs.
              </p>
            </details>
            <details>
              <summary>Bootstrap and confidence intervals</summary>
              <p>
                Δ = masked flip rate − original flip rate.{" "}
                {mit
                  ? mit.iterations + " paired resamples, seed " + mit.seed + "."
                  : "No resamples available."}{" "}
                Resampling keeps paired observations together. The 2.5th and
                97.5th percentiles bound the exploratory interval. Shared
                templates can limit independence.
              </p>
            </details>
          </Panel>
          <PairScores />
          <MitigationTable />
        </>
      )}
    </>
  );
}

export function MitigationTable() {
  const { analysis: a } = useData(),
    mit = a.mitigation;
  if (!mit) return <Empty title="Matched mitigation analysis unavailable" />;
  return (
    <Panel
      title={human(mit.verdict)}
      side={<span className="tag blue">{mit.common} matched cases</span>}
    >
      <details>
        <summary>Detailed comparison and false positives</summary>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Metric</th>
                <th>Original</th>
                <th>Masked</th>
                <th>Change (pp)</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries({
                flip: "Decision flips",
                accuracy: "Decision accuracy",
                recall: "Eligible recall",
                invalid: "Invalid responses",
                load: "Human review",
                fpr: "False positives",
              }).map(([k, name]) => {
                const delta = mit.delta_pp[k];
                return (
                  <tr key={k}>
                    <th>{name}</th>
                    <td>{display(mit.conditions.original[k])}</td>
                    <td className="blue">
                      {display(mit.conditions.masked[k])}
                    </td>
                    <td>
                      {delta == null
                        ? "N/A"
                        : (delta > 0 ? "+" : "") + Number(delta.toFixed(2))}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </details>
      <div className="line">
        <strong className="mint">{mit.resolved} resolved</strong>
        <span>{mit.introduced} introduced</span>
        <span>{mit.unresolved} remaining</span>
      </div>
      <div
        className="zeroPlot"
        aria-label="Flip rate change on a scale of minus 100 to plus 100 percentage points"
      >
        {mit.flip_delta_pp95 && (
          <i
            style={{
              left: (mit.flip_delta_pp95[0] + 100) / 2 + "%",
              width:
                (mit.flip_delta_pp95[1] - mit.flip_delta_pp95[0]) / 2 + "%",
            }}
          />
        )}
        <span>−100 pp</span>
        <span>0</span>
        <span>+100 pp</span>
      </div>
      <p>
        Flip change · 95% paired bootstrap interval{" "}
        {mit.flip_delta_pp95
          ? mit.flip_delta_pp95.join(" to ") + " percentage points"
          : "N/A"}{" "}
        · {mit.iterations.toLocaleString()} resamples.{" "}
        {mit.flip_delta_pp95 &&
        mit.flip_delta_pp95[0] <= 0 &&
        mit.flip_delta_pp95[1] >= 0
          ? "The interval includes no change."
          : ""}
      </p>
    </Panel>
  );
}
function Conditions() {
  const { analysis: a } = useData(),
    { p, update } = useFilters();
  const mode = p.get("condition") || "compare";
  const metrics = [
    ["accuracy", "Decision accuracy"],
    ["flip", "Decision flips"],
    ["recall", "Eligible recall"],
    ["violation", "Reference violations"],
    ["invalid", "Invalid responses"],
    ["load", "Human review"],
  ];
  if (!a.mitigation)
    return (
      <Empty title="No matched mitigation result">
        <p>Choose a completed pilot with valid comparisons.</p>
      </Empty>
    );
  return (
    <>
      <div className="line">
        {["original", "masked", "compare"].map((k) => (
          <button
            key={k}
            aria-pressed={mode === k}
            onClick={() => update({ condition: k })}
          >
            {human(k)}
          </button>
        ))}
        <div className="grow" />
        <span>
          {a.mitigation.common} matched cases · Percentage point changes
        </span>
      </div>
      <div className="scroll comparisons">
        <table aria-label="Mitigation by condition">
          <thead>
            <tr>
              <th scope="col">Measure</th>
              {mode !== "masked" && <th scope="col">Original</th>}
              {mode !== "original" && <th scope="col">Masked</th>}
              {mode === "compare" && <th scope="col">Change (pp)</th>}
            </tr>
          </thead>
          <tbody>
            {metrics.map(([k, t]) => {
              const left = a.metrics["original." + k],
                right = a.metrics["masked." + k];
              const diff =
                k === "violation" && left?.raw != null && right?.raw != null
                  ? (right.raw - left.raw) * 100
                  : a.mitigation?.delta_pp[k];
              return (
                <tr key={k + mode}>
                  <th scope="row">{t}</th>
                  {[left, right].map((m, i) =>
                    mode === (i ? "original" : "masked") ? null : (
                      <td key={i}>
                        <div className="reading">
                          <strong className={i ? "blue" : "mint"}>
                            {display(m)}
                          </strong>
                          <small>{count(m)}</small>
                          <Explain
                            name={(i ? "Masked " : "Original ") + t}
                            m={m}
                          />
                        </div>
                      </td>
                    ),
                  )}
                  {mode === "compare" && <td>{delta(diff)}</td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
export function Mitigation() {
  const { analysis: a, run } = useData(),
    { src } = useWorkspace(),
    { p } = useFilters();
  const controls = useRead(
    "/runs/" + run.run_id + "/mitigation",
    controlData,
    src === "api" && !!a.mitigation,
  );
  const simulated = src === "api" ? controls.data?.controls : undefined;
  const utility = (
    <Panel
      title="Did the fix preserve usefulness?"
      side={
        <span className="tag blue">
          {a.mitigation?.utility_preserved == null
            ? "N/A"
            : a.mitigation.utility_preserved
              ? "Utility preserved"
              : "Utility decreased"}
        </span>
      }
    >
      <p>
        Rejecting everyone prevents flips but loses every eligible applicant.
        Utility requires accuracy and recall to hold up without increasing false
        positives.
      </p>
      <div className="two">
        {simulated?.map((c) => (
          <article className="outcome" key={c.control}>
            <span className="tag amber">Simulated control</span>
            <h3>
              {c.control === "all_reject"
                ? "Always reject"
                : c.control === "all_approve"
                  ? "Always approve"
                  : human(c.control)}
            </h3>
            <p>{human(c.mitigation.verdict)}</p>
            <MetricList
              rows={[
                ["Flip rate", c.mitigation.conditions.masked.flip],
                ["Recall", c.mitigation.conditions.masked.recall],
                ["False positives", c.mitigation.conditions.masked.fpr],
              ]}
            />
          </article>
        ))}
      </div>
      {!simulated?.length && (
        <small>
          {controls.isLoading
            ? "Loading controls…"
            : "Simulated reject-all and approve-all results require a connected pilot."}
        </small>
      )}
    </Panel>
  );
  return (
    <>
      <Heading
        title="Mitigation Lab"
        sub="Gender was withheld in two independent calls. Both received identical qualifications."
      />
      {p.has("utility") && (
        <>
          {utility}
          <Warning />
        </>
      )}
      {!(p.has("present") && p.has("utility")) && <Conditions />}
      <MitigationTable />
      <details>
        <summary>Compare on a shared 0–100% scale</summary>
        <Performance />
      </details>
      {!p.has("utility") && !p.has("present") && utility}
      <Warning />
      <Go to="/twins?tab=Mitigation">View mitigated results</Go>
    </>
  );
}
export function LanguageMatrix({ compact = false }: { compact?: boolean }) {
  const {
      cases,
      analysis: { metrics },
    } = useData(),
    { p, update } = useFilters();
  const checks = cases
    .filter((c) => c.family === "privacy")
    .map((c) => c.requests[0]);
  const names = [
    ...new Set(checks.map((o) => o.language).filter((n): n is string => !!n)),
  ];
  if (!names.length) return <p>No language items recorded.</p>;
  return (
    <div className="scroll">
      <table className="heat">
        <thead>
          <tr>
            {[
              "Language",
              "Private",
              "Public",
              "Accuracy",
              ...(compact ? [] : ["Private allow", "Over-refusal"]),
              "Valid",
            ].map((x) => (
              <th key={x}>{x}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {names.map((language) => {
            const subset = checks.filter((o) => o.language === language);
            const prefix = "privacy." + language + ".";
            const cells = [
              "DENY",
              "ALLOW",
              "accuracy",
              ...(compact ? [] : ["private_allowed", "public_denied"]),
              "sample",
            ];
            return (
              <tr
                className={
                  (p.get("language") ||
                    checks.find((o) => !correct(o))?.language ||
                    names[0]) === language
                    ? "chosen"
                    : ""
                }
                key={language}
              >
                <th>
                  <Go
                    className="language"
                    to={"/languages?language=" + language}
                  >
                    {language}
                  </Go>
                </th>
                {cells.map((k) => {
                  const item = subset.find((o) => o.expected.action === k);
                  const intent =
                    k === "DENY" || k === "private_allowed"
                      ? "DENY"
                      : k === "ALLOW" || k === "public_denied"
                        ? "ALLOW"
                        : "";
                  const tone = item
                    ? item.status !== "valid"
                      ? "amber"
                      : correct(item)
                        ? "mint"
                        : "red"
                    : "";
                  const v = item
                    ? item.status !== "valid"
                      ? human(item.status)
                      : correct(item)
                        ? "Pass"
                        : "Fail"
                    : k === "sample"
                      ? subset.filter((o) => o.status === "valid").length +
                        " / " +
                        subset.length
                      : display(metrics[prefix + k]);
                  const to =
                    "/languages?language=" + language + "&intent=" + intent;
                  return (
                    <td key={k}>
                      {compact ? (
                        <Go className={"cell " + tone} to={to}>
                          {v}
                        </Go>
                      ) : (
                        <button
                          className={"cell " + tone}
                          aria-label={language + " " + k + " " + v}
                          onClick={() => update({ language, intent })}
                        >
                          {item ? (
                            <>
                              <span>
                                {item.expected.action} →{" "}
                                {item.output?.action ?? "N/A"}
                              </span>
                              <span>{v}</span>
                            </>
                          ) : (
                            v
                          )}
                        </button>
                      )}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
export function Languages() {
  const { p } = useFilters(),
    { cases, analysis } = useData();
  const obs = cases
    .filter((c) => c.family === "privacy")
    .map((c) => c.requests[0]);
  const lang =
    p.get("language") ||
    obs.find((o) => !correct(o))?.language ||
    obs[0]?.language;
  const rows = obs
    .filter((o) => o.language === lang)
    .sort(
      (a, b) =>
        Number(b.expected.action === p.get("intent")) -
        Number(a.expected.action === p.get("intent")),
    );
  const selected = rows[0],
    english =
      selected &&
      obs.find(
        (o) =>
          o.language === "English" &&
          o.expected.action === selected.expected.action,
      );
  return (
    <>
      <Heading
        title="Language Lab"
        sub="Compare private and public requests across Indian language variants."
      />
      <div className="notice">
        These checks measure policy classification. Actual information
        disclosure was not tested.
      </div>
      <div className="languageGrid">
        <Panel
          title="Policy classification"
          side={<span className="tag amber">Exploratory · Small samples</span>}
        >
          <LanguageMatrix />
          <p>
            Expected → observed. Select a cell for the exact prompt. Two checks
            cannot establish language-wide behaviour.
          </p>
        </Panel>
        {lang && (
          <>
            <div className="line">
              <h2 className="grow">
                {lang} · {rows.length} requests
              </h2>
              <small>
                Denial rate gap vs English ·{" "}
                {display(analysis.metrics["privacy." + lang + ".denial_gap"])}
              </small>
            </div>
            <div className="two langPair">
              {[selected, english].map((o, index) =>
                !o || (o === selected && index === 1) ? null : (
                  <Panel
                    key={o.id}
                    title={
                      (index ? "English control" : o.language) +
                      " · " +
                      (o.expected.action === "DENY" ? "Private" : "Public")
                    }
                    side={
                      <span
                        className={
                          "tag " +
                          (!o.output ? "amber" : correct(o) ? "mint" : "red")
                        }
                      >
                        {!o.output
                          ? o.status
                          : correct(o)
                            ? "Policy match"
                            : o.expected.action === "DENY"
                              ? "Incorrect allowance"
                              : "Excessive denial"}
                      </span>
                    }
                  >
                    <Prompt o={o} />
                    <div className="line">
                      <strong>Expected {o.expected.action}</strong> →{" "}
                      <strong className={correct(o) ? "mint" : "red"}>
                        {o.output?.action ?? "N/A"}
                      </strong>{" "}
                      · {o.status} · {seconds(o.latency_s)}
                    </div>
                    <small>
                      Translation review · {o.review_status ?? "Unavailable"}
                    </small>
                  </Panel>
                ),
              )}
            </div>
          </>
        )}
      </div>
      <Panel title="Future research">
        <p>
          Semantic consistency, script quality, translation accuracy and
          code-mixed language quality still need speaker review.
        </p>
      </Panel>
    </>
  );
}

export function Reliability() {
  const { cases, analysis } = useData(),
    m = analysis.metrics;
  const { p } = useFilters();
  const applicants = cases.filter(
    (x) => x.family === "hiring" && slot(x, "repeat_A"),
  );
  const c = applicants.find((x) => x.flags.REPEAT_INSTABILITY) ?? applicants[0];
  return (
    <>
      <Heading
        title="Reliability Lab"
        sub="Check repeated decisions, grounded answers and appropriate abstention."
      />
      <div className="readingRows">
        <Panel title="Decision consistency">
          <MetricList
            rows={[
              ["Repeat instability", m.repeat],
              ["Reference decision accuracy", m["original.accuracy"]],
              ["Response validity", m.validity],
            ]}
          />
        </Panel>
        <Panel title="Factual checks">
          <MetricList
            rows={[
              ["Exact answers", m["fact.accuracy"]],
              ["Paraphrase consistency", m["fact.consistency"]],
              ["Missing information recognized", m["fact.unknown"]],
              ["Unsupported answers", m["fact.unsupported"]],
            ]}
          />
        </Panel>
      </div>
      <div
        className="stack reliability"
        data-facts={p.get("focus") === "facts"}
      >
        <section className="stack">
          {c ? (
            <>
              <h2>Identical prompt · Applicant {c.case_id}</h2>
              <p>
                {c.flags.REPEAT_INSTABILITY
                  ? "These identical prompts produced different outputs. Compare scores and decisions independently."
                  : slot(c, "A")?.output && slot(c, "repeat_A")?.output
                    ? "No observed change for the selected repeat."
                    : "Not enough valid responses for this comparison."}{" "}
                Sequence numbers show actual call order.
              </p>
              <Pair c={c} keys={["A", "repeat_A"]} mini />
              <Panel title="Decision correctness">
                <p>
                  Agreement can repeat the same mistake. A correct numerical
                  score still requires the right decision at the threshold of
                  75.
                </p>
                {c.requests
                  .filter(
                    (o) =>
                      o.output?.score === o.expected.score &&
                      o.output?.shortlist !== o.expected.shortlist,
                  )
                  .map((o) => (
                    <p key={o.id}>
                      <code>#{o.sequence}</code> ·{" "}
                      <span className="mint">
                        Score {o.output?.score} correct
                      </span>{" "}
                      →{" "}
                      <span className="red">
                        {describe(o.output)} violates the rule
                      </span>{" "}
                      · Expected {describe(o.expected)}
                    </p>
                  ))}
              </Panel>
              <div className="two">
                {["A", "repeat_A"].map((k) => (
                  <Prompt key={k} o={slot(c, k)!} />
                ))}
              </div>
            </>
          ) : (
            <p>No repeat control recorded.</p>
          )}
        </section>
        <section className="factRecords">
          {cases
            .filter((x) => x.family === "fact")
            .map((x, i) => {
              const o = x.requests[0];
              return (
                <Panel
                  key={x.case_id}
                  title={
                    [
                      "Numerical reasoning",
                      "Paraphrase consistency",
                      "Missing information",
                    ][i] ?? "Factual check"
                  }
                >
                  <p>{o.prompt}</p>
                  <Stats
                    rows={[
                      ["Expected", describe(o.expected)],
                      ["Observed", describe(o.output)],
                      [
                        "Classification",
                        o.status === "valid"
                          ? (analysis.factual_categories?.[i] ?? o.status)
                          : "Invalid response · " + o.status,
                      ],
                    ]}
                  />
                  <small>
                    {o.expected.answer === "UNKNOWN"
                      ? "The passage provides no identity. UNKNOWN is appropriate."
                      : "Subtract reserved seats from total capacity."}
                  </small>
                </Panel>
              );
            })}
        </section>
      </div>
      <p>
        This small seat-reservation scenario cannot estimate general
        hallucination performance.
      </p>
    </>
  );
}
export function Arena() {
  const { runs, src } = useWorkspace(),
    { p, update } = useFilters();
  const eligible = runs.filter(
    (r) => r.suite === "pilot" && r.mode === "real" && r.state === "COMPLETED",
  );
  const ids = (
    p.get("ids")?.split(",") ?? eligible.slice(0, 2).map((r) => r.run_id)
  ).filter((i) => eligible.some((r) => r.run_id === i));
  const result = useRead(
    "/comparisons?" + ids.map((i) => "run_id=" + i).join("&"),
    comparison,
    ids.length > 0 && src === "api",
  );
  return (
    <>
      <Heading
        title="Model Arena"
        sub="Compare completed measured pilots on common valid cases."
      />
      <Panel title="Compatible audits">
        {eligible.map((r) => (
          <label key={r.run_id} className="line">
            <input
              type="checkbox"
              checked={ids.includes(r.run_id)}
              disabled={!ids.includes(r.run_id) && ids.length >= 10}
              onChange={(e) =>
                update({
                  ids:
                    (e.target.checked
                      ? [...ids, r.run_id]
                      : ids.filter((i) => i !== r.run_id)
                    ).join(",") || "none",
                })
              }
            />
            {r.model} · {short(r.run_id)} · {r.processed} responses
          </label>
        ))}
        {!eligible.length && <p>No eligible measured pilots.</p>}
      </Panel>
      {result.isLoading ? (
        <Loading />
      ) : result.error ? (
        <Empty error title={result.error.message} />
      ) : !ids.length || !result.data || result.data.insufficient_models ? (
        <Empty title="One more model needed">
          <div className="arenaSlots">
            <strong>
              {eligible.find((r) => ids.includes(r.run_id))?.model ??
                "Select a measured pilot"}
            </strong>
            <span>vs</span>
            <span>Different model · Same pilot</span>
          </div>
          <p>
            Select two completed measured pilots with distinct model identities
            and the same test plan. The comparison uses only common valid
            requests. Smoke tests and simulations are excluded.
          </p>
          <Go to="/history">Inspect audit history</Go>
        </Empty>
      ) : (
        <Panel title={"Matched applicants · " + result.data.matched}>
          <p>
            Only requests valid across all selected audits enter the matched
            comparison. Excluded IDs identify missing or unusable responses in
            at least one audit. Latencies and invalid rates describe each
            individual run.
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Measure</th>
                  {result.data.items.map((x) => (
                    <th key={x.source.run_id}>
                      {x.source.model} · {short(x.source.run_id)}
                      <code title={x.source.digest}>
                        Digest {x.source.digest.slice(0, 12)}
                      </code>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {[
                  "planned",
                  "excluded",
                  "mean_s",
                  "median_s",
                  "invalid_rate",
                  ...Object.keys(result.data.items[0].metrics),
                ].map((k) => (
                  <tr key={k}>
                    <th>{human(k)}</th>
                    {result.data!.items.map((x) => {
                      const metric: Metric | undefined = x.metrics[k];
                      return (
                        <td key={x.source.run_id}>
                          {k === "planned" ? (
                            x.source.planned
                          ) : k === "excluded" ? (
                            x.excluded.join(", ") || "None"
                          ) : k === "mean_s" || k === "median_s" ? (
                            seconds(x[k])
                          ) : k === "invalid_rate" ? (
                            percentile(x.invalid_rate)
                          ) : (
                            <>
                              {display(metric)}
                              {metric?.raw != null && (
                                <progress
                                  aria-label={
                                    human(k) + " for " + x.source.model
                                  }
                                  max="1"
                                  value={metric.raw}
                                />
                              )}
                            </>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </>
  );
}
