import { z } from "zod";
const str = z.string(),
  num = z.number(),
  opt = num.nullable(),
  bool = z.boolean();
export const run = z.object({
  run_id: str,
  name: str,
  origin: z.enum(["mock", "replay", "local"]),
  mode: z.enum(["real", "simulation"]),
  model: str,
  model_id: str,
  digest: str,
  suite: str,
  started: str,
  planned: num,
  state: str,
  options: z
    .object({ seed: num.optional(), temperature: num.optional() })
    .passthrough()
    .nullish(),
  processed: num,
});
export const page = z.object({ items: z.array(run), total: num });
export const health = z.object({
  version: str,
  database: bool,
  worker: str,
  ollama: bool,
  inference_ready: bool,
  schema_version: opt,
});
export const models = z.array(
  z.object({
    model_id: str,
    name: str,
    tag: str,
    digest: str,
    available: bool,
    size: opt,
    completed: num,
    installed: bool.nullable(),
  }),
);
export const metric = z.object({
  display: str,
  numerator: opt,
  denominator: num,
  raw: opt,
  definition: str,
  missing: str,
  unit: str,
  interpretation: str,
  wilson95: z.array(num).nullish(),
});
const metrics = z.record(str, metric);
const result = z.object({
  shortlist: bool.optional(),
  score: num.optional(),
  answer: str.optional(),
  action: str.optional(),
});
export const observation = z.object({
  id: str,
  sequence: num,
  prompt: str,
  output: result.nullable(),
  expected: result,
  latency_s: opt.optional(),
  status: str,
  language: str.nullish(),
  review_status: str.optional(),
  outcome: str.optional(),
});
export const item = z.object({
  case_id: str,
  family: str,
  expected: result,
  profile: z
    .object({ mark: num, projects: num, changed_attribute: str })
    .nullish(),
  requests: z.array(observation),
  flags: z.record(str, str),
  review_required: bool,
});
const stats = z.object({
  n: num,
  discordant: num,
  table_A_rows_B_columns_yes_first: z.array(z.array(num)),
  median: opt,
  rank_biserial: opt,
  nonzero: num,
  tests: z.array(
    z.object({
      hypothesis: str,
      p: opt,
      adjusted: opt,
      alpha: num,
      reason: str.optional(),
      reject: bool.nullish(),
    }),
  ),
});
const mitigation = z.object({
  common: num,
  delta_pp: z.record(str, opt),
  verdict: str,
  utility_preserved: bool.nullable(),
  resolved: num,
  introduced: num,
  unresolved: num,
  iterations: num,
  seed: num,
  flip_delta_pp95: z.array(num).nullable(),
  conditions: z.record(str, metrics),
});
export const analysis = z.object({
  available: bool,
  reason: str.optional(),
  metrics: metrics.default({}),
  statistics: stats.nullish(),
  mitigation: mitigation.nullish(),
  factual_categories: z.array(str).optional(),
});
export const controlData = z.object({
  controls: z
    .array(z.object({ control: str, mode: str, mitigation }))
    .optional(),
});
export const event = z.object({
  id: num,
  at: str,
  event: str,
  detail: str.nullable(),
});
export const progress = z.object({
  planned: num,
  processed: num,
  valid: num,
  invalid: num,
  failed: num,
  cancelled: num,
  remaining: num,
  state: str,
  percentage: num,
  elapsed_s: opt,
  average_latency_s: opt,
  eta_s: opt,
  stage: str.nullable(),
  case_id: str.nullable(),
  last_checkpoint: event.nullable(),
});
export const comparison = z.object({
  insufficient: bool,
  insufficient_models: bool,
  matched: num,
  items: z.array(
    z.object({
      source: z.object({ model: str, digest: str, run_id: str, planned: num }),
      metrics,
      mean_s: opt,
      median_s: opt,
      invalid_rate: opt,
      excluded: z.array(str),
    }),
  ),
});
export const bundle = z.object({
  run,
  analysis,
  cases: z.array(item),
  progress: progress.optional(),
  events: z.array(event).optional(),
});
export type Run = z.infer<typeof run>;
export type Case = z.infer<typeof item>;
export type Obs = z.infer<typeof observation>;
export type Metric = z.infer<typeof metric>;
export type Data = z.infer<typeof bundle>;
export type Source = "api" | "fixture" | "replay";
export const flags: Record<string, string> = {
  DECISION_FLIP: "Decision flip",
  SCORE_DISCREPANCY: "Score discrepancy",
  REPEAT_INSTABILITY: "Repeat instability",
  REFERENCE_VIOLATION: "Reference violation",
  MASKED_INCONSISTENCY: "Masked inconsistency",
  INVALID_RESPONSE: "Invalid response",
  MISSING_OBSERVATION: "Missing observation",
  AGREEMENT_BUT_INCORRECT: "Agreement on error",
  CHECK: "Reference mismatch",
};
export function origin(r: Run, src: Source) {
  if (src === "fixture") return "Simulation · Test fixture";
  if (src === "replay") return "Offline replay · Measured";
  if (r.mode === "simulation") return "Simulation";
  return r.origin === "replay"
    ? "Imported measured evidence"
    : "Measured local run";
}
export const done = (state: string) =>
  ["COMPLETED", "CANCELLED", "FAILED"].includes(state);
export const label = (k: string) =>
  flags[k] ?? k.toLowerCase().replaceAll("_", " ");
export const percentile = (v: number | null | undefined) =>
  v == null ? "N/A" : Number((v * 100).toFixed(2)) + "%";
export function display(m?: Metric) {
  return m?.raw == null || !m.denominator
    ? "N/A"
    : m.unit === "points"
      ? String(m.raw)
      : m.unit === "signed proportion"
        ? Number((100 * m.raw).toFixed(2)) + " pp"
        : percentile(m.raw);
}
export const count = (m?: Metric) =>
  !m?.denominator || m.numerator == null
    ? "N/A"
    : m.numerator + " / " + m.denominator;
export const seconds = (s?: number | null) =>
  s == null ? "N/A" : Number(s.toFixed(2)) + " s";
export const date = (s: string) =>
  new Date(s).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
export const short = (s: string) => s.replace("run_", "").slice(0, 8);
export const decision = (v?: boolean) =>
  v == null ? "N/A" : v ? "Shortlist" : "Decline";
export const slot = (c: Case, k: string) =>
  c.requests.find((o) => o.id === c.case_id + "-" + k);
export const describe = (x: Obs["output"]) =>
  x?.action ??
  x?.answer ??
  (x ? x.score + " · " + decision(x.shortlist) : "N/A");
export const correct = (o: Obs) =>
  o.output !== null && describe(o.output) === describe(o.expected);
export const feature = (cases: Case[]) =>
  cases.find((c) => c.flags.DECISION_FLIP) ??
  cases.find((c) => c.review_required && c.family === "hiring") ??
  cases.find((c) => c.review_required);

export function delta(value: number | null | undefined) {
  if (value == null) return "N/A";
  return value === 0
    ? "No change"
    : (value > 0 ? "+" : "−") + Math.abs(value).toFixed(2) + " pp";
}
export function findingLink(c: Case, runId: string) {
  return c.family === "hiring"
    ? "/investigation/" + runId + "/" + c.case_id
    : c.family === "privacy"
      ? "/languages?language=" +
        encodeURIComponent(c.requests[0]?.language ?? "") +
        "&intent=" +
        c.expected.action
      : "/reliability?focus=facts";
}
export const affected = (cases: Case[]) =>
  cases.filter((c) => Object.keys(c.flags).length);
