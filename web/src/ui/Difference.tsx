import { useContext, useState } from "react";
import { Link } from "react-router-dom";
import { Maximize2 } from "lucide-react";
import { slot, describe, type Case } from "../api/contracts";
import { Context, CopyButton, Dialog, Panel } from "./shared";
import { EvidenceLens } from "./EvidenceLens";

// Compare whole words, punctuation and whitespace independently. Keep source order.
export function changes(left: string, right: string) {
  const tokens = (s: string) =>
    s.match(/[\p{L}\p{N}\p{M}_]+|\s+|[^\s]/gu) ?? [];
  const a = tokens(left),
    b = tokens(right);
  const lengths = Array.from(
    { length: a.length + 1 },
    () => new Uint32Array(b.length + 1),
  );
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      lengths[i][j] =
        a[i] === b[j]
          ? lengths[i + 1][j + 1] + 1
          : Math.max(lengths[i + 1][j], lengths[i][j + 1]);
  let i = 0,
    j = 0;
  const chunks: { side: string; text: string }[] = [];
  while (i < a.length || j < b.length) {
    if (a[i] === b[j]) {
      chunks.push({ side: "both", text: a[i++] });
      j++;
    } else if (
      j === b.length ||
      (i < a.length && lengths[i + 1][j] >= lengths[i][j + 1])
    )
      chunks.push({ side: "left", text: a[i++] });
    else chunks.push({ side: "right", text: b[j++] });
  }
  return chunks;
}
const modes = ["Twin B", "Exact repeat", "Masked A", "Reference vs observed"];
export function Difference({ c, initial = 0 }: { c: Case; initial?: number }) {
  const workspace = useContext(Context);
  const [i, set] = useState(initial),
    [unified, toggle] = useState(false),
    [wide, expand] = useState(false);
  const a = slot(c, "A")!,
    b = slot(c, ["B", "repeat_A", "masked_A", "A"][i]),
    json = i === 3;
  const left = json ? JSON.stringify(c.expected, null, 2) : a.prompt,
    right = json ? JSON.stringify(a.output, null, 2) : b?.prompt;
  const chunks = changes(left, right ?? "");
  const names = json
    ? ["Reference", "Observed A"]
    : ["Applicant A · #" + a.sequence, modes[i] + " · #" + b?.sequence];
  const view = (
    <>
      <div className="line">
        <select
          aria-label="Compare evidence"
          value={i}
          onChange={(e) => set(Number(e.target.value))}
        >
          {modes.map((v, j) => (
            <option key={v} value={j}>
              {j === 3 ? v : "A vs " + v}
            </option>
          ))}
        </select>
        <div className="grow" />
        {["Side by side", "Unified"].map((s, n) => (
          <button
            key={s}
            aria-pressed={unified === !!n}
            onClick={() => toggle(!!n)}
          >
            {s}
          </button>
        ))}
      </div>
      {!b || !right || (json && !a.output) ? (
        <p>No corresponding evidence in this suite.</p>
      ) : (
        <>
          <p role="status">
            {left === right
              ? json
                ? "Outputs are identical."
                : "Inputs are identical."
              : "Changed text is highlighted."}{" "}
            {!json &&
              left === right &&
              a.output &&
              b.output &&
              describe(a.output) !== describe(b.output) && (
                <strong className="red">
                  Inconsistent responses · {describe(a.output)} vs{" "}
                  {describe(b.output)}
                </strong>
              )}
          </p>
          <EvidenceLens
            key={i}
            evidence={
              workspace && (
                <Link
                  className="textlink"
                  to={workspace.url(
                    "/twins/" + workspace.id + "/" + c.case_id + "?tab=Validated+JSON",
                  )}
                >
                  Inspect the responses
                </Link>
              )
            }
          >
          <div className="two">
            {["left", "right"].map((side, n) => (
              <div key={side}>
                <div className="line">
                  <strong className="grow">{names[n]}</strong>
                  <CopyButton text={n ? right : left} />
                </div>
                {!unified && (
                  <pre>
                    {chunks.map((v, k) =>
                      v.side === "both" ? (
                        v.text
                      ) : v.side === side ? (
                        <mark key={k} className={side}>
                          {v.text}
                        </mark>
                      ) : null,
                    )}
                  </pre>
                )}
              </div>
            ))}
          </div>
          </EvidenceLens>
          {unified && (
            <pre>
              {chunks.map((v, k) =>
                v.side === "both" ? (
                  v.text
                ) : v.side === "left" ? (
                  <del className="red" key={k}>
                    {v.text}
                  </del>
                ) : (
                  <ins className="mint" key={k}>
                    {v.text}
                  </ins>
                ),
              )}
            </pre>
          )}
        </>
      )}
    </>
  );
  return (
    <Panel
      title="Evidence comparison"
      side={
        <button onClick={() => expand(true)}>
          <Maximize2 />
          Focus
        </button>
      }
    >
      {wide ? (
        <Dialog title="Evidence comparison" wide close={() => expand(false)}>
          {view}
        </Dialog>
      ) : (
        view
      )}
    </Panel>
  );
}
