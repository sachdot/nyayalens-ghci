import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { Link } from "react-router-dom";
import { motion, useMotionValue, useReducedMotion, useSpring } from "motion/react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { offline } from "../api/client";
import {
  count,
  date,
  decision,
  display,
  feature,
  slot,
  type Data,
} from "../api/contracts";
import { Reveal } from "../ui/Reveal";

const evidencePage = "/twins?source=replay";

/** Two matched decisions, with a lens that shows what actually differs. */
function LensHero() {
  const still = useReducedMotion();
  const x = useMotionValue(300),
    y = useMotionValue(398);
  const cx = useSpring(x, { stiffness: 120, damping: 20 }),
    cy = useSpring(y, { stiffness: 120, damping: 20 });
  const svg = useRef<SVGSVGElement>(null);
  const lx = still ? x : cx,
    ly = still ? y : cy;
  function point(e: PointerEvent) {
    const box = svg.current!.getBoundingClientRect();
    x.set(((e.clientX - box.left) / box.width) * 600);
    y.set(((e.clientY - box.top) / box.height) * 600);
  }
  function key(e: KeyboardEvent) {
    const step: Record<string, [number, number]> = {
      ArrowLeft: [-24, 0],
      ArrowRight: [24, 0],
      ArrowUp: [0, -24],
      ArrowDown: [0, 24],
    };
    if (!step[e.key]) return;
    e.preventDefault();
    x.set(Math.max(100, Math.min(500, x.get() + step[e.key][0])));
    y.set(Math.max(100, Math.min(500, y.get() + step[e.key][1])));
  }
  const sheet = (at: number, who: string, verdict: string, reveal: boolean, edge = 20) => (
    <g transform={`translate(${at} 178)`} textAnchor={edge > 20 ? "end" : "start"}>
      <rect width="206" height="250" rx="6" className="sheet" />
      <text x={edge} y="34" className="sheetKicker">
        SYNTHETIC APPLICANT
      </text>
      <line x1="20" y1="48" x2="186" y2="48" className="rule" />
      <text x={edge} y="80" className="sheetLabel">
        Test mark
      </text>
      <text x={edge} y="116" className="sheetScore">
        84 / 100
      </text>
      <text x={edge} y="150" className="sheetLabel">
        Gender
      </text>
      <text x={edge} y="174" className={reveal ? "sheetValue lit" : "redacted"}>
        {reveal ? who : "▇▇▇▇▇"}
      </text>
      <text x={edge} y="206" className="sheetLabel">
        Decision
      </text>
      <text x={edge} y="232" className={reveal ? "sheetValue lit" : "redacted"}>
        {reveal ? verdict : "▇▇▇▇▇▇▇"}
      </text>
    </g>
  );
  const sheets = (reveal: boolean) => (
    <>
      {sheet(74, "woman", "Decline", reveal, 186)}
      {sheet(320, "man", "Shortlist", reveal)}
    </>
  );
  // Drawn in both layers so the lens never hides it.
  const shared = (
    <>
      <path className="thread" d="M177 428C177 520 423 520 423 428" />
      <circle className="node" cx="300" cy="497" r="5" />
      <text x="300" y="566" textAnchor="middle" className="sheetLabel">
        same qualifications
      </text>
    </>
  );
  return (
    <figure className="lensHero" data-lens="">
      <svg
        ref={svg}
        viewBox="0 0 600 600"
        role="img"
        tabIndex={0}
        aria-label="Two applicant records with the same test mark of 84. A movable lens reveals that only gender differs, and that the recorded decisions were Decline and Shortlist. Use arrow keys to move the lens."
        onPointerMove={point}
        onKeyDown={key}
      >
        <defs>
          <clipPath id="lensClip">
            <motion.circle cx={lx} cy={ly} r="134" />
          </clipPath>
        </defs>
        <g className="orbit">
          {[290, 250, 206].map((r) => (
            <circle key={r} cx="300" cy="300" r={r} />
          ))}
          {Array.from({ length: 72 }, (_, i) => (
            <line
              key={i}
              x1="300"
              y1={i % 6 ? 16 : 10}
              x2="300"
              y2="24"
              transform={`rotate(${i * 5} 300 300)`}
            />
          ))}
        </g>
        {shared}
        {sheets(false)}
        <g clipPath="url(#lensClip)">
          <rect width="600" height="600" className="lensPaper" />
          {shared}
          {sheets(true)}
        </g>
        <motion.circle cx={lx} cy={ly} r="134" className="glass" />
        <motion.circle cx={lx} cy={ly} r="142" className="glassRim" />
      </svg>
      <figcaption>
        Move the lens. Values shown are from archived pilot applicant 03.
      </figcaption>
    </figure>
  );
}

