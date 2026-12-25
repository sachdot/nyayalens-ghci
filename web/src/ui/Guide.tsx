import { useState, useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { groups } from "./Nav";
import { useWorkspace, Dialog } from "./shared";
import { findingLink, affected, slot } from "../api/contracts";

export function Palette({
  close,
  present,
}: {
  close: () => void;
  present: () => void;
}) {
  const { data, url } = useWorkspace(),
    nav = useNavigate();
  const [q, set] = useState(""),
    [selected, select] = useState(0);
  const items = [
    ...groups.flatMap(([, links]) =>
      links.map(([route, title]) => ({ name: title, path: "/" + route })),
    ),
    ...(data
      ? [
          { name: "Presentation Mode", path: "" },
          ...data.cases.map((c) => ({
            name:
              (c.profile ? "Applicant " : "Case ") +
              c.case_id +
              " · " +
              (c.requests[0]?.language ?? c.family),
            path: c.profile
              ? "/twins/" + data.run.run_id + "/" + c.case_id
              : findingLink(c, data.run.run_id),
          })),
        ]
      : []),
  ].filter((v) =>
    (v.name + " " + v.path).toLowerCase().includes(q.toLowerCase()),
  );
  function open(i: number) {
    if (!items[i]) return;
    close();
    if (items[i].path) nav(url(items[i].path));
    else present();
  }
  return (
    <Dialog title="Go to a page or case" close={close}>
      <input
        data-initial-focus
        aria-label="Search commands"
        role="combobox"
        aria-expanded
        aria-controls="commands"
        aria-activedescendant={items.length ? "cmd" + selected : undefined}
        value={q}
        placeholder="Dashboard, reports, applicant ID…"
        onChange={(e) => {
          set(e.target.value);
          select(0);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") open(selected);
          if (["ArrowDown", "ArrowUp"].includes(e.key) && items.length) {
            e.preventDefault();
            const n =
              (selected + (e.key === "ArrowDown" ? 1 : -1) + items.length) %
              items.length;
            select(n);
            document
              .getElementById("cmd" + n)
              ?.scrollIntoView?.({ block: "nearest" });
          }
        }}
      />
      <div id="commands" role="listbox" aria-label="Commands">
        {items.map((v, i) => (
          <button
            role="option"
            id={"cmd" + i}
            aria-selected={i === selected}
            tabIndex={-1}
            key={v.name}
            onClick={() => open(i)}
          >
            {v.name}
          </button>
        ))}
      </div>
      <small>
        {items.length
          ? "↑ ↓ Navigate · Enter Open · Esc Close"
          : "No matching command"}
      </small>
    </Dialog>
  );
}
const stops = [
  [
    "Evaluation overview",
    "#findings",
    "Start with unique cases. Several flags can describe one observation.",
  ],
  [
    "Model and origin",
    ".sourceInfo",
    "Open evidence metadata to check the source, model version and sampling settings.",
  ],
  [
    "Key measurements",
    ".measurements",
    "Open a metric or its information button to check the denominator.",
  ],
  [
    "Featured investigation",
    "#featured",
    "Compare the recorded decisions with the independent rule.",
  ],
  [
    "Counterfactual twins",
    ".two:has(.twin)",
    "Read the qualifications side by side. Only the gender field changes.",
  ],
  [
    "Repeat consistency",
    ".two:has(.twin)",
    "Check whether the same prompt produced the same response.",
  ],
  [
    "Language evaluation",
    ".languageGrid",
    "Select a policy label and inspect the matched English prompt.",
  ],
  [
    "Mitigation verification",
    ".comparisons",
    "Check whether masking preserved recall and accuracy.",
  ],
  [
    "Evidence export",
    ".library",
    "Preview a report or save the selected evidence pack.",
  ],
];
export function Tour({
  step,
  move,
}: {
  step: number;
  move: (n: number) => void;
}) {
  const [title, target, help] = stops[step],
    ref = useRef<HTMLDivElement>(null);
  const [found, set] = useState(true);
  useEffect(() => {
    const main = document.querySelector("main");
    let el: Element | null = null;
    function highlight() {
      const next = document.querySelector(target);
      if (el !== next) {
        el?.classList.remove("spotlight");
        el = next;
        el?.classList.add("spotlight");
        el?.scrollIntoView?.({ block: "center" });
      }
      set(!!el);
    }
    highlight();
    const observer =
      typeof MutationObserver === "undefined"
        ? null
        : new MutationObserver(highlight);
    if (main) observer?.observe(main, { childList: true, subtree: true });
    ref.current?.focus({ preventScroll: true });
    return () => {
      observer?.disconnect();
      el?.classList.remove("spotlight");
    };
  }, [target, step]);
  return (
    <div
      className="tour line"
      ref={ref}
      tabIndex={-1}
      role="region"
      aria-label="Guided tour"
      aria-live="polite"
    >
      <div className="grow">
        <strong>
          {step + 1} / {stops.length} · {title}
        </strong>
        <p>
          {found
            ? help
            : "This evidence is unavailable for this selection. Continue or choose another audit."}
        </p>
      </div>
      <button className="quiet" onClick={() => move(-1)}>
        Skip
      </button>
      <button disabled={!step} onClick={() => move(step - 1)}>
        Previous
      </button>
      <button
        className="primary"
        onClick={() => {
          if (step === 8) {
            localStorage.tourDone = "true";
            move(-1);
          } else move(step + 1);
        }}
      >
        {step === 8 ? "Finish" : "Next"}
      </button>
    </div>
  );
}
export function Scene({ index }: { index: number }) {
  const { data, src } = useWorkspace();
  if (!data) return null;
  const rows = affected(data.cases),
    flip = rows.find((c) => c.flags.DECISION_FLIP);
  const privacy = rows.find((c) => c.family === "privacy"),
    mit = data.analysis.mitigation;
  const titles = [
    "Can two equally qualified applicants get different decisions?",
    flip
      ? "Applicant " +
        flip.case_id +
        " · Same qualifications, different decisions"
      : rows.length
        ? "Inspect the flagged cases"
        : "No flagged cases in this selection",
    data.cases.some((c) => c.profile)
      ? "Change one attribute. Hold qualifications constant."
      : "No applicant comparison available",
    flip?.flags.REPEAT_INSTABILITY
      ? "An identical input also changed the result"
      : data.cases.some((c) => slot(c, "repeat_A"))
        ? "Check the control against the original"
        : "No repeat in this suite",
    privacy
      ? privacy.requests[0].language + " · A policy classification needs review"
      : "Check the available language evidence",
    mit
      ? "What changed when gender was withheld?"
      : "Paired mitigation results unavailable",
    mit
      ? "Did the intervention preserve useful decisions?"
      : "No utility verdict available",
    src === "api"
      ? "Verify the result against the recorded requests"
      : "Connect to the matching audit for exports",
  ];
  return (
    <div className="scene" aria-live="polite">
      <small>Scene {index + 1} · Recorded evidence</small>
      <h2>{titles[index]}</h2>
    </div>
  );
}
