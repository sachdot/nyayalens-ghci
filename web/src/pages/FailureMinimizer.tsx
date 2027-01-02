import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Play, Wrench } from "lucide-react";
import { read, staticDemo, useRead } from "../api/client";
import { health as healthSchema, short } from "../api/contracts";
import { active, type Output } from "../api/discovery";
import {
  controlMinimization,
  packagePath,
  startMinimization,
  useMinimization,
  useMinimizations,
  useSource,
  type Minimization,
  type Preview,
  type SourceRef,
} from "../api/minimizer";
import { PromptPair } from "../ui/PromptPair";
import {
  Empty,
  Go,
  Heading,
  human,
  Loading,
  Panel,
  Stats,
  useFilters,
} from "../ui/shared";

const show = (o: Output | null) =>
  o
    ? Object.entries(o)
        .map(([k, v]) => `${human(k)}: ${v}`)
        .join(" · ")
    : "None. Fact removed";

const outcomes: Record<string, [string, string, string]> = {
  running: ["In progress", "blue", "The search has not finished."],
  reduced: [
    "Reduced and verified",
    "mint",
    "A smaller input reproduced the same failure.",
  ],
  not_reducible: [
    "No reduction found",
    "blue",
    "The full input reproduces the failure, and no tested removal kept it.",
  ],
  unreduced: [
    "Stopped before reducing",
    "amber",
    "The request limit ended the search before anything could be removed.",
  ],
  incomplete: [
    "Stopped early",
    "amber",
    "The run ended before the final input was verified, so no reduction is claimed.",
  ],
  unverified: [
    "Not verified",
    "amber",
    "The final input did not reproduce the failure often enough. Treat it as intermittent.",
  ],
  baseline_not_reproduced: [
    "Could not reproduce",
    "amber",
    "The full input did not reproduce the recorded failure often enough, so nothing was removed.",
  ],
};
const stops: Record<string, string> = {
  search_complete: "No further removal was accepted.",
  budget: "The request limit was reached.",
  baseline_not_reproduced: "The full input did not reproduce the failure.",
  inference_unavailable:
    "Requests got no response. Check that Ollama is running, then start again.",
  cancelled: "Cancelled. Recorded evidence is kept.",
};
const verdicts: Record<string, [string, string]> = {
  reproduced: ["Failure reproduced", "mint"],
  not_reproduced: ["Failure lost", "blue"],
  intermittent: ["Intermittent, rejected", "amber"],
  inconclusive: ["No response, rejected", "amber"],
  invalid: ["Not sent", "purple"],
  running: ["Testing", "blue"],
  interrupted: ["Stopped", "amber"],
};
const percent = (v: number) => Math.round(v * 100) + "%";

export function FailureMinimizer() {
  const { p } = useFilters();
  const id = p.get("m") ?? "";
  const discovery = p.get("discovery"),
    node = p.get("node"),
    audit = p.get("audit"),
    caseId = p.get("case");
  const ref: SourceRef | null =
    discovery && node
      ? { discovery_run: discovery, node_id: node }
      : audit && caseId
        ? { audit_run: audit, case_id: caseId }
        : null;
  const heading = (
    <Heading
      title="Failure Minimizer"
      sub="Shrink a failing input while it still fails in the same way."
    />
  );
  if (staticDemo)
    return (
      <>
        {heading}
        <Empty title="Local execution required">
          <p>
            Minimizing sends requests to a model on your own computer. Open the
            local app to use it.
          </p>
        </Empty>
      </>
    );
  return (
    <>
      {heading}
      {id ? (
        <Result key={id} id={id} />
      ) : ref ? (
        <Setup key={JSON.stringify(ref)} source={ref} />
      ) : (
        <Saved />
      )}
    </>
  );
}

