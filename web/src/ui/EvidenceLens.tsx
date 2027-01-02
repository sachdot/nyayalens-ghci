import { useEffect, useRef, useState, type ReactNode } from "react";

interface Found {
  field: string;
  from: string;
  to: string;
}

function fieldName(mark: Element) {
  // The word just before a changed value is normally its field name. Diff output
  // splits words and spaces into separate nodes, so look back past the blanks.
  let node = mark.previousSibling,
    text = "";
  while (node && !text.trim()) {
    text = (node.textContent ?? "") + text;
    node = node.previousSibling;
  }
  const before = text.trim().split(/\s+/).pop();
  return before && /^[A-Za-z]{3,}$/.test(before) ? before : "Changed text";
}

/**
 * The Evidence Lens. Wraps any comparison that marks differences with `mark.left`
 * and `mark.right`, then connects each changed pair on hover, focus or tap.
 */
export function EvidenceLens({
  children,
  evidence,
}: {
  children: ReactNode;
  evidence?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [found, set] = useState<Found>();
  const [line, draw] = useState<{ d: string; a: number[]; b: number[] }>();
  const [count, setCount] = useState(0);

  useEffect(() => {
    const surface = ref.current!;
    const sides = () =>
      ["left", "right"].map((s) =>
        Array.from(surface.querySelectorAll<HTMLElement>("mark." + s)).filter(
          (m) => m.textContent?.trim(),
        ),
      );
    function clear() {
      surface
        .querySelectorAll(".lensOn")
        .forEach((m) => m.classList.remove("lensOn"));
      set(undefined);
      draw(undefined);
    }
    function show(target: EventTarget | null) {
      const mark = (target as HTMLElement | null)?.closest?.<HTMLElement>(
        "mark[tabindex]",
      );
      if (!mark || !surface.contains(mark)) return;
      clear();
      const [left, right] = sides();
      const own = mark.classList.contains("left") ? left : right;
      const index = own.indexOf(mark);
      const a = left[index],
        b = right[index];
      [a, b].forEach((m) => m?.classList.add("lensOn"));
      set({
        field: fieldName(a ?? b ?? mark),
        from: a?.textContent?.trim() ?? "not present",
        to: b?.textContent?.trim() ?? "not present",
      });
      if (!a || !b) return;
      const box = surface.getBoundingClientRect();
      const p = a.getBoundingClientRect(),
        q = b.getBoundingClientRect();
      const start = [
        p.left + p.width / 2 - box.left,
        p.bottom - box.top + 4,
      ];
      const end = [q.left + q.width / 2 - box.left, q.bottom - box.top + 4];
      const dip = Math.max(start[1], end[1]) + 34;
      draw({
        a: start,
        b: end,
        d: `M${start[0]} ${start[1]}C${start[0]} ${dip} ${end[0]} ${dip} ${end[0]} ${end[1]}`,
      });
    }
    function prepare() {
      const marks = sides().flat();
      marks.forEach((m) => {
        if (m.tabIndex !== 0) m.tabIndex = 0;
        m.dataset.lens = "";
      });
      setCount(marks.length);
    }
    prepare();
    const observer =
      typeof MutationObserver === "undefined"
        ? null
        : new MutationObserver((changed) => {
            // Drawing the connector must not count as the evidence changing.
            const nodes = changed.flatMap((m) => [
              ...m.addedNodes,
              ...m.removedNodes,
            ]);
            if (
              nodes.every((n) => (n as Element).classList?.contains("lensLines"))
            )
              return;
            clear();
            prepare();
          });
    observer?.observe(surface, { childList: true, subtree: true });
    const over = (e: Event) => show(e.target);
    const key = (e: KeyboardEvent) => e.key === "Escape" && clear();
    // Side-by-side prompts scroll together.
    let syncing = false;
    const scroll = (e: Event) => {
      const from = e.target as HTMLElement;
      if (from.tagName !== "PRE" || syncing) return;
      syncing = true;
      surface.querySelectorAll("pre").forEach((p) => {
        if (p !== from) p.scrollTop = from.scrollTop;
      });
      syncing = false;
    };
    surface.addEventListener("pointerover", over);
    surface.addEventListener("focusin", over);
    surface.addEventListener("click", over);
    surface.addEventListener("keydown", key);
    surface.addEventListener("scroll", scroll, true);
    window.addEventListener("resize", clear);
    return () => {
      observer?.disconnect();
      surface.removeEventListener("pointerover", over);
      surface.removeEventListener("focusin", over);
      surface.removeEventListener("click", over);
      surface.removeEventListener("keydown", key);
      surface.removeEventListener("scroll", scroll, true);
      window.removeEventListener("resize", clear);
    };
  }, []);

  return (
    <div className="lensSurface stack">
      <div ref={ref} className="lensSurface">
        {children}
        {line && (
          <svg className="lensLines" aria-hidden="true">
            <path d={line.d} pathLength={1} />
            <circle cx={line.a[0]} cy={line.a[1]} r={3.5} />
            <circle cx={line.b[0]} cy={line.b[1]} r={3.5} />
          </svg>
        )}
      </div>
      {count > 0 && (
        <div className={"lensNote" + (found ? " on" : "")} aria-live="polite">
          {found ? (
            <>
              <strong>{found.field}</strong>{" "}
              <span>
                <code>{found.from}</code> became <code>{found.to}</code>. This
                is a difference in the text, not proof of what caused a response
                to change.
              </span>
              {evidence}
            </>
          ) : (
            <span>
              Evidence Lens: hover, focus or tap a highlighted difference to
              trace it.
            </span>
          )}
        </div>
      )}
    </div>
  );
}
