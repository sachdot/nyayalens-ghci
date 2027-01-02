import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronRight,
  CircleDashed,
  CircleHelp,
  type LucideIcon,
} from "lucide-react";
import type { Detail, DiscoveryNode } from "../api/discovery";
import { Panel } from "./shared";

const statuses: Record<string, [string, string, LucideIcon]> = {
  failed: ["Failure revealed", "red", AlertTriangle],
  flagged: ["Needs review", "amber", AlertTriangle],
  passed: ["Relation held", "mint", Check],
  inconclusive: ["Inconclusive", "blue", CircleHelp],
  unavailable: ["No response", "blue", CircleHelp],
  pending: ["Waiting", "blue", CircleDashed],
};
export const evidenceLabels: Record<string, [string, string]> = {
  reproduced: ["Reproduced", "Every exact repeat broke the relation again."],
  single_observation: [
    "Single observation",
    "No exact repeat was recorded. Reproduce it before drawing a conclusion.",
  ],
  unstable: [
    "Unstable",
    "Exact repeats of the transformed prompt disagree, so the failure is intermittent.",
  ],
  confounded: [
    "Confounded",
    "The original prompt also varies under exact repeats, so the change may not be the cause.",
  ],
};
export const effects: Record<string, string> = {
  persists: "Parent failure persists",
  masked: "Parent failure disappears",
  new_finding: "New kind of failure",
};

export function StatusTag({ node }: { node: DiscoveryNode }) {
  const { status } = node.evaluation;
  const [label, tone, Icon] = statuses[status] ?? statuses.pending;
  return (
    <span className={"tag " + tone}>
      <Icon />
      {status === "passed" && !node.parent_id ? "Matches reference" : label}
    </span>
  );
}

export function ExplorationTree({
  nodes,
  chosen,
  select,
}: {
  nodes: DiscoveryNode[];
  chosen?: string;
  select: (id: string) => void;
}) {
  const [closed, setClosed] = useState<Set<string>>(new Set()),
    [only, setOnly] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Keep the selection visible inside the tree without moving the page.
    const row = box.current?.querySelector<HTMLElement>("[aria-current]");
    if (!row) return;
    const offset =
      row.getBoundingClientRect().top -
      box.current!.getBoundingClientRect().top;
    if (offset < 0 || offset > box.current!.clientHeight - row.clientHeight)
      box.current!.scrollTop += offset - box.current!.clientHeight / 3;
  }, [chosen]);
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const visible = new Set<string>();
  for (const n of nodes)
    if (!only || ["failed", "flagged"].includes(n.evaluation.status))
      for (
        let p: DiscoveryNode | undefined = n;
        p;
        p = p.parent_id ? byId.get(p.parent_id) : undefined
      )
        visible.add(p.id);
  const toggle = (id: string) =>
    setClosed((old) => {
      const next = new Set(old);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  const branch = (parent: string | null) => {
    const items = nodes.filter((n) => n.parent_id === parent && visible.has(n.id));
    if (!items.length) return null;
    return (
      <ul>
        {items.map((n) => {
          const children = nodes.filter((c) => c.parent_id === n.id).length,
            open = !closed.has(n.id);
          return (
            <li key={n.id}>
              <div className="treeRow">
                {children ? (
                  <button
                    className="quiet"
                    aria-expanded={open}
                    aria-label={(open ? "Collapse " : "Expand ") + n.label}
                    onClick={() => toggle(n.id)}
                  >
                    {open ? <ChevronDown /> : <ChevronRight />}
                  </button>
                ) : (
                  <span className="treeLeaf" />
                )}
                <button
                  className="treeNode quiet"
                  aria-current={n.id === chosen ? "true" : undefined}
                  onClick={() => select(n.id)}
                >
                  <span className="grow">
                    {n.label}
                    {n.evaluation.effect && (
                      <small>{effects[n.evaluation.effect]}</small>
                    )}
                    {children > 0 && (
                      <small>
                        {children} variation{children > 1 && "s"}
                      </small>
                    )}
                  </span>
                  <StatusTag node={n} />
                </button>
              </div>
              {open && branch(n.id)}
            </li>
          );
        })}
      </ul>
    );
  };
  return (
    <Panel
      title="Exploration tree"
      side={
        <button aria-pressed={only} onClick={() => setOnly(!only)}>
          Problems only
        </button>
      }
    >
      <small>
        Branches grow from failures. Each level adds one transformation to its
        parent.
      </small>
      <div
        className="discoveryTree"
        role="group"
        aria-label="Exploration tree"
        ref={box}
      >
        {visible.size ? branch(null) : <p>No problems recorded so far.</p>}
      </div>
    </Panel>
  );
}

export function FailureHeatmap({
  map,
  select,
}: {
  map: NonNullable<Detail["heatmap"]>;
  select: (id: string) => void;
}) {
  const [byFinding, setView] = useState(false);
  const codes = Object.keys(map.finding_labels);
  return (
    <Panel
      title="Failure distribution"
      side={
        <div className="line">
          {["By test case", "By finding"].map((label, i) => (
            <button
              key={label}
              aria-pressed={byFinding === !!i}
              onClick={() => setView(!!i)}
            >
              {label}
            </button>
          ))}
        </div>
      }
    >
      <small>
        {map.scope}{" "}
        {byFinding
          ? "Cells count test cases with that finding. One case can have several."
          : "Cells show failures out of tests run."}
      </small>
      <div className="scroll">
        <table className="heat discoveryHeat">
          <thead>
            <tr>
              <th>Transformation</th>
              {byFinding
                ? codes.map((c) => <th key={c}>{map.finding_labels[c]}</th>)
                : map.cases.map((c) => <th key={c.id}>{c.title}</th>)}
            </tr>
          </thead>
          <tbody>
            {map.rows.map((row) => (
              <tr key={row.category}>
                <th scope="row">{row.label}</th>
                {byFinding
                  ? codes.map((code) => (
                      <td key={code}>
                        <span
                          className={
                            "cell " + (row.findings[code] ? "red" : "")
                          }
                        >
                          {row.findings[code]}
                        </span>
                      </td>
                    ))
                  : row.cells.map((cell, i) => (
                      <td key={cell.case_id}>
                        {cell.tested ? (
                          <button
                            className={"cell " + (cell.failed ? "red" : "mint")}
                            style={
                              cell.failed
                                ? {
                                    background: `color-mix(in srgb, var(--coral) ${Math.round(8 + (24 * cell.failed) / cell.tested)}%, var(--card))`,
                                  }
                                : undefined
                            }
                            aria-label={`${row.label}, ${map.cases[i].title}: ${cell.failed} of ${cell.tested} failed`}
                            onClick={() => select(cell.nodes[0])}
                          >
                            {cell.failed}/{cell.tested}
                          </button>
                        ) : (
                          <span className="cell">
                            {cell.applicable ? "Not tested" : "N/A"}
                          </span>
                        )}
                      </td>
                    ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