function Saved() {
  const q = useMinimizations(true);
  if (q.isLoading) return <Loading />;
  if (q.error)
    return (
      <Empty error title="Failure Minimizer unavailable">
        <p>{q.error.message}</p>
        <button onClick={() => void q.refetch()}>Retry</button>
      </Empty>
    );
  return (
    <>
      <Panel title="Choose a failure">
        <p>
          Open a failed test case in Failure Discovery, or a flagged applicant
          in an audit investigation, then choose Minimize this failure.
        </p>
        <div className="line">
          <Go to="/failure-discovery">Open Failure Discovery</Go>
          <Go to="/twins">Open Twin Explorer</Go>
        </div>
      </Panel>
      {q.data && q.data.length > 0 && (
        <Panel title="Saved minimizations">
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Failure</th>
                  <th>Model</th>
                  <th>State</th>
                  <th>Requests</th>
                  <th>Open</th>
                </tr>
              </thead>
              <tbody>
                {q.data.map((r) => (
                  <tr key={r.id}>
                    <th scope="row">
                      {r.title}
                      <code>{short(r.id)}</code>
                    </th>
                    <td>{r.model}</td>
                    <td>{human(r.state)}</td>
                    <td>
                      {r.processed}/{r.max_requests}
                    </td>
                    <td>
                      <Go to={"/failure-minimizer?m=" + r.id}>View</Go>
                    </td>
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

function Setup({ source }: { source: SourceRef }) {
  const q = useSource(source);
  if (q.isLoading) return <Loading />;
  if (!q.data)
    return (
      <Empty error title="This failure cannot be minimized">
        <p>{q.error?.message}</p>
        <Go to="/failure-minimizer">Back to Failure Minimizer</Go>
      </Empty>
    );
  return <Configure preview={q.data} source={source} />;
}

function Failing({ preview }: { preview: Omit<Preview, "limits"> }) {
  return (
    <>
      <p>
        <strong>Failure to preserve:</strong>{" "}
        {preview.target.codes.map(human).join(", ")}.{" "}
        {preview.target.sides
          .map(
            (s, i) =>
              `${preview.sides > 1 ? (i ? "Transformed" : "Original") + " decision" : "Decision"} ${s.decision}`,
          )
          .join(", ")}
        . A different failure does not count.
      </p>
      {preview.draft_language && (
        <p className="amber">
          This prompt contains a draft translation that a fluent speaker has not
          reviewed.
        </p>
      )}
    </>
  );
}

function Configure({
  preview,
  source,
}: {
  preview: Preview;
  source: SourceRef;
}) {
  const { update } = useFilters(),
    client = useQueryClient(),
    health = useRead("/health", healthSchema, true, 20000).data;
  const { limits, sides } = preview;
  const [values, set] = useState({
    repeats: limits.default_repeats,
    required: limits.default_repeats,
    verify_repeats: limits.default_verify,
    max_requests: limits.default_requests,
  });
  const needed = (values.repeats + values.verify_repeats) * sides;
  const fields: [keyof typeof values, string, number, number][] = [
    ["repeats", "Trials per candidate", 1, limits.repeats],
    ["required", "Trials that must fail the same way", 1, values.repeats || 1],
    ["verify_repeats", "Final verification trials", 1, limits.verify_repeats],
    ["max_requests", "Request limit", needed || 2, limits.max_requests],
  ];
  const wrong = fields.find(
    ([k, , min, max]) =>
      !Number.isInteger(values[k]) || values[k] < min || values[k] > max,
  );
  const problem = !health
    ? "The local API is not connected."
    : health.worker !== "running"
      ? "The execution worker is off. Restart the API with NYAYA_WORKER=1."
      : !health.ollama
        ? "Ollama is not running. NyayaLens never downloads models."
        : wrong
          ? `${wrong[1]} must be from ${wrong[2]} to ${wrong[3]}.`
          : "";
  const start = useMutation({
    mutationFn: () => startMinimization({ ...source, ...values }),
    onSuccess: (r) => {
      void client.invalidateQueries({ queryKey: ["minimizations"] });
      update({ m: r.id, discovery: "", node: "", audit: "", case: "" });
    },
  });
  return (
    <>
      <Panel title={"Failing input · " + preview.title}>
        <Failing preview={preview} />
        {preview.sides > 1 ? (
          <PromptPair
            left={preview.prompts[0]}
            right={preview.prompts[1]}
            names={["Original prompt", "Transformed prompt"]}
          />
        ) : (
          <pre>{preview.prompts[0]}</pre>
        )}
        <p>
          <strong>Can be removed if unnecessary:</strong>{" "}
          {preview.units.map((u) => u.label).join(", ") || "Nothing"}.
        </p>
        <small>
          Sentences that define the reference outcome are always kept.
          {preview.sides > 1 && " Both prompts are reduced together."}
        </small>
      </Panel>
      <Panel title="Inference budget">
        <div className="discoveryFields">
          {fields.map(([k, label, min, max]) => (
            <label key={k}>
              {label}
              <input
                type="number"
                min={min}
                max={max}
                value={Number.isNaN(values[k]) ? "" : values[k]}
                onChange={(e) =>
                  set({ ...values, [k]: e.target.valueAsNumber })
                }
              />
            </label>
          ))}
        </div>
        <div className="line">
          <button
            className="primary"
            disabled={!!problem || start.isPending}
            onClick={() => start.mutate()}
          >
            <Play />
            {start.isPending ? "Starting…" : "Start minimizing"}
          </button>
          <small className="grow" role="status">
            {problem ||
              `Sends at most ${values.max_requests} requests to ${preview.model}. Each trial sends ${sides} request${sides > 1 ? "s" : ""}. The full input is checked first.`}
          </small>
        </div>
        {start.error && (
          <p role="alert" className="red">
            {start.error.message}
          </p>
        )}
      </Panel>
    </>
  );
}

function Result({ id }: { id: string }) {
  const q = useMinimization(id);
  if (q.isLoading) return <Loading />;
  if (!q.data)
    return (
      <Empty error title="Minimization unavailable">
        <p>{q.error?.message}</p>
        <button onClick={() => void q.refetch()}>Retry</button>
      </Empty>
    );
  const data = q.data;
  return (
    <>
      {q.isError && (
        <p role="alert" className="red">
          Live updates stopped: {q.error.message} Showing the last received
          evidence.
        </p>
      )}
      <div className="notice">
        <span>
          Exploratory evidence. It is not a benchmark result, and the reduced
          input is not claimed to be the smallest possible.
        </span>
      </div>
      <div className="two discoveryTop">
        <Status data={data} />
        <Summary data={data} />
      </div>
      <Prompts data={data} />
      <div className="discoverySplit">
        <Timeline data={data} />
        <div className="stack">
          <Uncertainty data={data} />
          <Actions data={data} />
        </div>
      </div>
    </>
  );
}

function Status({ data }: { data: Minimization }) {
  const { run, inference } = data,
    client = useQueryClient();
  const control = useMutation({
    mutationFn: (action: string) => controlMinimization(run.id, action),
    onSettled: () => client.invalidateQueries({ queryKey: ["minimization"] }),
  });
  const live = active(run.state);
  const actions = [
    ...(["QUEUED", "RUNNING"].includes(run.state) ? ["pause"] : []),
    ...(["PAUSED", "INTERRUPTED"].includes(run.state) ? ["resume"] : []),
    ...(["QUEUED", "RUNNING", "PAUSING", "PAUSED", "INTERRUPTED"].includes(
      run.state,
    )
      ? ["cancel"]
      : []),
  ];
  const now = run.current;
  return (
    <Panel
      title="Inference used"
      side={<span className="tag blue">{human(run.state)}</span>}
    >
      <progress
        value={inference.sent}
        max={inference.limit}
        aria-label="Requests used"
      />
      <p role="status">
        <strong>
          {inference.sent} of {inference.limit} requests sent.
        </strong>{" "}
        {live
          ? now
            ? `${human(now.phase)}, trial ${now.trial}.`
            : "Waiting for the worker."
          : run.stop_reason
            ? (stops[run.stop_reason] ?? human(run.stop_reason))
            : "Resume to continue from the last recorded response."}
      </p>
      <Stats
        rows={[
          ["Checking the full input", inference.baseline],
          ["Testing removals", inference.reduction],
          ["Final verification", inference.verification],
          ["No response", inference.no_response],
          ["Transport retries", inference.transport_retries],
          ["Model", `${run.model} · ${run.digest.slice(0, 12)}`],
        ]}
      />
      {actions.length > 0 && (
        <div className="line">
          {actions.map((a) => (
            <button
              key={a}
              disabled={control.isPending}
              onClick={() => control.mutate(a)}
            >
              {human(a)}
            </button>
          ))}
        </div>
      )}
      {control.error && (
        <p role="alert" className="red">
          {control.error.message}
        </p>
      )}
    </Panel>
  );
}

function Summary({ data }: { data: Minimization }) {
  const [label, tone, sentence] = outcomes[data.outcome.status];
  const { reduction: r, success, baseline } = data;
  const verified = data.outcome.verified;
  const rate = (x: Minimization["success"]) =>
    x ? `${x.reproduced} of ${x.comparable} trials` : "Not measured yet";
  return (
    <Panel
      title="Result"
      side={<span className={"tag " + tone}>{label}</span>}
    >
      <p>{sentence}</p>
      <div className="minimizerFigures">
        <div>
          <strong>{verified ? r.percentage + "%" : "N/A"}</strong>
          <small>Input reduction (words)</small>
        </div>
        <div>
          <strong>
            {success?.comparable
              ? percent(success.reproduced / success.comparable)
              : "N/A"}
          </strong>
          <small>Reproduction success, {rate(success)}</small>
        </div>
      </div>
      <Stats
        rows={[
          ["Full input reproduced", rate(baseline)],
          [
            "Words, all prompts",
            verified ? `${r.before.words} → ${r.after.words}` : r.before.words,
          ],
          [
            "Sentences",
            verified
              ? `${r.before.sentences} → ${r.after.sentences}`
              : r.before.sentences,
          ],
          [
            "95% interval for success",
            success?.wilson95
              ? `${percent(success.wilson95[0])} to ${percent(success.wilson95[1])}`
              : "N/A",
          ],
        ]}
      />
    </Panel>
  );
}

function Prompts({ data }: { data: Minimization }) {
  const { minimized, source } = data;
  const names = source.sides > 1 ? ["Original", "Transformed"] : ["Failing"];
  const final = data.run.state === "COMPLETED" && data.outcome.verified;
  return (
    <Panel title="Original and minimized input">
      <Failing preview={source} />
      {names.map((name, side) => (
        <div className="two promptPair" key={name}>
          <section aria-label={name + " prompt in full"}>
            <strong>{name} prompt, full</strong>
            <pre>
              {minimized.highlighted[side].map((s, i) =>
                s.removed ? (
                  <del key={i}>{s.text} </del>
                ) : (
                  <span key={i}>{s.text} </span>
                ),
              )}
            </pre>
          </section>
          <section aria-label={name + " prompt minimized"}>
            <strong>
              {name} prompt, {final ? "minimized" : "current"}
            </strong>
            <pre>{minimized.prompts[side]}</pre>
          </section>
        </div>
      ))}
      <small>
        Struck-through text was removed. Expected:{" "}
        {data.original.expected.map(show).join(" | ")}.
      </small>
      {source.sides > 1 && (
        <details>
          <summary>Controlled difference that remains</summary>
          <PromptPair
            left={minimized.prompts[0]}
            right={minimized.prompts[1]}
            names={["Original", "Transformed"]}
          />
          {minimized.changes.length > 0 && (
            <p>Changes kept: {minimized.changes.join(", ")}.</p>
          )}
        </details>
      )}
    </Panel>
  );
}

function Timeline({ data }: { data: Minimization }) {
  const [all, set] = useState(false);
  const skipped = data.steps.filter((s) => s.verdict === "invalid").length;
  const steps = data.steps.filter((s) => all || s.verdict !== "invalid");
  return (
    <Panel
      title="Reduction timeline"
      side={
        skipped > 0 && (
          <button aria-pressed={all} onClick={() => set(!all)}>
            Show {skipped} not sent
          </button>
        )
      }
    >
      <ol className="minimizerSteps" aria-label="Reduction history">
        {steps.map((s) => {
          const [label, tone] = verdicts[s.verdict];
          return (
            <li key={s.index} className={s.accepted ? "accepted" : ""}>
              <div className="line">
                <strong className="grow">
                  {s.phase === "baseline"
                    ? "Check the full input"
                    : s.phase === "verification"
                      ? "Verify the final input"
                      : "Try removing " + s.tried.join(", ")}
                </strong>
                <span className={"tag " + tone}>{label}</span>
              </div>
              <small>
                {s.reason ??
                  `Reproduced ${s.reproduced} of ${s.trials} trials · ${s.requests} requests${s.accepted ? " · Removed" : ""}`}
              </small>
              {s.prompts && (
                <details>
                  <summary>Exact prompts sent</summary>
                  {s.prompts.map((t, i) => (
                    <pre key={i}>{t}</pre>
                  ))}
                </details>
              )}
            </li>
          );
        })}
      </ol>
    </Panel>
  );
}

function Uncertainty({ data }: { data: Minimization }) {
  return (
    <Panel title="Remaining uncertainty">
      {data.uncertainty.length ? (
        <ul className="discoveryFindings">
          {data.uncertainty.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      ) : (
        <p>Reported when the search stops.</p>
      )}
      {data.remaining.length > 0 && (
        <details>
          <summary>Why each remaining piece was kept</summary>
          <ul className="discoveryFindings">
            {data.remaining.map((r) => (
              <li key={r.id}>
                <strong>{r.label}</strong>
                <small>{r.why}</small>
              </li>
            ))}
          </ul>
        </details>
      )}
    </Panel>
  );
}

function Actions({ data }: { data: Minimization }) {
  const { run } = data;
  const save = useMutation({
    mutationFn: async () => {
      const body = await (await read(packagePath(run.id))).blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(body);
      a.download = `${run.id}-failure-package.zip`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      return a.download;
    },
  });
  const finished = ["COMPLETED", "FAILED", "CANCELLED"].includes(run.state);
  const { source_type, source_run, source_case } = run;
  return (
    <Panel title="Reproduce and repair">
      <p>
        The package holds the exact prompts, model digest, settings, every
        response and a script that re-runs the check locally.
      </p>
      <div className="line">
        <button
          disabled={!finished || save.isPending}
          onClick={() => save.mutate()}
        >
          <Download />
          Download failure package
        </button>
        {data.outcome.verified && (
          <Go
            className="button primary"
            to={"/repair-lab?minimization=" + run.id}
          >
            <Wrench />
            Send to Repair Lab
          </Go>
        )}
      </div>
      {!finished && <small>Available when the run finishes.</small>}
      <p role="status">{save.data && `Download requested: ${save.data}`}</p>
      {save.error && (
        <p role="alert" className="red">
          {save.error.message}
        </p>
      )}
      <Go
        className="textlink"
        to={
          source_type === "discovery"
            ? `/failure-discovery?discovery=${source_run}&node=${encodeURIComponent(source_case)}`
            : `/investigation/${source_run}/${source_case}`
        }
      >
        Back to the original evidence
      </Go>
    </Panel>
  );
}
