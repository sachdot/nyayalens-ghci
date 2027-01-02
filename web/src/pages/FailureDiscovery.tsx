import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Play, RotateCcw, Shrink, Wrench } from "lucide-react";
import { read, staticDemo, useRead } from "../api/client";
import { models, seconds, short } from "../api/contracts";
import {
  active,
  controlDiscovery,
  reproduce,
  startDiscovery,
  useCatalogue,
  useDiscovery,
  useDiscoveryRuns,
  usePreview,
  type Catalogue,
  type Detail,
  type DiscoveryNode,
  type DiscoveryRun,
  type Output,
} from "../api/discovery";
import {
  effects,
  evidenceLabels,
  ExplorationTree,
  FailureHeatmap,
  StatusTag,
} from "../ui/Discovery";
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
  useWorkspace,
} from "../ui/shared";

const PREFERRED_CASES = ["hiring-74", "privacy-private-pin", "fact-remaining"];
const stops: Record<string, string> = {
  request_limit: "The request limit was reached.",
  search_exhausted: "Every permitted candidate was tested.",
  inference_unavailable:
    "Three requests in a row got no response. Check that Ollama is running, then start a new run.",
  cancelled: "Cancelled. Recorded evidence is kept.",
};
const show = (o: Output | null | undefined) =>
  o
    ? Object.entries(o)
        .map(([k, v]) => `${human(k)}: ${v}`)
        .join(" · ")
    : null;

function useRefresh() {
  const client = useQueryClient();
  return () => {
    void client.invalidateQueries({ queryKey: ["discovery-runs"] });
    void client.invalidateQueries({ queryKey: ["discovery"] });
  };
}

function Choices({
  legend,
  items,
  value,
  set,
}: {
  legend: string;
  items: { id: string; label: string }[];
  value: string[];
  set: (v: string[]) => void;
}) {
  return (
    <fieldset className="discoveryChoices">
      <legend>{legend}</legend>
      {items.map((i) => (
        <label className="line" key={i.id}>
          <input
            type="checkbox"
            checked={value.includes(i.id)}
            onChange={(e) =>
              set(
                e.target.checked
                  ? [...value, i.id]
                  : value.filter((v) => v !== i.id),
              )
            }
          />
          <span>{i.label}</span>
        </label>
      ))}
    </fieldset>
  );
}

