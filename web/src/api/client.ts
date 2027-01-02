import { z } from "zod";
import { useQuery } from "@tanstack/react-query";
import * as C from "./contracts";
export const staticDemo = import.meta.env.MODE === "render";
const base = new URL(
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000",
);
if (
  !["127.0.0.1", "localhost"].includes(base.hostname) ||
  base.protocol !== "http:" ||
  base.password ||
  base.username
)
  throw Error("Only local HTTP backends are supported.");
export const endpoint = base.origin + "/api/v1";
export async function read(path: string, signal?: AbortSignal) {
  if (staticDemo) throw Error("Local API unavailable in the hosted demo.");
  const r = await fetch(endpoint + path, {
    method: "GET",
    credentials: "omit",
    redirect: "error",
    signal: AbortSignal.any([
      AbortSignal.timeout(15000),
      ...(signal ? [signal] : []),
    ]),
  });
  if (!r.ok) {
    const e = await r.json().catch(() => null);
    throw Error(e?.message || "Request failed (" + r.status + ")");
  }
  return r;
}
export async function get<T>(
  path: string,
  schema: z.ZodType<T>,
  signal?: AbortSignal,
): Promise<T> {
  const result = schema.safeParse(await (await read(path, signal)).json());
  if (!result.success)
    throw Error("Unexpected data from " + path + ". Check API version.");
  return result.data;
}
export async function post<T>(
  path: string,
  body: unknown,
  schema: z.ZodType<T>,
): Promise<T> {
  if (staticDemo) throw Error("Hosted archive is read-only.");
  const r = await fetch(endpoint + path, {
    method: "POST",
    credentials: "omit",
    redirect: "error",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": crypto.randomUUID(),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(15000),
  });
  const data = await r.json().catch(() => null);
  if (!r.ok)
    throw Error(data?.message || "Request failed (" + r.status + ")");
  return schema.parse(data);
}
export function useRead<T>(
  path: string,
  schema: z.ZodType<T>,
  enabled = true,
  interval: number | false = false,
) {
  return useQuery({
    queryKey: [path],
    queryFn: ({ signal }) => get(path, schema, signal),
    enabled: enabled && !staticDemo,
    refetchInterval: path === "/models" ? 30000 : interval,
  });
}
export function useRuns(enabled: boolean) {
  return useQuery({
    queryKey: ["history"],
    enabled: enabled && !staticDemo,
    refetchInterval: 15000,
    queryFn: async ({ signal }) => {
      const runs: C.Run[] = [];
      while (true) {
        const p = await get(
          "/runs?limit=100&offset=" + runs.length,
          C.page,
          signal,
        );
        runs.push(...p.items);
        if (!p.items.length || runs.length >= p.total)
          return runs.filter((r) => r.mode === "real" && r.origin !== "mock");
      }
    },
  });
}
export function validateReplay(value: unknown): C.Data {
  const data = C.bundle.parse(value);
  const { run, cases, progress, analysis } = data;
  const requests = cases.flatMap((c) => c.requests);
  if (
    run.mode !== "real" ||
    run.origin !== "replay" ||
    !run.digest ||
    run.state !== "COMPLETED" ||
    !analysis.available ||
    !run.planned ||
    run.planned !== run.processed ||
    requests.length !== run.processed ||
    progress?.processed !== run.processed ||
    progress.planned !== run.planned ||
    requests.some((o) => o.status === "missing") ||
    new Set(requests.map((o) => o.id)).size !== requests.length
  ) {
    throw Error("Saved evidence is incomplete or inconsistent.");
  }
  return data;
}

export async function offline() {
  const file = await import("../fixtures/replay.json");
  return validateReplay(file.default);
}
export function useAudit(
  run: C.Run | undefined,
  src: C.Source,
  enabled = true,
) {
  return useQuery<C.Data>({
    queryKey: ["audit", src, run?.run_id, run?.state, run?.processed],
    enabled: enabled && (src !== "api" || !!run),
    refetchInterval: (q) =>
      src === "api" &&
      run &&
      (!C.done(run.state) ||
        (run.state === "COMPLETED" &&
          run.suite === "pilot" &&
          !q.state.data?.analysis.available))
        ? 2500
        : false,
    queryFn: async ({ signal }): Promise<C.Data> => {
      if (src !== "api") return offline();
      if (!run || run.origin === "mock" || run.mode !== "real")
        throw Error("No measured audit selected");
      const path = "/runs/" + encodeURIComponent(run.run_id);
      const [analysis, cases] = await Promise.all([
        get(path + "/analytics", C.analysis, signal),
        get(path + "/cases", z.array(C.item), signal),
      ]);
      return { run, analysis, cases };
    },
  });
}
