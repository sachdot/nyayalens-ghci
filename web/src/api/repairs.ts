import { z } from "zod";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { get, post, staticDemo } from "./client";
import { active } from "./discovery";

const str = z.string(),
  num = z.number(),
  bool = z.boolean(),
  text = str.nullable(),
  opt = num.nullable();
const output = z
  .record(str, z.union([str, num, bool]))
  .nullable()
  .optional();
const source = z.object({
  title: str,
  family: str,
  model: str,
  digest: str,
  prompts: z.array(str),
  codes: z.array(str),
  draft_language: bool,
});
const change = z.object({ original: str, repaired: str });
export const previewSchema = z.object({
  source,
  recommendations: z.array(
    z.object({
      key: str,
      name: str,
      kind: str,
      summary: str,
      recommended: bool,
      why: str,
    }),
  ),
  selected: z.array(str),
  limits: z.record(str, num),
  cost: z.object({ selection: num, verification: num, total: num }),
  previews: z.record(str, z.array(change)),
  guards: z.object({ selection: num, verification: num }),
  minimum_trials: num,
});
const run = z.object({
  id: str,
  title: str,
  family: str,
  mode: z.enum(["real", "simulation"]),
  model: str,
  digest: str,
  config: z.object({
    strategies: z.array(str),
    repeats: num,
    guard_repeats: num,
  }),
  state: str,
  stop_reason: text,
  max_requests: num,
  processed: num,
  current: z.object({ phase: str, trial: num, side: num }).nullable(),
});
const score = z.object({
  key: str,
  name: str,
  kind: str,
  identical_inputs: bool,
  target_trials: num,
  target_before: num,
  target_after: num,
  target_after_wilson95: z.array(num).nullable(),
  resolved: z.array(str),
  remaining: z.array(str),
  guard_trials: num,
  new_failures: z.array(
    z.object({
      case: str,
      trial: num,
      problems: z.array(str),
      before: z.array(output),
      after: z.array(output),
    }),
  ),
  coverage: opt,
  latency_overhead_s: opt,
  latency_overhead_pct: opt,
  extra_requests: num,
  verdict: str,
  reason: str,
});
export const detailSchema = z.object({
  run,
  source,
  result: z.object({
    verdict: str,
    reason: str,
    recommended: text,
    selection: z.array(score),
    verification: z.array(score),
  }),
  strategies: z.array(
    z.object({
      key: str,
      name: str,
      kind: str,
      summary: str,
      changes: z.array(change),
    }),
  ),
  responses: z.record(
    str,
    z.array(
      z.object({
        trial: num,
        before: z.array(output),
        model_after: z.array(output),
        after: z.array(output),
        withheld: z.array(bool),
      }),
    ),
  ),
  uncertainty: z.array(str),
  applied: text,
  history: z.array(z.object({ action: str, strategy: text, at: str })),
  inference: z.object({
    sent: num,
    limit: num,
    selection: num,
    verification: num,
    no_response: num,
  }),
  note: str,
});
export type RepairPreview = z.infer<typeof previewSchema>;
export type RepairDetail = z.infer<typeof detailSchema>;
export type Score = z.infer<typeof score>;
export type RepairRef =
  | { type: "minimization"; id: string }
  | { type: "discovery" | "audit"; run: string; case: string };

const path = (id: string) => "/repairs/runs/" + encodeURIComponent(id);
export function useRepairPreview(body: {
  source: RepairRef;
  strategies?: string[];
  repeats: number;
  guard_repeats: number;
}) {
  return useQuery({
    queryKey: ["repair-preview", body],
    enabled: !staticDemo,
    retry: false,
    placeholderData: keepPreviousData,
    queryFn: () => post("/repairs/preview", body, previewSchema),
  });
}
export function useRepairs(enabled: boolean) {
  return useQuery({
    queryKey: ["repairs"],
    enabled: enabled && !staticDemo,
    retry: false,
    queryFn: ({ signal }) => get("/repairs/runs", z.array(run), signal),
    refetchInterval: (q) =>
      q.state.data?.some((r) => active(r.state)) ? 2000 : false,
  });
}
export function useRepair(id: string) {
  return useQuery({
    queryKey: ["repair", id],
    enabled: !staticDemo && !!id,
    queryFn: ({ signal }) => get(path(id), detailSchema, signal),
    refetchInterval: (q) =>
      q.state.data && active(q.state.data.run.state) ? 1000 : false,
  });
}
export const startRepair = (body: unknown) => post("/repairs/runs", body, run);
export const controlRepair = (id: string, action: string) =>
  post(`${path(id)}/${action}`, undefined, run);
export const decideRepair = (
  id: string,
  action: "apply" | "revert",
  strategy?: string,
) =>
  post(
    path(id) + "/decision",
    { action, strategy },
    z.object({ applied: text }),
  );
export const configPath = (id: string) => path(id) + "/config";
