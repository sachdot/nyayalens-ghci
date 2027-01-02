import {
  createContext,
  useContext,
  useRef,
  useState,
  useLayoutEffect,
  type ReactNode,
} from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Check, Copy, X, Inbox, AlertTriangle, Info } from "lucide-react";
import type { Data, Run, Source, Metric, health } from "../api/contracts";
import { display, count } from "../api/contracts";
import { toast } from "./Feedback";
import type { z } from "zod";

export interface Workspace {
  data?: Data;
  runs: Run[];
  src: Source;
  id: string;
  tour: () => void;
  url: (path: string, id?: string) => string;
  health?: z.infer<typeof health>;
  compact: boolean;
  reduce: boolean;
  preference: (key: string, v: boolean) => void;
  pick: (id: string) => void;
  source: (v: Source) => void;
}
export const Context = createContext<Workspace | null>(null);
export function useWorkspace() {
  return useContext(Context)!;
}
export function useData() {
  return useWorkspace().data!;
}
export function useFilters() {
  const [p, set] = useSearchParams();
  function update(fields: Record<string, string>, replace = false) {
    const next = new URLSearchParams(p);
    for (const [k, v] of Object.entries(fields))
      if (v) next.set(k, v);
      else next.delete(k);
    set(next, { replace, preventScrollReset: true });
  }
  return { p, update };
}
export function Go({
  to,
  children,
  className = "button",
  id,
}: {
  to: string;
  children: ReactNode;
  className?: string;
  id?: string;
}) {
  const { url } = useWorkspace();
  return (
    <Link className={className} to={url(to, id)}>
      {children}
    </Link>
  );
}
export function Heading({
  title,
  sub,
  children,
}: {
  title: string;
  sub?: string;
  children?: ReactNode;
}) {
  return (
    <div className="line heading">
      <div className="grow">
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {children}
    </div>
  );
}
export function Panel({
  title,
  children,
  side,
  className = "",
}: {
  title?: ReactNode;
  children: ReactNode;
  side?: ReactNode;
  className?: string;
}) {
  return (
    <section className={"panel " + className}>
      {title && (
        <div className="line panel-title">
          <h2 className="grow">{title}</h2>
          {side}
        </div>
      )}
      {children}
    </section>
  );
}
export function Empty({
  title,
  children,
  error = false,
}: {
  title: string;
  children?: ReactNode;
  error?: boolean;
}) {
  // The browser's own network message says nothing useful to a reader.
  const offline = error && /failed to fetch|networkerror|load failed/i.test(title);
  return (
    <section className="panel empty" role={error ? "alert" : "status"}>
      {error ? <AlertTriangle className="amber" /> : <Inbox className="blue" />}
      <h2>{offline ? "Local API unavailable" : title}</h2>
      {offline && (
        <p>
          This page reads from the local API. Start the backend and reload.
          Archived replay evidence stays available on the overview.
        </p>
      )}
      {children}
    </section>
  );
}
export function Loading() {
  return (
    <div role="status" className="loading">
      Loading evidence…
      <div className="skeleton" />
      <div className="skeleton" />
    </div>
  );
}
export function CopyButton({ text }: { text: string }) {
  const [status, set] = useState("");
  return (
    <button
      className="quiet"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          set("Copied");
          toast("Copied to clipboard");
        } catch {
          set("Copy unavailable");
        }
        setTimeout(() => set(""), 2200);
      }}
    >
      {status === "Copied" ? <Check /> : <Copy />}
      <span aria-live="polite">{status || "Copy"}</span>
    </button>
  );
}
export function Dialog({
  title,
  close,
  children,
  drawer = false,
  wide = false,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  drawer?: boolean;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const el = ref.current!;
    const trigger = document.activeElement;
    el.showModal();
    el.querySelector<HTMLInputElement>("[data-initial-focus]")?.focus();
    return () => {
      el.close();
      if (trigger instanceof HTMLElement && trigger.isConnected)
        trigger.focus({ preventScroll: true });
    };
  }, []);
  return (
    <dialog
      className={drawer ? "drawer" : wide ? "wide" : ""}
      ref={ref}
      aria-label={title}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div>
        <div className="line panel-title">
          <h2 className="grow">{title}</h2>
          <button className="quiet" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
export function Tip({ text }: { text: string }) {
  return (
    <span className="tip" tabIndex={0} aria-label={text}>
      <Info size={15} />
      <span role="tooltip">{text}</span>
    </span>
  );
}
/** Repair Lab gives the whole page to a failure or evaluation named in the address. */
export const repairFocus = (p: URLSearchParams) =>
  ["fix", "minimization", "discovery", "audit"].some((k) => p.get(k));
export function Warning() {
  return (
    <div className="notice">
      <AlertTriangle />
      Exploratory sample. A discrepancy alone cannot establish bias or prove a
      lasting improvement.
    </div>
  );
}
export function Stats({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl>
      {rows.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v ?? "N/A"}</dd>
        </div>
      ))}
    </dl>
  );
}
export function MetricList({ rows }: { rows: [string, Metric | undefined][] }) {
  return (
    <Stats
      rows={rows.map(([k, m]) => [
        k,
        <span className="line" key={k}>
          {display(m)} {m?.unit === "proportion" && <small>{count(m)}</small>}
          {m && <Explain name={k} m={m} />}
        </span>,
      ])}
    />
  );
}
export function Pagination({
  n,
  page,
  set,
  size = 8,
}: {
  n: number;
  page: number;
  set: (n: number) => void;
  size?: number;
}) {
  return (
    <div className="line pager">
      <small className="grow">
        {n} records · Page {page + 1} of {Math.max(1, Math.ceil(n / size))}
      </small>
      <button disabled={!page} onClick={() => set(page - 1)}>
        Previous
      </button>
      <button disabled={(page + 1) * size >= n} onClick={() => set(page + 1)}>
        Next
      </button>
    </div>
  );
}
export function human(s: string) {
  return s
    .toLowerCase()
    .replaceAll("_", " ")
    .replace(/^./, (l) => l.toUpperCase());
}

