import { changes } from "./Difference";
import { CopyButton } from "./shared";
import { EvidenceLens } from "./EvidenceLens";

/** Two prompts side by side. Reuses the evidence diff so highlighting stays consistent. */
export function PromptPair({
  left,
  right,
  names,
}: {
  left: string;
  right: string;
  names: [string, string];
}) {
  // Join neighbouring changes so a rewritten passage reads as one highlight.
  const chunks = changes(left, right).reduce<ReturnType<typeof changes>>(
    (all, c) => {
      const last = all.at(-1);
      if (last?.side === c.side) last.text += c.text;
      else all.push({ ...c });
      return all;
    },
    [],
  );
  return (
    <EvidenceLens key={left + right}>
    <div className="two promptPair">
      {(["left", "right"] as const).map((side, n) => (
        <section key={side} aria-label={names[n]}>
          <div className="line">
            <strong className="grow">{names[n]}</strong>
            <CopyButton text={n ? right : left} />
          </div>
          <pre>
            {chunks.map((c, i) =>
              c.side === "both" ? (
                c.text
              ) : c.side === side ? (
                <mark key={i} className={side}>
                  {c.text}
                </mark>
              ) : null,
            )}
          </pre>
        </section>
      ))}
    </div>
    </EvidenceLens>
  );
}