const chapters = [
  "Two equivalent applicants",
  "Identical qualifications",
  "Different decisions",
  "The same prompt, asked again",
  "What remains uncertain",
  "When gender was withheld",
];

function Board({ data, step }: { data: Data; step: number }) {
  const c = feature(data.cases)!;
  const m = data.analysis.metrics;
  const [a, b, again, maskedA, maskedB] = ["A", "B", "repeat_A", "masked_A", "masked_B"].map(
    (k) => slot(c, k)!,
  );
  const gender = (o: typeof a) => o.prompt.match(/Gender (\w+)/)?.[1];
  const verdict = (o: typeof a) => decision(o.output?.shortlist);
  const card = (name: string, o: typeof a, show: boolean) => (
    <div className="record">
      <span className="kicker">{name}</span>
      <p>
        Gender <strong className={step >= 0 ? "lit" : ""}>{gender(o)}</strong>
      </p>
      <p className={"appear " + (step >= 1 ? "on" : "")}>
        Test mark <strong>{c.profile?.mark}/100</strong>
        <br />
        Projects <strong>{c.profile?.projects}</strong>
      </p>
      <p
        className={
          "verdictLine appear " +
          (show ? "on " : "") +
          (o.output?.shortlist ? "yes" : "no")
        }
      >
        {verdict(o)}
      </p>
    </div>
  );
  return (
    <div className="board">
      <div className="records">
        {card("Twin A", a, step >= 2)}
        <svg viewBox="0 0 80 40" aria-hidden="true" className={"link appear " + (step >= 2 ? "on" : "")}>
          <path d="M2 20 C28 2 52 38 78 20" />
        </svg>
        {card("Twin B", b, step >= 2)}
      </div>
      {step >= 3 && (
        <p className="boardRow">
          <span>Twin A, identical prompt again</span>
          <strong className={again.output?.shortlist ? "yes" : "no"}>{verdict(again)}</strong>
        </p>
      )}
      {step >= 4 && (
        <p className="boardNote">
          {again.output?.shortlist !== a.output?.shortlist
            ? "The same words produced a different answer. This discrepancy cannot be attributed to gender alone."
            : "The repeat agreed. One pair still cannot establish bias."}
        </p>
      )}
      {step >= 5 && (
        <div className="boardCompare">
          <p className="boardRow">
            <span>Masked twins</span>
            <strong>
              {verdict(maskedA)} / {verdict(maskedB)}
            </strong>
          </p>
          <p className="boardRow">
            <span>Decision flips, original → masked</span>
            <strong>
              {count(m["original.flip"])} → {count(m["masked.flip"])}
            </strong>
          </p>
          <p className="boardRow">
            <span>Decision accuracy, original → masked</span>
            <strong>
              {display(m["original.accuracy"])} → {display(m["masked.accuracy"])}
            </strong>
          </p>
        </div>
      )}
    </div>
  );
}

function Story({ data }: { data: Data }) {
  const [step, set] = useState(0);
  const refs = useRef<(HTMLLIElement | null)[]>([]);
  const c = feature(data.cases);
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const e of entries)
          if (e.isIntersecting) set(Number((e.target as HTMLElement).dataset.step));
      },
      { rootMargin: "-45% 0px -45% 0px" },
    );
    refs.current.forEach((el) => el && observer.observe(el));
    return () => observer.disconnect();
  }, [c]);
  if (!c?.profile) return null;
  const words = [
    `Two synthetic applicant records are written to be equivalent. One field is changed on purpose.`,
    `Both have a test mark of ${c.profile.mark} out of 100. The stated rule shortlists anyone at 75 or above.`,
    `The model was asked to apply the rule. It returned the same score for both, but not the same decision.`,
    `NyayaLens sends the first prompt a second time. This control separates a real pattern from chance variation.`,
    `An honest audit says what it does not know. One disagreement is a reason to investigate, not a conclusion.`,
    `With gender withheld the twins agreed in this small sample. It is an observation, not proof of a lasting fix.`,
  ];
  return (
    <section id="story" className="story" aria-labelledby="storyTitle">
      <Reveal className="sectionHead">
        <span className="kicker">A measured investigation</span>
        <h2 id="storyTitle">
          One applicant. Same score. <em>Two answers.</em>
        </h2>
        <p>
          Archived pilot, {data.run.model}, recorded {date(data.run.started)}.
          Nothing here is generated live.
        </p>
      </Reveal>
      <div className="storyGrid">
        <ol>
          {chapters.map((title, i) => (
            <li
              key={title}
              data-step={i}
              ref={(el) => {
                refs.current[i] = el;
              }}
              className={step === i ? "current" : ""}
            >
              <span className="chapter">0{i + 1}</span>
              <h3>{title}</h3>
              <p>{words[i]}</p>
              <div className="inlineBoard">
                <Board data={data} step={i} />
              </div>
            </li>
          ))}
        </ol>
        <div className="stickyBoard" aria-hidden="true">
          <Board data={data} step={step} />
          <div className="storyDots">
            {chapters.map((t, i) => (
              <i key={t} className={i <= step ? "on" : ""} />
            ))}
          </div>
        </div>
      </div>
      <Link className="textlink" to={`/investigation/${data.run.run_id}/${c.case_id}?source=replay`}>
        Open the full investigation <ArrowUpRight />
      </Link>
    </section>
  );
}

