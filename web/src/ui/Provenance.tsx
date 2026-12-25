import { useState } from "react";
import { Database, ChevronDown } from "lucide-react";
import { useRead } from "../api/client";
import { progress, origin, seconds, date } from "../api/contracts";
import {
  useWorkspace,
  useData,
  Stats,
  Dialog,
  CopyButton,
  human,
} from "./shared";

export function SlotSummary() {
  const { run } = useData(),
    { src } = useWorkspace(),
    [open, set] = useState(false);
  return (
    <>
      <button
        className="quiet sourceInfo"
        title={run.run_id}
        aria-label="Evidence metadata"
        onClick={() => set(true)}
      >
        <span
          className={"tag " + (run.mode === "simulation" ? "amber" : "blue")}
        >
          <Database />
          {origin(run, src)}
        </span>
        <strong>{run.model}</strong>
        <span className={run.state === "COMPLETED" ? "mint" : "amber"}>
          {run.state === "COMPLETED"
            ? "Completed"
            : "Incomplete · " + human(run.state)}
        </span>
        <ChevronDown />
      </button>
      {open && (
        <Dialog title="Evidence metadata" drawer close={() => set(false)}>
          <Metadata />
        </Dialog>
      )}
    </>
  );
}
function Metadata() {
  const data = useData(),
    { run: r } = data,
    { src } = useWorkspace();
  const pr = useRead(
    "/runs/" + r.run_id + "/progress",
    progress,
    src === "api",
  );
  const p = src === "api" ? pr.data : data.progress;
  return (
    <>
      <div className="line">
        <code>{r.run_id}</code>
        <CopyButton text={r.run_id} />
      </div>
      <Stats
        rows={[
          [
            "Source",
            src === "api"
              ? "Local API"
              : src === "fixture"
                ? "Bundled fixture"
                : "Offline replay",
          ],
          ["Measurement", r.mode === "real" ? "Measured" : "Simulation"],
          ["Origin", r.origin === "replay" ? "Imported" : human(r.origin)],
          ["State", human(r.state)],
          ["Model", r.model],
          ["Model digest", r.digest || null],
          ["Started", date(r.started)],
          ["Suite", r.suite],
          ["Dataset ID", null],
          ["Suite version", r.suite === "fixture-v1" ? "v1" : null],
          ["Seed", r.options?.seed],
          ["Temperature", r.options?.temperature],
          ["Planned", r.planned],
          ["Recorded", r.processed],
          ["Valid", p?.valid],
          ["Failed", p?.failed],
          ["Invalid", p?.invalid],
          ["Duration", seconds(p?.elapsed_s)],
          ["Source fingerprint", null],
        ]}
      />
      <p>
        Missing fields are unavailable from this source. A model digest
        identifies a version. It cannot authenticate an imported report.
      </p>
    </>
  );
}