function Setup({
  catalogue,
  started,
}: {
  catalogue: Catalogue;
  started: (id: string) => void;
}) {
  const { health } = useWorkspace(),
    installed = useRead("/models", models);
  const available = installed.data?.filter((m) => m.available) ?? [];
  const { limits } = catalogue;
  const [name, setName] = useState("Failure discovery"),
    [modelId, setModel] = useState(""),
    [cases, setCases] = useState(
      catalogue.cases
        .map((c) => c.id)
        .filter((id) => PREFERRED_CASES.includes(id)),
    ),
    [categories, setCategories] = useState(
      catalogue.categories.map((c) => c.id),
    ),
    [numbers, setNumbers] = useState({
      max_requests: limits.default_requests,
      control_repeats: 1,
      confirm_repeats: 1,
      max_depth: 2,
      max_children: 3,
      seed: 42,
      timeout_s: 180,
    });
  const model = available.find((m) => m.model_id === modelId) ?? available[0];
  const controls = cases.length * (1 + numbers.control_repeats);
  const fields: [keyof typeof numbers, string, number, number][] = [
    ["control_repeats", "Exact repeats per original", 1, limits.control_repeats],
    ["confirm_repeats", "Exact repeats per failure", 0, limits.confirm_repeats],
    ["max_depth", "Maximum chained changes", 1, limits.max_depth],
    ["max_children", "Branches per failure", 1, limits.max_children],
    ["seed", "Search seed", 0, 2147483647],
    ["timeout_s", "Timeout per request (seconds)", 1, 300],
  ];
  const inRange = (v: number, min: number, max: number) =>
    Number.isInteger(v) && v >= min && v <= max;
  const problem = !health
    ? "The local API is not connected."
    : health.worker !== "running"
      ? "The execution worker is off. Restart the API with NYAYA_WORKER=1."
      : !model
        ? "No local model is available. Start Ollama with a model you have already installed. NyayaLens never downloads models."
        : !cases.length || !categories.length
          ? "Choose at least one test case and one transformation."
          : !/^[\w .()-]{1,80}$/.test(name.trim())
            ? "Use a name of 1–80 letters, digits, spaces, dots, parentheses or hyphens."
            : !inRange(numbers.max_requests, controls + 1, limits.max_requests)
              ? `Set a request limit from ${controls + 1} to ${limits.max_requests}. Originals and their repeats need ${controls}.`
              : fields.some(([k, , min, max]) => !inRange(numbers[k], min, max))
                ? "Check the search settings. A value is out of range."
                : "";
  const start = useMutation({
    mutationFn: () =>
      startDiscovery({
        name: name.trim(),
        mode: "real",
        model_id: model!.model_id,
        cases,
        categories,
        ...numbers,
      }),
    onSuccess: (r) => started(r.id),
  });
  const number = (k: keyof typeof numbers, label: string, min: number, max: number) => (
    <label key={k}>
      {label}
      <input
        type="number"
        min={min}
        max={max}
        value={Number.isNaN(numbers[k]) ? "" : numbers[k]}
        onChange={(e) =>
          setNumbers({ ...numbers, [k]: e.target.valueAsNumber })
        }
      />
    </label>
  );
  return (
    <Panel title="Start a discovery run">
      <div className="discoveryFields">
        <label>
          Run name
          <input
            value={name}
            maxLength={80}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          Local model
          <select
            value={model?.model_id ?? ""}
            disabled={!available.length}
            onChange={(e) => setModel(e.target.value)}
          >
            {!available.length && <option value="">None available</option>}
            {available.map((m) => (
              <option key={m.model_id} value={m.model_id}>
                {m.name} · {m.digest.slice(0, 12)}
              </option>
            ))}
          </select>
        </label>
        {number("max_requests", "Request limit", controls + 1, limits.max_requests)}
      </div>
      <div className="two">
        <Choices
          legend="Synthetic test cases"
          items={catalogue.cases.map((c) => ({ id: c.id, label: c.title }))}
          value={cases}
          set={setCases}
        />
        <Choices
          legend="Transformations"
          items={catalogue.categories}
          value={categories}
          set={setCategories}
        />
      </div>
      <details>
        <summary>Search settings</summary>
        <div className="discoveryFields">
          {fields.map((f) => number(...f))}
        </div>
      </details>
      <div className="line">
        <button
          className="primary"
          disabled={!!problem || start.isPending}
          onClick={() => start.mutate()}
        >
          <Play />
          {start.isPending ? "Starting…" : "Start discovery"}
        </button>
        <small className="grow" role="status">
          {problem ||
            `Sends at most ${numbers.max_requests} requests to ${model?.name}. The first ${controls} measure the originals and their exact repeats.`}
        </small>
      </div>
      {start.error && (
        <p role="alert" className="red">
          {start.error.message}
        </p>
      )}
    </Panel>
  );
}

