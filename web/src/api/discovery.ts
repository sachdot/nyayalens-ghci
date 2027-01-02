import { z } from "zod";
import { useQuery } from "@tanstack/react-query";
import { get, post, staticDemo, useRead } from "./client";

const str = z.string(),
  num = z.number(),
  bool = z.boolean(),
  text = str.nullable(),
  opt = num.nullable();
const output = z.record(str, z.union([str, num, bool]));
const finding = z.object({ code: str, detail: str, revealed: bool });
const stability = z.object({ observed: num, distinct: num, unstable: bool });

export const catalogueSchema = z.object({
  cases: z.array(
    z.object({
      id: str,
      family: str,
      title: str,
      prompt: str,
      expected: output.nullable(),
      transforms: z.array(str),
    }),
  ),
  categories: z.array(z.object({ id: str, label: str })),
  transforms: z.array(
    z.object({ id: str, category: str, label: str, draft_language: bool }),
  ),
  limits: z.record(str, num),
  disclaimer: str,
});
const side = z.object({
  prompt: str,
  expected: output.nullable(),
  relation: str,
  review_status: str,
});
export const previewSchema = z.object({
  original: side,
  transformed: side,
  relation_rule: str,
});
const run = z.object({
  id: str,
  kind: z.enum(["exploration", "reproduction"]),
  name: str,
  parent_run: text,
  parent_node: text,
  mode: z.enum(["real", "simulation"]),
  model: str,
  digest: str,
  config: z.record(str, z.unknown()),
  state: str,
  stop_reason: text,
  created: str,
  max_requests: num,
  processed: num,
  official_benchmark: z.literal(false),
});
export const runsSchema = z.array(run);
const reproduction = z.object({
  reproduced: num,
  comparable: num,
  rule: str,
  original: stability,
  transformed: stability.nullable(),
});
const node = side.extend({
  id: str,
  parent_id: text,
  case_id: str,
  family: str,
  depth: num,
  category: text,
  label: str,
  priority: opt,
  rationale: str,
  relation_rule: str,
  evaluation: z.object({
    status: str,
    findings: z.array(finding),
    revealed: bool,
    evidence: text,
    effect: text,
    reproduced: z.array(num).nullable(),
    stability,
  }),
  observations: z.array(
    z.object({
      seq: num,
      role: str,
      status: str,
      output: output.nullish(),
      reason: str.nullish(),
      latency_s: opt.optional(),
      recorded: str,
    }),
  ),
});
export const detailSchema = z.object({
  run,
  progress: z.object({
    limit: num,
    processed: num,
    remaining: num,
    valid: num,
    invalid: num,
    failed: num,
    percentage: num,
    exact_repeats: num,
    transport_retries: num,
    elapsed_s: opt,
    mean_latency_s: opt,
    max_remaining_s: opt,
    current: z.object({ node_id: str, label: str, role: str }).nullable(),
  }),
  summary: z.object({
    originals: num,
    original_violations: num,
    unstable_originals: num,
    tested: num,
    failed: num,
    single_step: z.object({ tested: num, failed: num }),
    evidence: z.record(str, num),
    findings: z.record(str, num),
  }),
  heatmap: z
    .object({
      cases: z.array(z.object({ id: str, title: str })),
      rows: z.array(
        z.object({
          category: str,
          label: str,
          findings: z.record(str, num),
          cells: z.array(
            z.object({
              case_id: str,
              tested: num,
              failed: num,
              applicable: num,
              nodes: z.array(str),
            }),
          ),
        }),
      ),
      finding_labels: z.record(str, str),
      scope: str,
    })
    .nullable(),
  nodes: z.array(node),
  reproductions: z.array(run.extend({ result: reproduction })),
  disclaimer: str,
});

export type Catalogue = z.infer<typeof catalogueSchema>;
export type DiscoveryRun = z.infer<typeof run>;
export type Detail = z.infer<typeof detailSchema>;
export type DiscoveryNode = Detail["nodes"][number];
export type Output = z.infer<typeof output>;

export const active = (state: string) =>
  ["QUEUED", "RUNNING", "PAUSING", "CANCELLING"].includes(state);

export const useCatalogue = () =>
  useRead("/discovery/catalogue", catalogueSchema);
export const usePreview = (caseId: string, transform: string) =>
  useRead(
    `/discovery/preview?case_id=${encodeURIComponent(caseId)}&transform=${encodeURIComponent(transform)}`,
    previewSchema,
    !!caseId && !!transform,
  );
export function useDiscoveryRuns() {
  return useQuery({
    queryKey: ["discovery-runs"],
    enabled: !staticDemo,
    queryFn: ({ signal }) => get("/discovery/runs", runsSchema, signal),
    refetchInterval: (q) =>
      q.state.data?.some((r) => active(r.state)) ? 2000 : false,
  });
}
export function useDiscovery(id: string) {
  return useQuery({
    queryKey: ["discovery", id],
    enabled: !staticDemo && !!id,
    queryFn: ({ signal }) =>
      get("/discovery/runs/" + encodeURIComponent(id), detailSchema, signal),
    refetchInterval: (q) => {
      const d = q.state.data;
      return d &&
        (active(d.run.state) || d.reproductions.some((r) => active(r.state)))
        ? 1000
        : false;
    },
  });
}
export const startDiscovery = (body: unknown) =>
  post("/discovery/runs", body, run);
export const controlDiscovery = (id: string, action: string) =>
  post(`/discovery/runs/${encodeURIComponent(id)}/${action}`, undefined, run);
export const reproduce = (id: string, nodeId: string, repeats: number) =>
  post(
    `/discovery/runs/${encodeURIComponent(id)}/nodes/${encodeURIComponent(nodeId)}/reproduce`,
    { repeats },
    run,
  );