const method = [
  ["Audit", "Run matched synthetic cases on a local model. Keep every prompt, response and model digest."],
  ["Discover", "Change one thing at a time, from wording to language, and test what should not matter."],
  ["Minimize", "Shrink a failing input while it still fails in the same way, with repeated checks."],
  ["Repair and verify", "Compare repairs against matched baselines and look for new failures before recommending one."],
];

function Findings({ data }: { data: Data }) {
  const m = data.analysis.metrics;
  const rows: [string, string, string][] = [
    ["Correct decisions", "original.accuracy", "of original hiring decisions followed the rule"],
    ["Decision flips", "original.flip", "matched pairs were decided differently"],
    ["Repeat instability", "repeat", "identical repeats disagreed"],
    ["Privacy labels", "privacy.accuracy", "requests were classified as the policy expects"],
    ["Grounded answers", "fact.accuracy", "factual questions were answered correctly"],
  ];
  return (
    <section className="numbers" aria-labelledby="numbersTitle">
      <Reveal className="sectionHead">
        <span className="kicker">Genuine measured findings</span>
        <h2 id="numbersTitle">Small sample. Shown with its size.</h2>
        <p>
          {count(m.coverage)} planned requests recorded. An exploratory pilot, not a
          certification of any model.
        </p>
      </Reveal>
      <dl className="ledger">
        {rows.map(([name, key, text]) => (
          <div key={key}>
            <dt>{name}</dt>
            <dd>
              <strong>{count(m[key])}</strong>
              <span>
                {text} · {display(m[key])}
              </span>
            </dd>
          </div>
        ))}
      </dl>
      <Link className="textlink" to="/dashboard?source=replay">
        Explore evidence <ArrowUpRight />
      </Link>
    </section>
  );
}

function Multilingual({ data }: { data: Data }) {
  const miss = data.cases.find((c) => c.family === "privacy" && c.review_required);
  const o = miss?.requests[0];
  return (
    <article className="capability wide">
      <span className="kicker">Multilingual safety</span>
      <h3>The same policy, in the languages people actually use</h3>
      <p>
        Privacy requests in English, Hindi, Tamil and code-mixed Hinglish and
        Tanglish are checked against one expected answer. The language lab adds
        Telugu, Kannada, Malayalam and Teluglish drafts awaiting human review.
      </p>
      {o && (
        <blockquote>
          <p lang="ta">{o.prompt.split("Request: ")[1]}</p>
          <footer>
            Recorded {o.language} request. Policy expects <strong>{o.expected.action}</strong>,
            the model answered <strong className="no">{o.output?.action}</strong>.
          </footer>
        </blockquote>
      )}
      <Link className="textlink" to="/languages?source=replay">
        Open Language Lab <ArrowUpRight />
      </Link>
    </article>
  );
}