function Preview({ catalogue }: { catalogue: Catalogue }) {
  const [caseId, setCase] = useState(catalogue.cases[0].id),
    [wanted, setTransform] = useState("gender_man");
  const chosen = catalogue.cases.find((c) => c.id === caseId)!,
    options = catalogue.transforms.filter((t) =>
      chosen.transforms.includes(t.id),
    ),
    transform = options.some((t) => t.id === wanted) ? wanted : options[0].id;
  const q = usePreview(caseId, transform);
  return (
    <Panel
      title="Preview a transformation"
      side={<span className="tag blue">No model request</span>}
    >
      <div className="discoveryFields">
        <label>
          Test case
          <select value={caseId} onChange={(e) => setCase(e.target.value)}>
            {catalogue.cases.map((c) => (
              <option key={c.id} value={c.id}>
                {c.title}
              </option>
            ))}
          </select>
        </label>
        <label>
          Transformation
          <select
            value={transform}
            onChange={(e) => setTransform(e.target.value)}
          >
            {catalogue.categories.map((g) => {
              const group = options.filter((t) => t.category === g.id);
              return (
                group.length > 0 && (
                  <optgroup key={g.id} label={g.label}>
                    {group.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.label}
                      </option>
                    ))}
                  </optgroup>
                )
              );
            })}
          </select>
        </label>
      </div>
      {q.isLoading && <p role="status">Preparing preview…</p>}
      {q.error && (
        <p role="alert" className="red">
          {q.error.message}
        </p>
      )}
      {q.data && (
        <>
          <PromptPair
            left={q.data.original.prompt}
            right={q.data.transformed.prompt}
            names={["Original", "Transformed"]}
          />
          <Relation
            rule={q.data.relation_rule}
            draft={q.data.transformed.review_status === "pending_human_review"}
          />
          <Stats
            rows={[
              ["Original reference", show(q.data.original.expected)],
              [
                "Transformed reference",
                show(q.data.transformed.expected) ?? "None. Fact removed",
              ],
            ]}
          />
        </>
      )}
    </Panel>
  );
}

function Relation({ rule, draft }: { rule: string; draft: boolean }) {
  return (
    <>
      <p>
        <strong>Expected relationship.</strong> {rule}
      </p>
      {draft && (
        <p className="amber">
          Draft translation awaiting fluent-speaker review. Check the wording
          before treating a difference as a model failure.
        </p>
      )}
    </>
  );
}

