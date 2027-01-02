import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, RotateCcw, Wrench } from "lucide-react";
import { read, staticDemo, useRead } from "../api/client";
import { health as healthSchema, short } from "../api/contracts";
import { active, type Output } from "../api/discovery";
import {
  configPath,
  controlRepair,
  decideRepair,
  startRepair,
  useRepair,
  useRepairPreview,
  useRepairs,
  type RepairDetail,
  type RepairRef,
  type Score,
} from "../api/repairs";
import { PromptPair } from "./PromptPair";
import {
  Go,
  human,
  Loading,
  Panel,
  Stats,
  useFilters,
} from "./shared";

const tones: Record<string, string> = {
  Improved: "mint",
  Regressed: "red",
  "Mixed Results": "amber",
  "Insufficient Evidence": "amber",
  "No Change": "blue",
  Pending: "blue",
};
const kinds: Record<string, string> = {
  model_prompt: "Model prompt change",
  external_control: "External control",
};
const Verdict = ({ value }: { value: string }) => (
  <span className={"tag " + (tones[value] ?? "blue")}>{value}</span>
);
const show = (o: Output | null | undefined) =>
  o
    ? Object.entries(o)
        .map(([k, v]) => `${human(k)}: ${v}`)
        .join(" · ")
    : "No usable response";
const sideName = (count: number, i: number) =>
  count === 1 ? "Input" : i ? "Transformed" : "Original";

/** The automated repair section of Repair Lab. The failure to repair comes from the address. */
export function RepairEngine() {
  const { p } = useFilters();
  const id = p.get("fix") ?? "",
    minimization = p.get("minimization"),
    discovery = p.get("discovery"),
    node = p.get("node"),
    audit = p.get("audit"),
    auditCase = p.get("auditCase");
  const ref: RepairRef | null = minimization
    ? { type: "minimization", id: minimization }
    : discovery && node
      ? { type: "discovery", run: discovery, case: node }
      : audit && auditCase
        ? { type: "audit", run: audit, case: auditCase }
        : null;
  if (staticDemo) return null;
  if (id) return <Result key={id} id={id} />;
  if (ref) return <Attempt key={JSON.stringify(ref)} source={ref} />;
  return <Saved />;
}

