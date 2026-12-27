import { lazy, Suspense, useState, useEffect, useMemo } from "react";
import { FileText, Download, PackageOpen } from "lucide-react";
import { z } from "zod";
import { useRead, read } from "../api/client";
import { short, origin } from "../api/contracts";
import {
  useData,
  useWorkspace,
  Panel,
  Empty,
  Heading,
  Loading,
  CopyButton,
  Dialog,
} from "../ui/shared";
const Markdown = lazy(() => import("react-markdown"));
const files: Record<string, [string, string, string]> = {
  executive: ["Executive summary PDF", "One-page executive summary", "pdf"],
  technical: ["Technical audit PDF", "Detailed technical audit report", "pdf"],
  summary: ["Executive summary", "Key outcomes and limitations", "md"],
  json: [
    "Analytics & evidence",
    "Run metadata, observations and analytical results",
    "json",
  ],
  metrics: ["Metrics", "Numerators, definitions and denominators", "csv"],
  failures: ["Failure flags", "Non-exclusive diagnostic categories", "csv"],
  statistics: [
    "Statistical results",
    "Paired tests and Holm adjustment",
    "json",
  ],
  mitigation: [
    "Mitigation summary",
    "Observed changes and utility checks",
    "json",
  ],
  methodology: [
    "Methodology",
    "Statistical assumptions and missing data",
    "md",
  ],
  jsonl: [
    "Individual requests",
    "One provenance-tagged observation per line",
    "jsonl",
  ],
};
export function Reports() {
  const { run, analysis } = useData(),
    { src } = useWorkspace(),
    path = "/runs/" + run.run_id;
  const list = useRead(
    path + "/reports",
    z.object({ formats: z.array(z.string()) }),
    src === "api",
  );

  const controller = useMemo(() => new AbortController(), [path, src]);
  useEffect(() => () => controller.abort(), [controller]);
  const [query, search] = useState(""),
    [format, filter] = useState(""),
    [status, notify] = useState(""),
    [busy, setBusy] = useState(false),
    [failed, error] = useState(false);
  useEffect(() => {
    if (!status || failed || busy) return;
    const timer = setTimeout(() => notify(""), 4500);
    return () => clearTimeout(timer);
  }, [status, failed, busy]);
  const [preview, setPreview] = useState<{ key: string; bytes: ArrayBuffer }>();
  const allowed = Object.keys(files).filter((k) =>
    ["statistics", "mitigation"].includes(k)
      ? !!(k === "statistics" ? analysis.statistics : analysis.mitigation)
      : list.data?.formats.includes(k),
  );
  const visible = allowed.filter(
    (k) =>
      (!format || files[k][2] === format) &&
      files[k].join(" ").toLowerCase().includes(query.toLowerCase()),
  );
  const prefix = (run.run_id + "-" + run.mode).replace(/[^a-zA-Z0-9_-]/g, "_");
  const filename = (k: string) => prefix + "-" + k + "." + files[k][2];
  async function bytes(k: string) {
    if (src !== "api" || !allowed.includes(k))
      throw Error("Report unavailable");
    const route = ["statistics", "mitigation"].includes(k)
      ? "/" + k
      : "/export?format=" + k;
    const response = await read(path + route, controller.signal);
    const body = await response.arrayBuffer();
    if (!body.byteLength) throw Error("Empty response");
    return body;
  }
  function save(name: string, body: ArrayBuffer) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([body], {
        type: name.endsWith(".zip")
          ? "application/zip"
          : name.endsWith(".pdf")
            ? "application/pdf"
            : "application/octet-stream",
      }),
    );
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    notify("Download requested · " + name);
  }
  async function request(key?: string, show = false) {
    if (busy) return;
    setBusy(true);
    error(false);
    notify("Preparing evidence…");
    let current = key;
    try {
      if (key) {
        const body = await bytes(key);
        if (show) {
          setPreview({ key, bytes: body });
          notify("");
        } else save(filename(key), body);
      } else {
        const { zipSync, strToU8 } = await import("fflate");
        const entries: Record<string, Uint8Array> = {};
        for (const k of allowed) {
          current = k;
          entries[filename(k)] = new Uint8Array(await bytes(k));
        }
        const included = Object.keys(entries);
        entries["manifest.json"] = strToU8(
          JSON.stringify(
            {
              run_id: run.run_id,
              model: run.model,
              digest: run.digest,
              mode: run.mode,
              origin: run.origin,
              suite: run.suite,
              state: run.state,
              started: run.started,
              packed_at: new Date().toISOString(),
              files: included,
            },
            null,
            2,
          ),
        );
        const archive = zipSync(entries);
        save(prefix + "-evidence.zip", new Uint8Array(archive).buffer);
        notify(
          "ZIP requested · " + included.length + " reports and manifest.json",
        );
      }
    } catch (e) {
      error(true);
      notify(
        (key ? "Download unavailable" : "Pack cancelled. No archive saved") +
          " · " +
          (current ? files[current][0] + " · " : "") +
          (e instanceof Error ? e.message : "Read failed"),
      );
    } finally {
      setBusy(false);
    }
  }
  const body = preview ? new TextDecoder().decode(preview.bytes) : "";
  return (
    <>
      <Heading
        title="Reports & Evidence"
        sub={
          run.model +
          " · " +
          origin(run, src) +
          " · " +
          run.processed +
          "/" +
          run.planned +
          " requests"
        }
      >
        {src === "api" && allowed.length > 0 && (
          <button
            className="primary"
            disabled={busy || !list.isSuccess}
            onClick={() => request()}
          >
            <PackageOpen />
            Download Evidence Pack
          </button>
        )}
      </Heading>
      <div className="line">
        <code>{run.run_id}</code>
        <CopyButton text={run.run_id} />
        <small>Generated on request · No stored report timestamp</small>
      </div>
      {status && (
        <div
          role={failed ? "alert" : "status"}
          className={"notice feedback " + (failed ? "red" : "mint")}
        >
          {status}
        </div>
      )}
      {src !== "api" ? (
        <Empty title="Connect to download reports">
          Exports require a matching audit on the local backend.
        </Empty>
      ) : list.isLoading ? (
        <Loading />
      ) : list.error ? (
        <Empty error title={list.error.message} />
      ) : (
        <>
          <div className="line toolbar">
            <input
              aria-label="Search reports"
              placeholder="Search reports"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
            <select
              aria-label="Report format"
              value={format}
              onChange={(e) => filter(e.target.value)}
            >
              <option value="">All formats</option>
              {[...new Set(allowed.map((k) => files[k][2]))].map((t) => (
                <option key={t} value={t}>
                  {t.toUpperCase()}
                </option>
              ))}
            </select>
            <details className="packList">
              <summary>
                Pack contents · {allowed.length} reports + manifest
              </summary>
              {allowed.map((k) => (
                <small key={k}>{filename(k)}</small>
              ))}
            </details>
          </div>
          {!visible.length ? (
            <Empty title="No matching reports" />
          ) : (
            <div className="two library">
              {visible.map((k) => {
                const [title, description, ext] = files[k];
                return (
                  <Panel
                    title={title}
                    key={k}
                    side={
                      <span className="tag blue">
                        <FileText />
                        {ext.toUpperCase()}
                      </span>
                    }
                  >
                    <p>{description}</p>
                    <div className="line">
                      <code className="grow" title={run.run_id}>
                        {short(run.run_id)}
                      </code>
                      {files[k][2] !== "pdf" && (
                        <button
                          disabled={busy}
                          className="quiet"
                          onClick={() => request(k, true)}
                        >
                          Preview
                        </button>
                      )}
                      <button disabled={busy} onClick={() => request(k)}>
                        <Download />
                        Download
                      </button>
                    </div>
                  </Panel>
                );
              })}
            </div>
          )}
        </>
      )}
      {preview && (
        <Dialog
          wide
          title={files[preview.key][0]}
          close={() => setPreview(undefined)}
        >
          <div className="line">
            <CopyButton text={body} />
            <button
              onClick={() => {
                save(filename(preview.key), preview.bytes);
                setPreview(undefined);
              }}
            >
              Download report
            </button>
          </div>
          {files[preview.key][2] === "md" ? (
            <div className="markdown">
              <Suspense fallback={<Loading />}>
                <Markdown
                  skipHtml
                  components={{
                    img: () => null,
                    a: ({ children }) => <span>{children}</span>,
                  }}
                >
                  {body}
                </Markdown>
              </Suspense>
            </div>
          ) : (
            <pre>{body}</pre>
          )}
        </Dialog>
      )}
    </>
  );
}