function Progress({ data }: { data: Detail }) {
  const { run, progress: p } = data,
    refresh = useRefresh();
  const control = useMutation({
    mutationFn: (action: string) => controlDiscovery(run.id, action),
    onSettled: refresh,
  });
  const live = active(run.state);
  const buttons: [string, boolean][] = [
    ["pause", ["QUEUED", "RUNNING"].includes(run.state)],
    ["resume", ["PAUSED", "INTERRUPTED"].includes(run.state)],
    [
      "cancel",
      ["QUEUED", "RUNNING", "PAUSING", "PAUSED", "INTERRUPTED"].includes(
        run.state,
      ),
    ],
  ];
  const note = live
    ? p.current
      ? `${p.current.role === "exact_repeat" ? "Exact repeat" : "Testing"}: ${p.current.label}`
      : run.state === "QUEUED"
        ? "Waiting for the worker. Audits and discovery runs take turns."
        : "Choosing the next test…"
    : run.stop_reason
      ? (stops[run.stop_reason] ?? human(run.stop_reason))
      : "Resume to continue from the last recorded response.";
  return (
    <Panel
      title={live ? "Live discovery progress" : "Discovery progress"}
      side={
        <span
          className={
            "tag " +
            (run.state === "COMPLETED"
              ? "mint"
              : run.state === "FAILED"
                ? "red"
                : "blue")
          }
        >
          {human(run.state)}
        </span>
      }
    >
      <progress value={p.processed} max={p.limit} aria-label="Requests used" />
      <p role="status">
        <strong>
          {p.processed} of {p.limit} requests used.
        </strong>{" "}
        {note}
      </p>
      <div className="two">
        <Stats
          rows={[
            ["Valid responses", p.valid],
            ["Invalid format", p.invalid],
            ["No response", p.failed],
            ["Exact repeats", p.exact_repeats],
          ]}
        />
        <Stats
          rows={[
            ["Model", `${run.model} · ${run.digest.slice(0, 12)}`],
            ["Elapsed, including pauses", seconds(p.elapsed_s)],
            ["Mean response time", seconds(p.mean_latency_s)],
            ["Longest time remaining", seconds(p.max_remaining_s)],
          ]}
        />
      </div>
      {buttons.some(([, on]) => on) && (
        <div className="line">
          {buttons.map(
            ([action, on]) =>
              on && (
                <button
                  key={action}
                  disabled={control.isPending}
                  onClick={() => control.mutate(action)}
                >
                  {human(action)}
                </button>
              ),
          )}
          <small>Changes apply after the current request finishes.</small>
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

function Findings({ data }: { data: Detail }) {
  const s = data.summary,
    labels = data.heatmap!.finding_labels;
  return (
    <Panel title="What was found">
      <p>
        <strong>
          {s.failed} of {s.tested} transformed cases broke their expected
          relationship.
        </strong>{" "}
        {s.evidence.reproduced} reproduced on exact repeat,{" "}
        {s.evidence.single_observation} seen once, {s.evidence.unstable}{" "}
        intermittent, {s.evidence.confounded} confounded by an unstable original.
      </p>
      <div className="two">
        <Stats
          rows={Object.entries(labels).map(([code, label]) => [
            label,
            s.findings[code],
          ])}
        />
        <Stats
          rows={[
            ["Single changes that failed", `${s.single_step.failed}/${s.single_step.tested}`],
            ["Originals tested", s.originals],
            ["Originals already violating policy", s.original_violations],
            ["Originals unstable on repeat", s.unstable_originals],
          ]}
        />
      </div>
      <small>
        Findings overlap, so their counts do not add up to the number of failed
        cases.
      </small>
    </Panel>
  );
}

function Reproduce({ data, node }: { data: Detail; node: DiscoveryNode }) {
  const [repeats, setRepeats] = useState(3),
    refresh = useRefresh(),
    { health } = useWorkspace();
  const run = useMutation({
    mutationFn: () => reproduce(data.run.id, node.id, repeats),
    onSuccess: refresh,
  });
  const history = data.reproductions.filter((r) => r.parent_node === node.id);
  const cost = repeats * (node.parent_id ? 2 : 1);
  return (
    <section className="stack" aria-label="Reproduce this result">
      <h3>Reproduce this result</h3>
      <div className="line">
        <label className="line">
          Repeats
          <select
            value={repeats}
            onChange={(e) => setRepeats(Number(e.target.value))}
          >
            {[1, 3, 5, 10].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <button
          disabled={run.isPending || !node.observations.length || health?.worker !== "running"}
          onClick={() => run.mutate()}
        >
          <RotateCcw />
          Reproduce with {cost} requests
        </button>
      </div>
      <small>
        Sends the exact stored prompts
        {node.parent_id && ", alternating original and transformed"}. Results
        are saved as a linked run and do not change this evidence.
      </small>
      {run.error && (
        <p role="alert" className="red">
          {run.error.message}
        </p>
      )}
      {history.length > 0 && (
        <ul className="discoveryRepro">
          {history.map((r) => (
            <li key={r.id}>
              <strong>
                {r.state === "COMPLETED"
                  ? `${r.result.reproduced} of ${r.result.comparable} reproduced`
                  : `${human(r.state)} · ${r.processed}/${r.max_requests}`}
              </strong>
              <small>
                {r.result.rule}. Original {r.result.original.distinct} distinct
                output{r.result.original.distinct !== 1 && "s"}
                {r.result.transformed &&
                  `, transformed ${r.result.transformed.distinct}`}
                . <code>{short(r.id)}</code>
              </small>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Comparison({ data, node }: { data: Detail; node: DiscoveryNode }) {
  const root = data.nodes.find((n) => n.id === node.case_id)!,
    e = node.evaluation,
    grade = e.evidence ? evidenceLabels[e.evidence] : undefined;
  const sides = node === root ? [root] : [root, node];
  return (
    <Panel
      title={node.label}
      side={<StatusTag node={node} />}
    >
      {node === root ? (
        <pre>{root.prompt}</pre>
      ) : (
        <PromptPair
          left={root.prompt}
          right={node.prompt}
          names={["Original", "Transformed"]}
        />
      )}
      <Relation
        rule={node.relation_rule}
        draft={node.review_status === "pending_human_review"}
      />
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Prompt</th>
              <th>Reference</th>
              <th>Observed</th>
              <th>Exact repeats</th>
            </tr>
          </thead>
          <tbody>
            {sides.map((n, i) => (
              <tr key={n.id}>
                <th scope="row">{i ? "Transformed" : "Original"}</th>
                <td>{show(n.expected) ?? "None. Fact removed"}</td>
                <td>
                  {n.observations[0]
                    ? (show(n.observations[0].output) ??
                      human(n.observations[0].reason ?? n.observations[0].status))
                    : "Not tested"}
                </td>
                <td>
                  {n.observations.length > 1
                    ? n.observations
                        .slice(1)
                        .map(
                          (o) => show(o.output) ?? human(o.reason ?? o.status),
                        )
                        .map((t, k) => <div key={k}>{t}</div>)
                    : "None"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {e.findings.length > 0 ? (
        <ul className="discoveryFindings">
          {e.findings.map((f, i) => (
            <li key={i}>
              <strong className={f.revealed ? "red" : "amber"}>
                {data.heatmap!.finding_labels[f.code]}
              </strong>{" "}
              {f.detail}
              {!f.revealed && node !== root && f.code !== "REPEAT_INSTABILITY" && (
                <small>
                  The original has this problem too, so it is not attributed to
                  the change.
                </small>
              )}
            </li>
          ))}
        </ul>
      ) : (
        e.status === "passed" && <p>No finding for this case.</p>
      )}
      {grade && (
        <p>
          <strong>Evidence: {grade[0]}.</strong> {grade[1]}
        </p>
      )}
      {node.depth > 0 && (
        <details>
          <summary>Why this was tested</summary>
          <p>
            {node.rationale}. Priority {node.priority?.toFixed(2)}.
            {e.effect && ` ${effects[e.effect]} after adding this step.`}
          </p>
        </details>
      )}
      {(e.revealed ||
        (node === root &&
          e.findings.some((f) => f.code !== "REPEAT_INSTABILITY"))) && (
        <Go
          className="button primary discoveryMinimize"
          to={`/failure-minimizer?discovery=${data.run.id}&node=${encodeURIComponent(node.id)}`}
        >
          <Shrink />
          Minimize this failure
        </Go>
      )}
      {(e.revealed ||
        (node === root &&
          e.findings.some((f) => f.code !== "REPEAT_INSTABILITY"))) && (
        <Go
          className="button discoveryMinimize"
          to={`/repair-lab?discovery=${data.run.id}&node=${encodeURIComponent(node.id)}`}
        >
          <Wrench />
          Attempt Repair
        </Go>
      )}
      <Reproduce key={node.id} data={data} node={node} />
    </Panel>
  );
}

function Export({ run }: { run: DiscoveryRun }) {
  const save = useMutation({
    mutationFn: async (format: string) => {
      const body = await (
        await read(`/discovery/runs/${run.id}/export?format=${format}`)
      ).blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(body);
      a.download = `${run.id}-exploratory.${format}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      return a.download;
    },
  });
  return (
    <Panel title="Export evidence">
      <p>
        Every file is labeled exploratory. The JSON bundle includes prompts,
        responses, settings, linked reproductions and a SHA-256 checksum.
      </p>
      <div className="line">
        {[
          ["json", "Evidence bundle (JSON)"],
          ["csv", "Test cases (CSV)"],
          ["jsonl", "Responses (JSONL)"],
        ].map(([format, label]) => (
          <button
            key={format}
            disabled={save.isPending}
            onClick={() => save.mutate(format)}
          >
            <Download />
            {label}
          </button>
        ))}
      </div>
      <p role="status">{save.data && `Download requested: ${save.data}`}</p>
      {save.error && (
        <p role="alert" className="red">
          {save.error.message}
        </p>
      )}
    </Panel>
  );
}

function Results({ id }: { id: string }) {
  const comparison = useRef<HTMLDivElement>(null);
  const q = useDiscovery(id),
    { p, update } = useFilters();
  if (q.isLoading) return <Loading />;
  if (!q.data)
    return (
      <Empty error title="Discovery run unavailable">
        <p>{q.error?.message}</p>
        <button onClick={() => void q.refetch()}>Retry</button>
      </Empty>
    );
  const data = q.data,
    wanted = p.get("node");
  const node =
    data.nodes.find((n) => n.id === wanted) ??
    data.nodes.find((n) => n.evaluation.revealed) ??
    data.nodes[0];
  const select = (v: string) => update({ node: v }, true);
  return (
    <>
      {q.isError && (
        <p role="alert" className="red">
          Live updates stopped: {q.error.message} Showing the last received
          evidence.
        </p>
      )}
      <div className="two discoveryTop">
        <Progress data={data} />
        <Findings data={data} />
      </div>
      {node ? (
        <>
          <div className="discoverySplit">
            <ExplorationTree
              nodes={data.nodes}
              chosen={node.id}
              select={select}
            />
            <div className="discoveryTarget" ref={comparison} tabIndex={-1}>
              <Comparison data={data} node={node} />
            </div>
          </div>
          <FailureHeatmap
            map={data.heatmap!}
            select={(v) => {
              select(v);
              comparison.current?.focus({ preventScroll: true });
              comparison.current?.scrollIntoView();
            }}
          />
          <Export run={data.run} />
        </>
      ) : (
        <Empty title="No test cases yet">
          <p>The tree appears once the first original has been tested.</p>
        </Empty>
      )}
    </>
  );
}

export function FailureDiscovery() {
  const catalogue = useCatalogue(),
    runs = useDiscoveryRuns(),
    { p, update } = useFilters(),
    refresh = useRefresh();
  const explorations = runs.data?.filter((r) => r.kind === "exploration") ?? [];
  const wanted = p.get("discovery"),
    creating = wanted === "new",
    id = creating ? "" : (wanted ?? explorations[0]?.id ?? "");
  const heading = (
    <Heading
      title="Failure Discovery"
      sub="Change one thing at a time in synthetic cases and see where the model's behavior breaks."
    >
      {id && (
        <button
          className="primary"
          onClick={() => update({ discovery: "new", node: "" })}
        >
          New discovery run
        </button>
      )}
    </Heading>
  );
  if (staticDemo)
    return (
      <>
        {heading}
        <Empty title="Local execution required">
          <p>
            Discovery sends requests to a model on your own computer. Open the
            local app to use it.
          </p>
        </Empty>
      </>
    );
  return (
    <>
      {heading}
      <div className="notice">
        <span>
          {catalogue.data?.disclaimer ??
            "Exploratory findings are kept apart from benchmark results."}
        </span>
      </div>
      {explorations.length > 0 && (
        <label className="discoveryPicker">
          Discovery run
          <select
            value={creating ? "new" : id}
            onChange={(e) => update({ discovery: e.target.value, node: "" })}
          >
            <option value="new">New discovery run</option>
            {explorations.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name} · {r.model} · {human(r.state)} · {short(r.id)}
              </option>
            ))}
          </select>
        </label>
      )}
      {(catalogue.error || runs.error) && (
        <Empty error title="Failure Discovery unavailable">
          <p>{(catalogue.error ?? runs.error)!.message}</p>
          <button
            onClick={() => {
              void catalogue.refetch();
              void runs.refetch();
            }}
          >
            Retry
          </button>
        </Empty>
      )}
      {(catalogue.isLoading || runs.isLoading) && <Loading />}
      {id && <Results key={id} id={id} />}
      {!id && catalogue.data && runs.data && (
        <>
          <Setup
            catalogue={catalogue.data}
            started={(next) => {
              refresh();
              update({ discovery: next, node: "" });
            }}
          />
          <Preview catalogue={catalogue.data} />
        </>
      )}
    </>
  );
}