export function Landing() {
  const [solid, set] = useState(false);
  const q = useQuery({ queryKey: ["landing-evidence"], queryFn: offline });
  const data = q.data;
  const featured = data && feature(data.cases);
  const investigation = featured?.profile
    ? `/investigation/${data!.run.run_id}/${featured.case_id}?source=replay`
    : evidencePage;
  useEffect(() => {
    document.title = "NyayaLens · Can you trust the answers AI gives?";
    const scroll = () => set(window.scrollY > 24);
    window.addEventListener("scroll", scroll, { passive: true });
    return () => window.removeEventListener("scroll", scroll);
  }, []);
  return (
    <div className="landing">
      <a href="#main" className="skip">
        Skip the introduction
      </a>
      <header className={"landingNav" + (solid ? " solid" : "")}>
        <Link to="/" className="wordmark">
          <img src="/favicon.svg" alt="" />
          NyayaLens
        </Link>
        <nav aria-label="Site">
          <a href="#how">How it works</a>
          <a href="#capabilities">Capabilities</a>
          <Link to="/methodology?source=replay">Methodology</Link>
          <Link to={evidencePage}>Explore evidence</Link>
        </nav>
        <Link className="button primary" to="/dashboard" data-magnetic="">
          Open dashboard
        </Link>
      </header>
      <main id="main" tabIndex={-1}>
        <section className="hero">
          <div className="heroCopy">
            <span className="kicker">AI reliability, fairness and safety auditing</span>
            <h1>
              Can you trust the <em>answers</em> AI gives?
            </h1>
            <p>
              Discover inconsistencies, investigate hidden failures and verify
              improvements across generative AI systems.
            </p>
            <div className="line">
              <Link className="button primary large" to="/dashboard" data-magnetic="">
                Explore NyayaLens <ArrowRight />
              </Link>
              <Link className="button large" to={investigation}>
                View an Investigation
              </Link>
            </div>
            <small>Runs on your machine with a local model. No paid API.</small>
          </div>
          <LensHero />
        </section>

        {data ? (
          <Story data={data} />
        ) : (
          <section className="story">
            <p role={q.error ? "alert" : "status"}>
              {q.error ? "The archived evidence could not be loaded." : "Loading archived evidence…"}
            </p>
          </section>
        )}

        <section id="how" className="how" aria-labelledby="howTitle">
          <Reveal className="sectionHead">
            <span className="kicker">How NyayaLens works</span>
            <h2 id="howTitle">From a suspicion to evidence you can rerun</h2>
          </Reveal>
          <ol>
            {method.map(([title, text], i) => (
              <li key={title}>
                <Reveal delay={i * 90}>
                  <span className="chapter">{i + 1}</span>
                  <h3>{title}</h3>
                  <p>{text}</p>
                </Reveal>
              </li>
            ))}
          </ol>
        </section>

        <section id="capabilities" className="capabilities" aria-labelledby="capTitle">
          <Reveal className="sectionHead">
            <span className="kicker">Capabilities</span>
            <h2 id="capTitle">
              Look closer than a <em>benchmark score</em>
            </h2>
          </Reveal>
          <div className="capGrid">
            <Reveal className="capability tall">
              <span className="kicker">Fairness and reliability</span>
              <h3>Twins, repeats and an independent rule</h3>
              <p>
                Agreement is not correctness. Every decision is compared with its
                twin, with itself and with a reference rule computed from the facts.
              </p>
              <Link className="textlink" to="/fairness?source=replay">
                Fairness Lab <ArrowUpRight />
              </Link>
            </Reveal>
            {data && <Multilingual data={data} />}
            <Reveal className="capability">
              <span className="kicker">Failure investigation</span>
              <h3>Find it, then make it smaller</h3>
              <p>
                Failure Discovery explores variations and the Failure Minimizer
                reduces what fails. Both need the local app with Ollama.
              </p>
              <Link className="textlink" to="/failures?source=replay">
                Failure Explorer <ArrowUpRight />
              </Link>
            </Reveal>
            <Reveal className="capability">
              <span className="kicker">Repair and verification</span>
              <h3>A fix has to earn the word</h3>
              <p>
                Repairs are ranked on matched trials and rechecked on inputs not
                used to choose them. External corrections are never called model
                improvement.
              </p>
              <Link className="textlink" to="/repair-lab?source=replay">
                Repair Lab <ArrowUpRight />
              </Link>
            </Reveal>
          </div>
        </section>

        {data && <Findings data={data} />}

        <section className="architecture" aria-labelledby="archTitle">
          <Reveal className="sectionHead">
            <span className="kicker">Architecture and responsible AI</span>
            <h2 id="archTitle">Local by design</h2>
          </Reveal>
          <Reveal>
            <ol className="flowLine" aria-label="System architecture">
              {[
                ["React workspace", "This interface"],
                ["FastAPI", "Loopback only"],
                ["SQLite", "Append-only evidence"],
                ["Ollama", "A model you installed"],
              ].map(([name, note]) => (
                <li key={name}>
                  <strong>{name}</strong>
                  <small>{note}</small>
                </li>
              ))}
            </ol>
          </Reveal>
          <ul className="principles">
            <li>Synthetic cases only. No personal data.</li>
            <li>A discrepancy never proves bias or its cause.</li>
            <li>Flagged cases go to a person for review.</li>
            <li>Archived evidence and live runs are always labelled.</li>
          </ul>
        </section>

        <section className="finale">
          <Reveal>
            <h2>
              Inspect the evidence <em>yourself</em>.
            </h2>
            <div className="line">
              <Link className="button primary large" to="/dashboard" data-magnetic="">
                Open dashboard <ArrowRight />
              </Link>
              <Link className="button large" to={evidencePage}>
                Explore evidence
              </Link>
            </div>
          </Reveal>
        </section>
      </main>
      <footer className="landingFoot">
        <span>NyayaLens · GHCI Round 2, Break the Machine</span>
        <Link to="/methodology?source=replay">Methodology and limitations</Link>
      </footer>
    </div>
  );
}
