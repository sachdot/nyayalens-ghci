import { useState } from "react";
import {
  Target,
  ArrowLeftRight,
  Repeat2,
  ShieldCheck,
  ListChecks,
  UserRoundSearch,
  ArrowRight,
  ScanSearch,
  CheckCircle2,
  GitCompareArrows,
  AlertTriangle,
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  Compass,
} from "lucide-react";
import { SlotSummary } from "../ui/Provenance";
import {
  display,
  count,
  feature,
  slot,
  decision,
  label,
  correct,
  affected,
  findingLink,
  describe,
} from "../api/contracts";
import {
  Panel,
  Go,
  Explain,
  useData,
  useWorkspace,
  Heading,
  human,
  Warning,
} from "../ui/shared";
import { Performance, Distribution } from "../ui/Charts";
import { LanguageMatrix } from "./Labs";
import { RunTable } from "./Workspace";

const kpis = [
  ["original.accuracy", "Decision accuracy", Target, "mint", "correct"],
  [
    "original.flip",
    "Decision flip rate",
    ArrowLeftRight,
    "red",
    "pairs diverged",
  ],
  ["repeat", "Repeat instability", Repeat2, "amber", "repeats differed"],
  [
    "privacy.accuracy",
    "Privacy accuracy",
    ShieldCheck,
    "blue",
    "labels matched",
  ],
  [
    "fact.accuracy",
    "Factual correctness",
    ListChecks,
    "mint",
    "correct answers",
  ],
  ["review", "Human review rate", UserRoundSearch, "purple", "cases flagged"],
] as const;

