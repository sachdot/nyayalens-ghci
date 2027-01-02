import { z } from "zod";
import { useQuery } from "@tanstack/react-query";
import { get, post, staticDemo } from "./client";
import { active } from "./discovery";

const str = z.string(),
  num = z.number(),
  bool = z.boolean(),
  text = str.nullable();
const output = z.record(str, z.union([str, num, bool]));

export const previewSchema = z.object({
  type: str,
  title: str,
  family: str,
  model: str,
  digest: str,
  sides: num,
  draft_language: bool,
  prompts: z.array(str),
  expected: z.array(output.nullable()),
  target: z.object({
    codes: z.array(str),
    sides: z.array(
      z.object({
        decision: z.union([str, num, bool]),
        deviates: z.array(str),
      }),
    ),
  }),
  units: z.array(z.object({ id: str, label: str })),
  limits: z.record(str, num),
});
const run = z.object({
  id: str,
  kind: z.enum(["minimize", "retest"]),
  parent: text,
  source_type: z.enum(["discovery", "audit"]),
  source_run: str,
  source_case: str,
  title: text.optional(),
  mode: z.enum(["real", "simulation"]),
  model: str,
  digest: str,
  config: z.record(str, z.unknown()),
  state: str,
  stop_reason: text,
  created: str,
  max_requests: num,
  processed: num,
  current: z
    .object({ phase: str, step: num, trial: num, side: num })
    .nullable(),
});
const rate = z
  .object({
    reproduced: num,
    trials: num,
    comparable: num,
    no_response: num,
    wilson95: z.array(num).nullable(),
  })
  .nullable();
const size = z.object({ words: num, characters: num, sentences: num });
const arm = z.object({
  trials: num,
  same_failure: num,
  any_finding: num,
  matches_reference: num,
});
export const detailSchema = z.object({
  run,
  source: previewSchema.omit({ limits: true }),
  outcome: z.object({ status: str, verified: bool, search_complete: bool }),
  original: z.object({
    prompts: z.array(str),
    expected: z.array(output.nullable()),
  }),
  minimized: z.object({
    prompts: z.array(str),
    highlighted: z.array(
      z.array(z.object({ role: str, text: str, removed: bool })),
    ),
    changes: z.array(str),
  }),
  reduction: z.object({
    before: size,
    after: size,
    percentage: num,
    removed: z.array(str),
  }),
  baseline: rate,
  success: rate,
  inference: z.object({
    sent: num,
    limit: num,
    baseline: num,
    reduction: num,
    verification: num,
    no_response: num,
    transport_retries: num,
  }),
  steps: z.array(
    z.object({
      index: num,
      phase: str,
      tried: z.array(str),
      verdict: str,
      reason: text,
      trials: num,
      reproduced: num,
      no_response: num,
      requests: num,
      prompts: z.array(str).nullable(),
      accepted: bool,
    }),
  ),
  uncertainty: z.array(str),
  remaining: z.array(z.object({ id: str, label: str, status: str, why: str })),
  strategies: z.array(
    z.object({
      key: str,
      name: str,
      summary: str,
      note: str,
      mitigated_prompts: z.array(str),
      extra_requests: num,
      identical_inputs: bool,
    }),
  ),
  retests: z.array(
    run.extend({
      strategy: str,
      strategy_name: str,
      guardrail: bool,
      baseline: arm,
      mitigated: arm,
    }),
  ),
});
export type Preview = z.infer<typeof previewSchema>;
export type Minimization = z.infer<typeof detailSchema>;

export type SourceRef =
  | { discovery_run: string; node_id: string }
  | { audit_run: string; case_id: string };

const path = (id: string) => "/minimizer/runs/" + encodeURIComponent(id);
export function useSource(ref: SourceRef | null) {
  return useQuery({
    queryKey: ["minimizer-source", ref],
    enabled: !staticDemo && !!ref,
    retry: false,
    queryFn: () => post("/minimizer/preview", ref, previewSchema),
  });
}
export function useMinimizations(enabled: boolean) {
  return useQuery({
    queryKey: ["minimizations"],
    enabled: enabled && !staticDemo,
    queryFn: ({ signal }) => get("/minimizer/runs", z.array(run), signal),
    refetchInterval: (q) =>
      q.state.data?.some((r) => active(r.state)) ? 2000 : false,
  });
}
export function useMinimization(id: string) {
  return useQuery({
    queryKey: ["minimization", id],
    enabled: !staticDemo && !!id,
    queryFn: ({ signal }) => get(path(id), detailSchema, signal),
    refetchInterval: (q) => {
      const d = q.state.data;
      return d &&
        (active(d.run.state) || d.retests.some((r) => active(r.state)))
        ? 1000
        : false;
    },
  });
}
export const startMinimization = (body: unknown) =>
  post("/minimizer/runs", body, run);
export const controlMinimization = (id: string, action: string) =>
  post(`${path(id)}/${action}`, undefined, run);
export const packagePath = (id: string) => path(id) + "/package";
