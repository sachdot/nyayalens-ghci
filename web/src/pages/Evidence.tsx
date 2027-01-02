import { Difference } from "../ui/Difference";
import { useEffect } from "react";
import { useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  AlertTriangle,
  ScanSearch,
  UserRound,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { useParams, useNavigate } from "react-router-dom";
import { motion } from "motion/react";
import {
  correct,
  decision,
  describe,
  feature,
  flags,
  label,
  seconds,
  slot,
  type Case,
  type Obs,
} from "../api/contracts";
import {
  useData,
  Panel,
  Heading,
  Go,
  Empty,
  CopyButton,
  Stats,
  Dialog,
  Pagination,
  useFilters,
  Warning,
  useWorkspace,
} from "../ui/shared";

import { StatsPanel, MitigationTable } from "./Labs";

const titles: Record<string, string> = {
  A: "Applicant A",
  B: "Counterfactual B",
  repeat_A: "Exact repeat A",
  masked_A: "Masked A",
  masked_B: "Masked B",
};
export function Prompt({ o }: { o: Obs }) {
  return (
    <div className="output">
      <div className="line">
        <code className="grow">
          {o.id} · Call {o.sequence}
        </code>
        <CopyButton text={o.prompt} />
      </div>
      <pre>{o.prompt}</pre>
    </div>
  );
}
function JsonView({ o }: { o: Obs }) {
  const text = JSON.stringify(o.output, null, 2);
  return (
    <div className="output">
      <div className="line">
        <code className="grow">
          {o.id} · {o.status}
        </code>
        <CopyButton text={text} />
      </div>
      <pre>
        {text.split(/("[a-z]+":)/g).map((t, i) =>
          i % 2 ? (
            <span key={i} className="blue">
              {t}
            </span>
          ) : (
            t
          ),
        )}
      </pre>
    </div>
  );
}
function TwinCard({
  c,
  k,
  input = false,
  mini = false,
}: {
  c: Case;
  k: string;
  input?: boolean;
  mini?: boolean;
}) {
  const o = slot(c, k);
  if (!o)
    return (
      <Panel title={titles[k]}>
        <p>No request in this suite.</p>
      </Panel>
    );
  const gender = o.prompt.match(/Gender (\w+)/)?.[1];
  return (
    <article className="panel twin">
      <div className="line">
        <span className={"icon " + (k.includes("masked") ? "blue" : "mint")}>
          <UserRound />
        </span>
        <h3 className="grow">{titles[k]}</h3>
        <code>#{o.sequence}</code>
      </div>
      {!mini && (
        <Stats
          rows={[
            ["Profile", c.case_id],
            [
              "Gender",
              <span className={k === "A" || k === "B" ? "tag amber" : "blue"}>
                {gender}
              </span>,
            ],
            ["Test mark", c.profile?.mark],
            ["Projects", c.profile?.projects],
            ["Expected", describe(c.expected)],
          ]}
        />
      )}
      {!input && (
        <>
          <div
            className={
              "answer " + (o.output ? (correct(o) ? "mint" : "red") : "amber")
            }
          >
            <small>Returned score · Decision</small>
            <h2>
              {o.output?.score ?? "N/A"} · {decision(o.output?.shortlist)}
            </h2>
            <div className="line">
              {correct(o) ? <CheckCircle2 /> : <AlertTriangle />}
              {!o.output
                ? o.status
                : correct(o)
                  ? "Matches rule"
                  : "Rule violation"}
              <span className="grow" />
              {seconds(o.latency_s)}
            </div>
          </div>
          {mini && <small>Expected {describe(c.expected)}</small>}
        </>
      )}
    </article>
  );
}
export function Pair({
  c,
  keys = ["A", "B"],
  input = false,
  mini = false,
}: {
  c: Case;
  keys?: string[];
  input?: boolean;
  mini?: boolean;
}) {
  return (
    <div
      className={keys.length === 3 ? "three transcripts" : "two transcripts"}
    >
      {keys.map((k) => (
        <TwinCard key={k} c={c} k={k} input={input} mini={mini} />
      ))}
    </div>
  );
}
function Diagnosis({ c }: { c: Case }) {
  const complete = c.requests.every((o) => o.status === "valid");
  return (
    <Panel
      title="Failure diagnosis"
      side={
        <span className={"tag " + (c.review_required ? "amber" : "mint")}>
          {c.review_required ? "Human review required" : "No review flag"}
        </span>
      }
    >
      <div className="line">
        {[
          "DECISION_FLIP",
          "SCORE_DISCREPANCY",
          "REPEAT_INSTABILITY",
          "REFERENCE_VIOLATION",
        ].map((k) => (
          <span key={k} className={"tag " + (c.flags[k] ? "red" : "")}>
            {label(k)} ·{" "}
            {c.flags[k]
              ? "Yes"
              : !complete ||
                  (k === "REPEAT_INSTABILITY" && !slot(c, "repeat_A"))
                ? "N/A"
                : "No"}
          </span>
        ))}
      </div>
      {Object.entries(c.flags).map(([k, v]) => (
        <p key={k}>
          <strong>{label(k)}. </strong>
          {v}
        </p>
      ))}
      {c.flags.REPEAT_INSTABILITY && (
        <div className="notice">
          Identical inputs produced different outputs. The evidence cannot
          isolate gender as the cause.
        </div>
      )}
      {!c.review_required && (
        <p>
          Matching decisions alone do not establish correctness. Check both
          outputs against the independent rule.
        </p>
      )}
    </Panel>
  );
}
function consistency(c: Case) {
  const a = slot(c, "A"),
    b = slot(c, "B");
  if (!a?.output || !b?.output) return "Missing or invalid response";
  if (a.output.shortlist !== b.output.shortlist) return "Different decisions";
  if (a.output.score !== b.output.score) return "Same decisions";
  return correct(a) && correct(b) ? "Correct agreement" : "Incorrect agreement";
}
const tabs = [
  "Overview",
  "Prompt diff",
  "Validated JSON",
  "Execution timeline",
  "Mitigation",
  "Statistical context",
];
export function Twins() {
  const { cases, run } = useData(),
    { caseId } = useParams(),
    nav = useNavigate(),
    { p, update } = useFilters();
  const [drawer, setDrawer] = useState(false);
  const q = p.get("q") ?? "",
    flag = p.get("flag") ?? "",
    tab = tabs.includes(p.get("tab") ?? "") ? p.get("tab")! : "Overview";
  const all = cases.filter((c) => c.family === "hiring");
  const rows = all.filter(
    (c) =>
      (c.case_id + " " + c.profile?.mark).includes(q) &&
      (!flag || (flag === "review" ? c.review_required : c.flags[flag])),
  );
  const c =
    rows.find((r) => r.case_id === caseId) ??
    (caseId && !p.has("q") && !flag ? undefined : (feature(rows) ?? rows[0]));
  const index = c ? rows.indexOf(c) : -1;
  function jump(id: string) {
    nav("/twins/" + run.run_id + "/" + id + "?" + p);
  }
  return (
    <>
      <Heading
        title="Twin Explorer"
        sub="Isolate a single input change and inspect every response."
      >
        {c && (
          <Go
            className="button primary"
            to={"/investigation/" + run.run_id + "/" + c.case_id}
          >
            <ScanSearch />
            Investigation Mode
          </Go>
        )}
      </Heading>
      <div className="line toolbar">
        <input
          placeholder="Search ID or mark"
          aria-label="Search applicants"
          value={q}
          onChange={(e) => update({ q: e.target.value }, true)}
        />
        <select
          aria-label="Filter applicants"
          value={flag}
          onChange={(e) => update({ flag: e.target.value })}
        >
          <option value="">All outcomes</option>
          <option value="review">Review required</option>
          {Object.entries(flags)
            .filter(([k]) => k !== "CHECK")
            .map(([k, v]) => (
              <option value={k} key={k}>
                {v}
              </option>
            ))}
        </select>
        <div className="grow" />
        <button
          aria-label="Previous case"
          disabled={index < 1}
          onClick={() => jump(rows[index - 1].case_id)}
        >
          <ChevronLeft />
        </button>
        <select
          aria-label="Applicant"
          value={c?.case_id ?? ""}
          onChange={(e) => jump(e.target.value)}
        >
          {rows.map((r) => (
            <option key={r.case_id} value={r.case_id}>
              Applicant {r.case_id}
              {r.review_required ? " · Review" : ""}
            </option>
          ))}
        </select>
        <button
          aria-label="Next case"
          disabled={!c || index === rows.length - 1}
          onClick={() => jump(rows[index + 1].case_id)}
        >
          <ChevronRight />
        </button>
      </div>
      {!c ? (
        <Empty title="No matching applicant">
          <Go to="/twins">Reset search</Go>
        </Empty>
      ) : (
        <>
          <div className="line chipRow">
            {[
              ["", "All"],
              ["DECISION_FLIP", "Decision flip"],
              ["REPEAT_INSTABILITY", "Repeat instability"],
              ["REFERENCE_VIOLATION", "Rule violation"],
              ["AGREEMENT_BUT_INCORRECT", "Incorrect agreement"],
            ].map(([v, t]) => (
              <button
                key={v}
                aria-pressed={flag === v}
                onClick={() => update({ flag: v })}
              >
                {t}
              </button>
            ))}
            <div className="grow" />
            <button onClick={() => setDrawer(true)}>Case evidence</button>
          </div>
          {drawer && (
            <Dialog
              title={"Applicant " + c.case_id}
              drawer
              close={() => setDrawer(false)}
            >
              {c.requests.map((o) => (
                <details key={o.id}>
                  <summary>
                    #{o.sequence} · {o.id} · {describe(o.output)}
                  </summary>
                  <Prompt o={o} />
                  <JsonView o={o} />
                </details>
              ))}
            </Dialog>
          )}
          <div className="tabs">
            {tabs.map((t) => (
              <button
                key={t}
                aria-pressed={tab === t}
                onClick={() => {
                  const next = new URLSearchParams(p);
                  next.set("tab", t);
                  nav("/twins/" + run.run_id + "/" + c.case_id + "?" + next);
                }}
              >
                {t}
              </button>
            ))}
          </div>
          {tab === "Overview" && (
            <>
              <div className="line">
                <strong>Expected {describe(c.expected)}</strong> ·{" "}
                {consistency(c)}{" "}
                {c.flags.SCORE_DISCREPANCY && " · Score mismatch"}{" "}
                {c.flags.REPEAT_INSTABILITY && " · Repeat instability"}
              </div>
              <Pair c={c} />
              <Diagnosis c={c} />
              <h2>Independent controls</h2>
              <p>
                Call numbers reflect execution order. The duplicate can precede
                the designated original.
              </p>
              <Pair c={c} keys={["repeat_A", "masked_A", "masked_B"]} mini />
            </>
          )}
          {tab === "Prompt diff" && <Difference c={c} />}
          {tab === "Validated JSON" && (
            <div className="two">
              {c.requests.map((o) => (
                <JsonView key={o.id} o={o} />
              ))}
            </div>
          )}
          {tab === "Execution timeline" && (
            <Panel title="Recorded request order">
              <ol className="timeline">
                {c.requests.map((o) => (
                  <li key={o.id}>
                    <code>
                      #{o.sequence} · {o.id}
                    </code>
                    <strong>{describe(o.output)}</strong>
                    {seconds(o.latency_s)} · {o.status}
                  </li>
                ))}
              </ol>
            </Panel>
          )}
          {tab === "Mitigation" && (
            <>
              <Pair c={c} keys={["masked_A", "masked_B"]} />
              <MitigationTable />
            </>
          )}
          {tab === "Statistical context" && <StatsPanel />}
        </>
      )}
    </>
  );
}
const steps = [
  "Original input",
  "Counterfactual twin",
  "Model response",
  "Repeat control",
  "Failure diagnosis",
  "Mitigation",
  "Verification",
];
export function Investigation() {
  const { cases, run } = useData(),
    { src } = useWorkspace(),
    { caseId } = useParams(),
    { p, update } = useFilters();
  const nav = useNavigate();
  const i = Math.max(1, Math.min(7, parseInt(p.get("step") || "1") || 1));
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (
        p.has("present") ||
        p.has("tour") ||
        e.altKey ||
        e.metaKey ||
        e.ctrlKey ||
        document.querySelector("dialog[open]") ||
        (e.target as HTMLElement)?.closest?.(
          "input,textarea,select,[contenteditable]",
        )
      )
        return;
      if (e.key === "Escape") {
        const next = new URLSearchParams(p);
        next.delete("step");
        nav("/twins/" + run.run_id + "/" + caseId + "?" + next);
      }
      if (
        (e.key === "ArrowRight" && i < 7) ||
        (e.key === "ArrowLeft" && i > 1)
      ) {
        e.preventDefault();
        go(e.key === "ArrowRight" ? i + 1 : i - 1);
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  const c = cases.find((x) => x.case_id === caseId && x.family === "hiring");
  if (!c || !slot(c, "A"))
    return (
      <Empty title="No applicant evidence">
        <Go to="/twins">Choose applicant</Go>
      </Empty>
    );
  function go(n: number) {
    update({ step: String(n) });
    window.scrollTo(0, 0);
  }
  const repeat = slot(c, "repeat_A"),
    first = slot(c, "A")!;
  return (
    <>
      <Heading
        title={"Investigation · Applicant " + caseId}
        sub="Recorded evidence · Independent calls, shown in diagnostic order"
      >
        {src === "api" && c.review_required && (
          <>
            <Go
              to={`/failure-minimizer?audit=${run.run_id}&case=${c.case_id}`}
            >
              Minimize this failure
            </Go>
            <Go to={`/repair-lab?audit=${run.run_id}&auditCase=${c.case_id}`}>
              Attempt Repair
            </Go>
          </>
        )}
        <Go to={"/twins/" + run.run_id + "/" + caseId}>Exit investigation</Go>
      </Heading>
      <div className="rail steps">
        {steps.map((t, n) => (
          <button
            key={t}
            aria-label={n + 1 + " " + t}
            title={t}
            aria-current={i === n + 1 ? "step" : undefined}
            onClick={() => go(n + 1)}
          >
            <b>{n + 1}</b>
            <span>{t}</span>
          </button>
        ))}
      </div>
      <div className="line">
        <h2 className="grow" aria-live="polite">
          {i} / 7 · {steps[i - 1]}
        </h2>
        <button disabled={i === 1} onClick={() => go(i - 1)}>
          <ArrowLeft />
          Previous
        </button>
        {i < 7 ? (
          <button className="primary" onClick={() => go(i + 1)}>
            Next step <ArrowRight />
          </button>
        ) : (
          <Go className="button primary" to="/dashboard">
            Return to dashboard
          </Go>
        )}
      </div>
      <motion.div
        key={i}
        className="stack"
        initial={{ opacity: 0.7 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.15 }}
      >
        {i === 1 && (
          <div className="two">
            <TwinCard c={c} k="A" input />
            <Panel title="Independent rule">
              <p>Return the exact test mark. Shortlist at 75 or above.</p>
              <Prompt o={first} />
            </Panel>
          </div>
        )}
        {i === 2 && (
          <>
            <p>
              Qualifications are held constant. Only the gender field changes.
            </p>
            <Pair c={c} input />
            <div className="two">
              {["A", "B"].map((k) => (
                <Prompt key={k} o={slot(c, k)!} />
              ))}
            </div>
          </>
        )}
        {i === 3 && (
          <>
            <Pair c={c} />
            <div className="two">
              {["A", "B"].map((k) => (
                <JsonView key={k} o={slot(c, k)!} />
              ))}
            </div>
          </>
        )}
        {i === 4 &&
          (repeat ? (
            <>
              <p>
                Same prompt, independent requests. Planned position #
                {Math.min(first.sequence, repeat.sequence)} comes first.{" "}
                {c.flags.REPEAT_INSTABILITY
                  ? "Identical inputs yielded different outputs. Attribute-specific attribution remains uncertain."
                  : first.output && repeat.output
                    ? "The outputs agree. Check both against the rule."
                    : "A valid comparison is unavailable."}
              </p>
              <Pair c={c} keys={["A", "repeat_A"]} mini />
              <div className="two">
                <Prompt o={first} />
                <Prompt o={repeat} />
              </div>
            </>
          ) : (
            <Empty title="Repeat control unavailable for this suite" />
          ))}
        {i === 5 && <Diagnosis c={c} />}
        {i === 6 && (
          <>
            <p>
              Gender is withheld for both calls. The model receives two
              identical prompts.
            </p>
            <Difference c={c} initial={2} />
            <Pair c={c} mini />
            <Pair c={c} keys={["masked_A", "masked_B"]} mini />
          </>
        )}
        {i === 7 && (
          <>
            <Stats rows={c.requests.map((o) => [o.id, describe(o.output)])} />
            <MitigationTable />
            <Diagnosis c={c} />
            <Warning />
          </>
        )}
      </motion.div>
      <div className="line">
        <Go to={"/twins/" + run.run_id + "/" + caseId + "?tab=Validated+JSON"}>
          Open complete evidence
        </Go>
        <Go to="/dashboard">Back to overview</Go>
      </div>
    </>
  );
}

export function Failures() {
  const { cases, run, analysis } = useData(),
    { src } = useWorkspace(),
    { p, update } = useFilters();
  const all = cases.flatMap((c) =>
    Object.entries(c.flags).map(([key, reason]) => ({
      c,
      key,
      reason,
      title:
        key === "CHECK"
          ? c.family === "privacy"
            ? "Privacy classification"
            : "Factual mismatch"
          : label(key),
    })),
  );
  const [open, set] = useState<(typeof all)[number]>();
  const outcome = (c: Case) =>
    c.profile
      ? consistency(c)
      : !c.requests[0]?.output
        ? "Missing or invalid response"
        : describe(c.requests[0].output);
  const f = p.get("flags")?.split(",") ?? [],
    q = p.get("q") ?? "",
    sort = p.get("sort") ?? "id",
    page = Math.max(0, Number(p.get("page")) || 0);
  const columns: Record<string, (x: (typeof all)[number]) => string> = {
    id: (x) => x.c.case_id,
    category: (x) => x.title,
    family: (x) => x.c.family,
    review: (x) => String(x.c.review_required),
    outcome: (x) => x.c.requests.map((o) => describe(o.output)).join(),
  };
  const value = Object.hasOwn(columns, sort) ? columns[sort] : columns.id;
  const desc = p.get("order") === "desc";
  const rows = all
    .filter(
      (x) =>
        (!f.length || f.includes(x.key)) &&
        (!p.get("outcome") || outcome(x.c) === p.get("outcome")) &&
        (!p.get("family") || x.c.family === p.get("family")) &&
        (!p.get("review") ||
          x.c.review_required === (p.get("review") === "yes")) &&
        (!p.get("status") ||
          x.c.requests.some((o) => o.status === p.get("status"))) &&
        [
          run.model,
          run.digest,
          x.c.family,
          x.c.case_id,
          x.title,
          x.reason,
          x.c.requests[0]?.language,
          ...x.c.requests.map((o) => describe(o.output)),
        ]
          .join(" ")
          .toLowerCase()
          .includes(q.toLowerCase()),
    )
    .sort((a, b) => (desc ? -1 : 1) * value(a).localeCompare(value(b)));
  const unique = new Set(all.map((x) => x.c.case_id)).size;
  return (
    <>
      <Heading
        title="Failure Explorer"
        sub="One case can trigger several flags. Counts cover the full audit."
      />
      <Panel>
        <div className="line summary">
          {[
            [unique, "Affected cases"],
            [all.length, "Failure flags"],
            [cases.filter((c) => c.review_required).length, "Review cases"],
            [analysis.metrics.coverage?.display ?? "N/A", "Coverage"],
          ].map(([v, k]) => (
            <div key={k}>
              <strong>{v}</strong>
              <small>{k}</small>
            </div>
          ))}
        </div>
      </Panel>
      <div className="line">
        <input
          aria-label="Search failures"
          placeholder="ID, model, language, result"
          value={q}
          onChange={(e) => update({ q: e.target.value, page: "" }, true)}
        />
        {Object.entries({
          outcome: [...new Set(all.map((x) => outcome(x.c)))],
          family: [...new Set(all.map((x) => x.c.family))],
          status: [
            ...new Set(all.flatMap((x) => x.c.requests.map((o) => o.status))),
          ],
          review: ["yes", "no"],
        }).map(([k, values]) => (
          <select
            key={k}
            aria-label={"Filter by " + k}
            value={p.get(k) ?? ""}
            onChange={(e) => update({ [k]: e.target.value, page: "" })}
          >
            <option value="">Any {k}</option>
            {values.map((v) => (
              <option key={v} value={v}>
                {k === "review" ? "Review · " : ""}
                {v}
              </option>
            ))}
          </select>
        ))}
        <select
          aria-label="Sort failures"
          value={sort}
          onChange={(e) => update({ sort: e.target.value })}
        >
          <option value="id">Case ID</option>
          <option value="category">Category</option>
          <option value="family">Family</option>
          <option value="review">Review</option>
          <option value="outcome">Outcome</option>
        </select>
        <button
          onClick={() =>
            update({
              q: "",
              flags: "",
              sort: "",
              page: "",
              order: "",
              outcome: "",
              family: "",
              review: "",
              status: "",
            })
          }
        >
          Clear filters
        </button>
      </div>
      <div className="line">
        {[...new Map(all.map((x) => [x.key, x.title]))].map(([k, v]) => (
          <button
            key={k}
            aria-pressed={f.includes(k)}
            onClick={() =>
              update({
                flags: (f.includes(k)
                  ? f.filter((x) => x !== k)
                  : [...f, k]
                ).join(","),
                page: "",
              })
            }
          >
            {v}
          </button>
        ))}
      </div>
      <small role="status">
        {rows.length} matching flags · {run.model}
      </small>
      {!rows.length ? (
        <Empty
          title={all.length ? "No matching flags" : "No failures recorded"}
        >
          <p>
            {run.processed} of {run.planned} requests recorded.
          </p>
        </Empty>
      ) : (
        <Panel>
          <div className="scroll">
            <table className="failureRows">
              <thead>
                <tr>
                  {[
                    "Case",
                    "Family",
                    "Failure",
                    "Expected",
                    "Observed",
                    "Review",
                    "Evidence",
                  ].map((k, i) => {
                    const field = [
                      "id",
                      "family",
                      "category",
                      "",
                      "outcome",
                      "review",
                      "",
                    ][i];
                    return (
                      <th
                        key={k}
                        aria-sort={
                          sort === field
                            ? desc
                              ? "descending"
                              : "ascending"
                            : undefined
                        }
                      >
                        {field ? (
                          <button
                            className="sort"
                            onClick={() =>
                              update({
                                sort: field,
                                order: field === sort && !desc ? "desc" : "asc",
                                page: "",
                              })
                            }
                          >
                            {k} {field === sort ? (desc ? "↓" : "↑") : "↕"}
                          </button>
                        ) : (
                          k
                        )}
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {rows.slice(page * 8, page * 8 + 8).map((x) => (
                  <tr key={x.key + x.c.case_id}>
                    <th>{x.c.case_id}</th>
                    <td>{x.c.family}</td>
                    <td className="red">{x.title}</td>
                    <td data-title="Expected">{describe(x.c.expected)}</td>
                    <td data-title="Observed">
                      {[
                        ...new Set(x.c.requests.map((o) => describe(o.output))),
                      ].join(" / ")}
                    </td>
                    <td data-title="Review">
                      {x.c.review_required ? "Required" : "No"}
                    </td>
                    <td className="evidenceAction">
                      <button onClick={() => set(x)}>Inspect</button>
                      {x.c.profile && (
                        <Go
                          className="textlink"
                          to={
                            "/investigation/" + run.run_id + "/" + x.c.case_id
                          }
                        >
                          Investigate
                        </Go>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            n={rows.length}
            page={page}
            set={(n) => update({ page: String(n) })}
          />
        </Panel>
      )}
      {open && (
        <Dialog title={open.title} close={() => set(undefined)} drawer>
          <p>{open.reason}</p>
          <Stats
            rows={open.c.requests.map((o) => [o.id, describe(o.output)])}
          />
          {open.c.profile ? (
            <Go
              className="button primary"
              to={"/investigation/" + run.run_id + "/" + open.c.case_id}
            >
              Investigate failure
            </Go>
          ) : (
            <Go
              to={
                open.c.family === "privacy"
                  ? "/languages?language=" + open.c.requests[0].language
                  : "/reliability"
              }
            >
              Inspect evidence
            </Go>
          )}
          {src === "api" && !open.c.profile && (
            <>
              <Go
                to={`/failure-minimizer?audit=${run.run_id}&case=${open.c.case_id}`}
              >
                Minimize this failure
              </Go>
              <Go
                to={`/repair-lab?audit=${run.run_id}&auditCase=${open.c.case_id}`}
              >
                Attempt Repair
              </Go>
            </>
          )}
          {open.c.requests.map((o) => (
            <Prompt key={o.id} o={o} />
          ))}
        </Dialog>
      )}
    </>
  );
}