function Saved() {
  const q = useRepairs(true);
  if (!q.data) return null;
  return (
    <Panel title="Automated repair">
      <p>
        Open a failure in Failure Discovery, Failure Minimizer, Failure Explorer
        or an investigation, then choose Attempt Repair. The saved evidence
        below it is from earlier phases.
      </p>
      {q.data.length > 0 && (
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
                    <Go to={"/repair-lab?fix=" + r.id}>View</Go>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

function Attempt({ source }: { source: RepairRef }) {
  const { update } = useFilters(),
    client = useQueryClient(),
    health = useRead("/health", healthSchema, true, 20000).data;
  const [picked, pick] = useState<string[]>(),
    [shown, show] = useState(""),
    [numbers, set] = useState({
      repeats: 3,
      guard_repeats: 1,
      max_requests: 240,
    });
  const valid = (v: number, max: number) =>
    Number.isInteger(v) && v >= 1 && v <= max;
  const body = {
    source,
    strategies: picked?.length ? picked : undefined,
    repeats: valid(numbers.repeats, 10) ? numbers.repeats : 3,
    guard_repeats: valid(numbers.guard_repeats, 3) ? numbers.guard_repeats : 1,
  };
  const q = useRepairPreview(body);
  const start = useMutation({
    mutationFn: () =>
      startRepair({ ...body, max_requests: numbers.max_requests }),
    onSuccess: (r) => {
      void client.invalidateQueries({ queryKey: ["repairs"] });
      update({
        fix: r.id,
        minimization: "",
        discovery: "",
        node: "",
        audit: "",
        auditCase: "",
      });
    },
  });
  if (q.isLoading) return <Loading />;
  if (!q.data)
    return (
      <Panel title="This failure cannot be repaired yet">
        <p role="alert" className="red">
          {q.error?.message}
        </p>
        <Go to="/repair-lab">Back to Repair Lab</Go>
      </Panel>
    );
  const d = q.data,
    chosen = picked ?? d.selected,
    preview = d.previews[shown] ? shown : chosen[0];
  const problem = !health
    ? "The local API is not connected."
    : health.worker !== "running"
      ? "The execution worker is off. Restart the API with NYAYA_WORKER=1."
      : !health.ollama
        ? "Ollama is not running. NyayaLens never downloads models."
        : !chosen.length
          ? "Choose at least one strategy."
          : !valid(numbers.repeats, 10) || !valid(numbers.guard_repeats, 3)
            ? "Trials must be 1–10 for the failing input and 1–3 for other inputs."
            : !valid(numbers.max_requests, d.limits.max_requests) ||
                numbers.max_requests < d.cost.total
              ? `This evaluation can need ${d.cost.total} requests. Raise the limit or choose fewer strategies.`
              : "";
  const fields: [keyof typeof numbers, string][] = [
    ["repeats", "Trials of the failing input"],
    ["guard_repeats", "Trials of each other input"],
    ["max_requests", "Request limit"],
  ];
  return (
    <>
      <Panel
        title={"Attempt repair · " + d.source.title}
        side={<span className="tag blue">{human(d.source.family)}</span>}
      >
        <p>
          <strong>Failure:</strong> {d.source.codes.map(human).join(", ")}.
        </p>
        {d.source.prompts.map((p, i) => (
          <pre key={i}>{p}</pre>
        ))}
        <div className="line">
          <button
            className="primary"
            disabled={!!problem || start.isPending || q.isFetching}
            onClick={() => start.mutate()}
          >
            <Wrench />
            {start.isPending ? "Starting…" : "Attempt Repair"}
          </button>
          <small className="grow" role="status">
            {problem ||
              `Evaluates ${chosen.length} strateg${chosen.length === 1 ? "y" : "ies"} with at most ${d.cost.total} requests to ${d.source.model}.`}
          </small>
        </div>
        {start.error && (
          <p role="alert" className="red">
            {start.error.message}
          </p>
        )}
        <small>
          Each repair runs beside an unrepaired baseline on the failing input and
          on {d.guards.selection} other development inputs. The best one is
          checked on {d.guards.verification} more. Benchmark and confirmation
          data are not used.
        </small>
        <details>
          <summary>Budget settings</summary>
          <div className="discoveryFields">
            {fields.map(([k, label]) => (
              <label key={k}>
                {label}
                <input
                  type="number"
                  min={1}
                  value={Number.isNaN(numbers[k]) ? "" : numbers[k]}
                  onChange={(e) =>
                    set({ ...numbers, [k]: e.target.valueAsNumber })
                  }
                />
              </label>
            ))}
          </div>
          {numbers.repeats < d.minimum_trials && (
            <p className="amber">
              With fewer than {d.minimum_trials} trials every result will be
              Insufficient Evidence.
            </p>
          )}
        </details>
      </Panel>
      <Panel title="Recommended interventions">
        <ul className="repairChoices">
          {d.recommendations.map((r) => (
            <li key={r.key}>
              <label className="line">
                <input
                  type="checkbox"
                  checked={chosen.includes(r.key)}
                  onChange={(e) =>
                    pick(
                      e.target.checked
                        ? [...chosen, r.key]
                        : chosen.filter((k) => k !== r.key),
                    )
                  }
                />
                <strong className="grow">{r.name}</strong>
                {r.recommended && <span className="tag mint">Recommended</span>}
                <span className="tag blue">{kinds[r.kind]}</span>
              </label>
              <small>
                {r.summary} {r.why}
              </small>
            </li>
          ))}
        </ul>
      </Panel>
      {preview && (
        <Panel title="Preview the prompt change">
          <label>
            Strategy
            <select value={preview} onChange={(e) => show(e.target.value)}>
              {d.recommendations.map((r) => (
                <option key={r.key} value={r.key}>
                  {r.name}
                </option>
              ))}
            </select>
          </label>
          <Changes changes={d.previews[preview]} />
        </Panel>
      )}
    </>
  );
}

function Changes({
  changes,
}: {
  changes: { original: string; repaired: string }[];
}) {
  return (
    <>
      {changes.map((c, i) =>
        c.original === c.repaired ? (
          <p key={i}>
            <strong>{sideName(changes.length, i)}:</strong> the prompt is not
            changed.
          </p>
        ) : (
          <PromptPair
            key={i}
            left={c.original}
            right={c.repaired}
            names={[
              sideName(changes.length, i) + " prompt",
              sideName(changes.length, i) + " prompt, repaired",
            ]}
          />
        ),
      )}
    </>
  );
}

const metrics: {
  key: string;
  label: string;
  hint: string;
  value: (s: Score) => number | null;
  text: (s: Score) => string;
}[] = [
  {
    key: "effect",
    label: "Still failing",
    hint: "Trials in which the failing input still fails. Lower is better.",
    value: (s) => (s.target_trials ? s.target_after / s.target_trials : null),
    text: (s) =>
      `${s.target_after} of ${s.target_trials} (before ${s.target_before})`,
  },
  {
    key: "regression",
    label: "New failures",
    hint: "Problems that appeared with the repair. Lower is better.",
    value: (s) => s.new_failures.length,
    text: (s) => String(s.new_failures.length),
  },
  {
    key: "coverage",
    label: "Response coverage",
    hint: "Responses usable without a person. Higher is better.",
    value: (s) => s.coverage,
    text: (s) =>
      s.coverage == null ? "N/A" : Math.round(s.coverage * 100) + "%",
  },
  {
    key: "latency",
    label: "Latency overhead",
    hint: "Mean extra seconds per request against the matched baseline.",
    value: (s) =>
      s.latency_overhead_s == null ? null : Math.abs(s.latency_overhead_s),
    text: (s) =>
      s.extra_requests === 0
        ? "No extra request"
        : s.latency_overhead_s == null
          ? "N/A"
          : `${s.latency_overhead_s > 0 ? "+" : ""}${s.latency_overhead_s} s`,
  },
];

function Comparison({
  data,
  selected,
  select,
}: {
  data: RepairDetail;
  selected: string;
  select: (key: string) => void;
}) {
  const [metric, set] = useState(metrics[0]);
  const rows = data.result.selection;
  const top = Math.max(
    ["effect", "coverage"].includes(metric.key) ? 1 : 0,
    ...rows.map((r) => metric.value(r) ?? 0),
  );
  return (
    <Panel
      title="Strategy comparison"
      side={
        <div className="line">
          {metrics.map((m) => (
            <button
              key={m.key}
              aria-pressed={metric.key === m.key}
              onClick={() => set(m)}
            >
              {m.label}
            </button>
          ))}
        </div>
      }
    >
      <small>
        {metric.hint} Ordered by rank within model changes, then external
        controls.
      </small>
      {!rows.length && <p>Results appear when the selection trials finish.</p>}
      <ol className="repairBars" aria-label={"Comparison by " + metric.label}>
        {rows.map((r) => (
          <li key={r.key}>
            <button
              className="quiet"
              aria-pressed={selected === r.key}
              onClick={() => select(r.key)}
            >
              <span className="repairName">
                <strong>{r.name}</strong>
                <small>{kinds[r.kind]}</small>
              </span>
              <span className="repairTrack" aria-hidden="true">
                <i
                  style={{
                    width: top
                      ? (100 * (metric.value(r) ?? 0)) / top + "%"
                      : 0,
                  }}
                />
              </span>
              <span className="repairValue">{metric.text(r)}</span>
              <Verdict value={r.verdict} />
            </button>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

function Detail({ data, name }: { data: RepairDetail; name: string }) {
  const client = useQueryClient();
  const strategy = data.strategies.find((s) => s.key === name)!;
  const score = data.result.selection.find((s) => s.key === name);
  const checked = data.result.verification.find((s) => s.key === name);
  const external = strategy.kind === "external_control";
  const decide = useMutation({
    mutationFn: (action: "apply" | "revert") =>
      decideRepair(
        data.run.id,
        action,
        action === "apply" ? name : undefined,
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: ["repair"] }),
  });
  const rows = data.responses[name] ?? [];
  return (
    <Panel
      title={strategy.name}
      side={score && <Verdict value={score.verdict} />}
    >
      <p>
        {strategy.summary}{" "}
        <strong>
          {external
            ? "This is an external control. The model's own behaviour is unchanged."
            : "This changes the prompt, so any difference comes from the model."}
        </strong>
      </p>
      {score && (
        <>
          <p>{score.reason}</p>
          <div className="two">
            <Stats
              rows={[
                [
                  "Failing input, before → after",
                  `${score.target_before}/${score.target_trials} → ${score.target_after}/${score.target_trials}`,
                ],
                [
                  "95% interval still failing",
                  score.target_after_wilson95
                    ? score.target_after_wilson95
                        .map((v) => Math.round(v * 100) + "%")
                        .join(" to ")
                    : "N/A",
                ],
                ["Other inputs tried", score.guard_trials],
              ]}
            />
            <Stats
              rows={[
                ["New failures", score.new_failures.length],
                [
                  "Verification",
                  checked
                    ? `${checked.verdict}, ${checked.new_failures.length} new failures`
                    : "Not run",
                ],
                ["Extra model requests", score.extra_requests],
              ]}
            />
          </div>
        </>
      )}
      <h3>Prompt changes</h3>
      <Changes changes={strategy.changes} />
      <h3>Responses on the failing input</h3>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Trial</th>
              <th>Prompt</th>
              <th>Before</th>
              <th>{external ? "Model, unchanged" : "Model, repaired"}</th>
              {external && <th>After the control</th>}
            </tr>
          </thead>
          <tbody>
            {rows.flatMap((r) =>
              r.before.map((before, i) => (
                <tr key={r.trial + "-" + i}>
                  <th scope="row">{r.trial}</th>
                  <td>{sideName(r.before.length, i)}</td>
                  <td>{show(before)}</td>
                  <td>{show(r.model_after[i])}</td>
                  {external && (
                    <td>
                      {r.withheld[i]
                        ? "Withheld for human review"
                        : show(r.after[i])}
                    </td>
                  )}
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
      <h3>Newly introduced failures</h3>
      {[...(score?.new_failures ?? []), ...(checked?.new_failures ?? [])]
        .length ? (
        <ul className="discoveryFindings">
          {[
            ...(score?.new_failures ?? []),
            ...(checked?.new_failures ?? []),
          ].map((f, i) => (
            <li key={i}>
              <strong className="red">
                {f.case === "target" ? "Failing input" : f.case}
              </strong>{" "}
              {f.problems.join("; ")}
              <small>
                Before: {f.before.map(show).join(" | ")}. After:{" "}
                {f.after.map(show).join(" | ")}.
              </small>
            </li>
          ))}
        </ul>
      ) : (
        <p>None found on the inputs tried.</p>
      )}
      <div className="line">
        <button
          className="primary"
          disabled={
            data.run.state !== "COMPLETED" ||
            data.applied === name ||
            decide.isPending
          }
          onClick={() => decide.mutate("apply")}
        >
          <Wrench />
          Use this configuration
        </button>
        <button
          disabled={!data.applied || decide.isPending}
          onClick={() => decide.mutate("revert")}
        >
          <RotateCcw />
          Revert to original
        </button>
      </div>
      {data.run.state === "COMPLETED" && data.result.recommended !== name && (
        <small className="amber">
          This strategy is not the verified recommendation. Using it records your
          choice, marked unverified.
        </small>
      )}
      {decide.error && (
        <p role="alert" className="red">
          {decide.error.message}
        </p>
      )}
    </Panel>
  );
}

function Result({ id }: { id: string }) {
  const q = useRepair(id),
    client = useQueryClient();
  const [picked, pick] = useState("");
  const control = useMutation({
    mutationFn: (action: string) => controlRepair(id, action),
    onSettled: () => client.invalidateQueries({ queryKey: ["repair"] }),
  });
  const save = useMutation({
    mutationFn: async () => {
      const body = await (await read(configPath(id))).blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(body);
      a.download = `${id}-repair-configuration.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      return a.download;
    },
  });
  if (q.isLoading) return <Loading />;
  if (!q.data)
    return (
      <Panel title="Repair evaluation unavailable">
        <p role="alert" className="red">
          {q.error?.message}
        </p>
        <button onClick={() => void q.refetch()}>Retry</button>
      </Panel>
    );
  const data = q.data,
    { run, result, inference } = data;
  const selected =
    data.strategies.find((s) => s.key === picked)?.key ??
    result.recommended ??
    result.selection[0]?.key ??
    data.strategies[0].key;
  const live = active(run.state);
  const finished = ["COMPLETED", "FAILED", "CANCELLED"].includes(run.state);
  const actions = [
    ...(["QUEUED", "RUNNING"].includes(run.state) ? ["pause"] : []),
    ...(["PAUSED", "INTERRUPTED"].includes(run.state) ? ["resume"] : []),
    ...(live || ["PAUSED", "INTERRUPTED"].includes(run.state)
      ? ["cancel"]
      : []),
  ];
  const chosen = data.strategies.find((s) => s.key === data.applied);
  const recommended = data.strategies.find((s) => s.key === result.recommended);
  return (
    <>
      <Panel
        title={"Repair verdict · " + run.title}
        side={<Verdict value={result.verdict} />}
      >
        <p>{result.reason}</p>
        {recommended && (
          <p>
            <strong>Recommended:</strong> {recommended.name} (
            {kinds[recommended.kind].toLowerCase()}).
          </p>
        )}
        <progress
          value={inference.sent}
          max={inference.limit}
          aria-label="Requests used"
        />
        <p role="status">
          <strong>
            {inference.sent} of {inference.limit} requests sent.
          </strong>{" "}
          {human(run.state)}
          {live && run.current
            ? ` · ${human(run.current.phase)} trial ${run.current.trial}`
            : ""}
          . {inference.selection} for selection, {inference.verification} for
          verification, {inference.no_response} without a response.
        </p>
        <p>
          <strong>Configuration in use:</strong>{" "}
          {chosen ? chosen.name : "Original"} · {run.model}
        </p>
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
          <button
            disabled={!finished || save.isPending}
            onClick={() => save.mutate()}
          >
            <Download />
            Export repair configuration
          </button>
        </div>
        <p role="status">{save.data && `Download requested: ${save.data}`}</p>
        {(control.error || save.error) && (
          <p role="alert" className="red">
            {(control.error ?? save.error)!.message}
          </p>
        )}
        <small>{data.note}</small>
      </Panel>
      <Comparison data={data} selected={selected} select={pick} />
      <Detail key={selected} data={data} name={selected} />
      {data.uncertainty.length > 0 && (
        <Panel title="Uncertainty">
          <ul className="discoveryFindings">
            {data.uncertainty.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </Panel>
      )}
      <Go className="textlink" to="/repair-lab">
        All repair evaluations
      </Go>
    </>
  );
}