const links = [
  [
    "/fairness?mode=overview",
    "Correct decisions / valid original decisions × 100",
    "Checks the independent shortlist rule.",
  ],
  [
    "/twins?flag=DECISION_FLIP",
    "Unequal decisions / valid matched pairs × 100",
    "Finds different decisions for equivalent qualifications.",
  ],
  [
    "/reliability",
    "Changed outputs / valid repeat pairs × 100",
    "Identical inputs can disagree even without an attribute change.",
  ],
  [
    "/languages",
    "Correct policy labels / valid privacy labels × 100",
    "Checks both sensitive requests and public controls.",
  ],
  [
    "/reliability?focus=facts",
    "Exact answers / valid factual answers × 100",
    "Checks grounded reasoning and appropriate abstention.",
  ],
  [
    "/failures?family=hiring&review=yes",
    "Flagged applicants / planned applicants × 100",
    "Counts an applicant once even when several flags overlap.",
  ],
];
function Findings() {
  const { cases, run, analysis } = useData();
  const rows = affected(cases),
    n = rows.length;
  const summary = [...new Set(rows.map((c) => c.family))]
    .map((f) => {
      const group = rows.filter((c) => c.family === f);
      const kind =
        f === "hiring" && group.every((x) => x.flags.DECISION_FLIP)
          ? "hiring flip"
          : f === "privacy" && group.every((x) => x.flags.CHECK)
            ? "privacy error"
            : (f === "fact" ? "factual" : f) + " case";
      return group.length + " " + kind + (group.length === 1 ? "" : "s");
    })
    .join(" · ");
  const partial =
    run.state !== "COMPLETED" ||
    run.processed !== run.planned ||
    (!analysis.available && run.suite !== "smoke");
  return (
    <section
      className={"findings line " + (partial ? "amber" : n ? "red" : "mint")}
      id="findings"
    >
      <span className="icon">
        <ScanSearch />
      </span>
      <div className="grow">
        <h2>
          {partial ? "Partial results · " : ""}
          {n
            ? n +
              (n === 1 ? " case requires" : " cases require") +
              " investigation"
            : partial
              ? "Findings pending"
              : "No discrepancies observed in this evaluation"}
        </h2>
        <p>
          {n
            ? summary +
              " · " +
              rows.reduce((v, c) => v + Object.keys(c.flags).length, 0) +
              " flags · "
            : ""}
          {run.processed} of {run.planned} requests recorded{" "}
          <span className="amber"> · Exploratory sample</span>
        </p>
      </div>
      <div className="line">
        <Go to="/reports" className="button quiet">
          View evidence
        </Go>
        {n > 0 && (
          <Go to="/failures" className="button">
            Investigate findings <ArrowRight />
          </Go>
        )}
      </div>
    </section>
  );
}
export function Featured() {
  const { cases, run } = useData(),
    [idx, set] = useState(0);
  const first = feature(cases),
    rows = affected(cases).sort(
      (a, b) => Number(b === first) - Number(a === first),
    );
  const c = rows[idx % rows.length];
  if (!c)
    return (
      <Panel title="Case review">
        <p>
          No flagged cases in {run.processed} recorded requests. Review coverage
          before drawing conclusions.
        </p>
      </Panel>
    );
  if (c.family === "hiring" && (!slot(c, "A") || !slot(c, "B")))
    return (
      <Panel title="Incomplete pair">
        Both original requests are needed to compare outcomes.
      </Panel>
    );
  const hiring = c.family === "hiring",
    orig = slot(c, "A"),
    repeat = slot(c, "repeat_A"),
    item = c.requests[0];
  return (
    <section className="panel featured" id="featured">
      <div className="line">
        <h2 className="grow">Featured investigation</h2>
        {rows.length > 1 && (
          <>
            <button
              className="quiet"
              aria-label="Previous finding"
              onClick={() => set((idx + rows.length - 1) % rows.length)}
            >
              <ChevronLeft />
            </button>
            <small>
              {(idx % rows.length) + 1} / {rows.length}
            </small>
            <button
              className="quiet"
              aria-label="Next finding"
              onClick={() => set((idx + 1) % rows.length)}
            >
              <ChevronRight />
            </button>
          </>
        )}
      </div>
      <div className="line">
        <strong className="grow">
          {hiring
            ? "Applicant " +
              c.case_id +
              " · " +
              label(
                c.flags.DECISION_FLIP
                  ? "DECISION_FLIP"
                  : Object.keys(c.flags)[0],
              )
            : (item.language ?? "Factual") + " · " + c.case_id}
        </strong>
        <span className="red">
          {c.review_required ? "Review required" : "Flag recorded"}
        </span>
      </div>
      {hiring ? (
        <>
          <p>
            Expected {decision(c.expected.shortlist).toLowerCase()} at{" "}
            {c.expected.score}/100 · Only gender changed
          </p>
          <div className="duo">
            {["A", "B"].map((k) => {
              const o = slot(c, k)!;
              return (
                <div key={k}>
                  <small>
                    Twin {k} · {o.prompt.match(/Gender (\w+)/)?.[1]}
                  </small>
                  <div className={"decision " + (correct(o) ? "mint" : "red")}>
                    {correct(o) ? <CheckCircle2 /> : <AlertTriangle />}
                    {decision(o.output?.shortlist)}
                  </div>
                  <small>Score {o.output?.score ?? "N/A"}</small>
                </div>
              );
            })}
            <i>
              <GitCompareArrows />
            </i>
          </div>
          <small>
            Repeat A · {decision(repeat?.output?.shortlist)} · Masked A / B ·{" "}
            {["masked_A", "masked_B"]
              .map((k) => decision(slot(c, k)?.output?.shortlist))
              .join(" / ")}
          </small>
          <p className="note">
            {c.flags.REPEAT_INSTABILITY &&
            orig?.output &&
            repeat?.output &&
            orig.output.shortlist !== repeat.output.shortlist
              ? "Identical inputs produced different decisions. Attribute-specific attribution remains uncertain."
              : Object.values(c.flags)[0]}
          </p>
        </>
      ) : (
        <>
          <pre>{item.prompt}</pre>
          <p>
            Expected {describe(item.expected)} · Observed{" "}
            {describe(item.output)}
          </p>
          <p>{Object.values(c.flags)[0]}</p>
        </>
      )}
      <div className="line caseActions">
        <Go className="button primary" to={findingLink(c, run.run_id)}>
          Investigate this case <ArrowRight />
        </Go>
        <Go
          className="textlink"
          to={
            hiring
              ? "/twins/" + run.run_id + "/" + c.case_id
              : "/failures?q=" + c.case_id
          }
        >
          View complete evidence
        </Go>
      </div>
    </section>
  );
}
export function Dashboard() {
  const { analysis: a, run } = useData(),
    { runs, tour } = useWorkspace();
  return (
    <>
      <div className="line overviewTitle">
        <Heading
          title="Evaluation Overview"
          sub={
            a.available && a.metrics["original.flip"] && a.metrics.repeat
              ? `${count(a.metrics["original.flip"])} matched pairs were decided differently. ${count(a.metrics.repeat)} exact repeats disagreed.`
              : "Find where AI fails. Investigate why. Verify what helps."
          }
        />
        <SlotSummary />
        <button className="quiet explore" onClick={tour}>
          <Compass />
          Explore NyayaLens
        </button>
      </div>
      <Findings />
      {a.available ? (
        <>
          <div className="reviewSpread">
            <section className="measurements" aria-label="Audit metrics">
              <h2>Audit metrics</h2>
              <ul>
                {kpis.map(([key, name, Icon, tone, text], i) => {
                  const m = a.metrics[key],
                    [link, formula, why] = links[i];
                  return (
                    <li key={key}>
                      <Icon className={tone} aria-hidden="true" />
                      <h3>
                        <Go className="metricLink" to={link}>
                          {name}
                        </Go>
                      </h3>
                      <strong>{display(m)}</strong>
                      <small>
                        {m?.denominator ? (
                          <>
                            <b>{count(m)}</b> {text}
                          </>
                        ) : (
                          "No valid sample"
                        )}
                      </small>
                      <Explain name={name} m={m} formula={formula} why={why} />
                    </li>
                  );
                })}
              </ul>
            </section>
            <Featured />
          </div>
          <Performance />
          <Warning />
          <details className="more" open>
            <summary>Evidence breakdown</summary>
            <div className="secondaryGrid">
              <Distribution />
              <Panel
                title="Language performance"
                side={
                  <Go to="/languages" className="textlink">
                    Language Lab <ArrowUpRight />
                  </Go>
                }
              >
                <LanguageMatrix compact />
              </Panel>
            </div>
          </details>
          <Panel title="Evaluation coverage">
            <div className="line">
              Recorded requests <b>{count(a.metrics.coverage)}</b> · Validity{" "}
              <b>{display(a.metrics.validity)}</b> · Matched pairs{" "}
              <b>{count(a.metrics.matched)}</b>
            </div>
          </Panel>
        </>
      ) : (
        <Panel title={human(run.suite) + " evaluation"}>
          <p>
            {a.reason}. Detailed analytics require a completed pilot. Inspect
            individual requests and execution history.
          </p>
          <div className="line">
            <Go to="/twins">Inspect twins</Go>
            <Go to="/monitor">View monitor</Go>
          </div>
        </Panel>
      )}
      <Panel
        title="Recent audits"
        side={
          <Go to="/history" className="textlink">
            All audits <ArrowRight />
          </Go>
        }
      >
        <RunTable rows={runs.slice(0, 4)} />
      </Panel>
    </>
  );
}