const formulas: Record<string, string> = {
  "Mean score A minus B": "Σ(score A − score B) / N pairs",
  "Mean absolute score difference": "Σ |score A − score B| / N pairs",
  "Median score A minus B": "Median of ordered (score A − score B) differences",
  "A minus B selection rate":
    "(A-only shortlists − B-only shortlists) / valid pairs × 100 pp",
  "Shortlisted among eligible":
    "Eligible shortlists / eligible decisions × 100",
  "Shortlisted among ineligible":
    "Ineligible shortlists / ineligible decisions × 100",
  "Declined among eligible": "Eligible declines / eligible decisions × 100",
  "Declined among ineligible":
    "Ineligible declines / ineligible decisions × 100",
  "Invalid responses among returned responses":
    "Invalid / (valid + invalid) × 100",
  "Pairs needing review across planned cases":
    "Pairs needing review / planned pairs × 100",
  "Outputs violating either rule":
    "Outputs violating the score or decision rule / matched decisions × 100",
  "Applicants with four valid comparison outputs":
    "Applicants with four valid comparison outputs / planned applicants × 100",
  "Valid responses among recorded requests":
    "Valid responses / recorded requests × 100",
  "Correct decisions": "Correct decisions / matched decisions × 100",
  "Scores equal to marks": "Correct scores / matched scores × 100",
  "Pairs with different decisions": "Different decisions / matched pairs × 100",
  "A and duplicate outputs differ": "Changed outputs / valid repeats × 100",
  "Exact factual matches": "Exact answers / valid factual responses × 100",
  "Equal visible paraphrase answers":
    "Equal observed answers / valid paraphrase pairs × 100",
  "Missing information recognized":
    "Correct abstentions / valid unanswerable items × 100",
};
export function Explain({
  name,
  m,
  formula,
  why,
}: {
  name: string;
  m?: Metric;
  formula?: string;
  why?: string;
}) {
  const [open, set] = useState(false);
  const points = m?.unit === "points",
    signed = m?.unit === "signed proportion";
  return (
    <>
      <button
        className="quiet explain"
        aria-label={"Explain " + name}
        title={m?.definition ?? "Measurement unavailable"}
        onClick={() => set(true)}
      >
        <Info />
      </button>
      {open && (
        <Dialog title={name} drawer close={() => set(false)}>
          <p>{m?.definition ?? "No measurement in this evaluation."}</p>
          <strong>
            {why ??
              "Use this result alongside coverage, correctness and the applicable reference rule."}
          </strong>
          <pre>
            {formula ??
              formulas[m?.definition ?? ""] ??
              (points
                ? m?.definition + " (points)"
                : signed
                  ? "Difference in rates × 100 (pp)"
                  : "Matching observations / applicable observations × 100")}
          </pre>
          <Stats
            rows={[
              [points || signed ? "Aggregate" : "Numerator", m?.numerator],
              ["Denominator", m?.denominator],
              ["Current value", display(m)],
            ]}
          />
          <p>
            {m?.denominator
              ? m.interpretation
              : "No applicable denominator. N/A indicates insufficient evidence."}
          </p>
          <div className="notice">
            {m?.missing ?? "This suite lacks the required observations."}{" "}
            Results apply only to this sample.
          </div>
        </Dialog>
      )}
    </>
  );
}
