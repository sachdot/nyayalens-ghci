const Benchmark = lazy(() => import("./pages/Benchmark").then((m) => ({ default: m.Benchmark })));
const RepairLab = lazy(() => import("./pages/RepairLab").then((m) => ({ default: m.RepairLab })));
const Reports = lazy(() => import("./pages/Reports").then((m) => ({ default: m.Reports })));

import { SlotSummary } from "./ui/Provenance";
import { Palette, Tour, Scene } from "./ui/Guide";
import { lazy, Suspense, useEffect, useState } from "react";
import {
  Link,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useSearchParams,
} from "react-router-dom";
import { motion, MotionConfig } from "motion/react";
import {
  Search,
  Menu,
  Plus,
  Presentation,
  Maximize,
  X,
  ChevronRight,
  ArrowLeft,
  ArrowRight,
  Database,
} from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { staticDemo, useAudit, useRead, useRuns } from "./api/client";
import { feature, health, origin, short, type Source } from "./api/contracts";
import { Context, Dialog, Empty, Loading, human, repairFocus } from "./ui/shared";
import { groups, Nav } from "./ui/Nav";
import { Cursor } from "./ui/Cursor";
import { Toaster } from "./ui/Feedback";
import { NotFound } from "./ui/NotFound";
const Dashboard = lazy(() => import("./pages/Dashboard").then((m) => ({ default: m.Dashboard })));
const Twins = lazy(() => import("./pages/Evidence").then((m) => ({ default: m.Twins })));
const Investigation = lazy(() => import("./pages/Evidence").then((m) => ({ default: m.Investigation })));
const Failures = lazy(() => import("./pages/Evidence").then((m) => ({ default: m.Failures })));

const Fairness = lazy(() => import("./pages/Labs").then((m) => ({ default: m.Fairness })));
const Mitigation = lazy(() => import("./pages/Labs").then((m) => ({ default: m.Mitigation })));
const Reliability = lazy(() => import("./pages/Labs").then((m) => ({ default: m.Reliability })));
const Arena = lazy(() => import("./pages/Labs").then((m) => ({ default: m.Arena })));
const Languages = lazy(() => import("./pages/LanguageLab").then((m) => ({ default: m.Languages })));
const FailureDiscovery = lazy(() => import("./pages/FailureDiscovery").then((m) => ({ default: m.FailureDiscovery })));
const FailureMinimizer = lazy(() => import("./pages/FailureMinimizer").then((m) => ({ default: m.FailureMinimizer })));
const TestStudio = lazy(() => import("./pages/TestStudio").then((m) => ({ default: m.TestStudio })));
const NewAudit = lazy(() => import("./pages/Workspace").then((m) => ({ default: m.NewAudit })));
const History = lazy(() => import("./pages/Workspace").then((m) => ({ default: m.History })));
const Monitor = lazy(() => import("./pages/Workspace").then((m) => ({ default: m.Monitor })));
const Settings = lazy(() => import("./pages/Workspace").then((m) => ({ default: m.Settings })));
const Methodology = lazy(() => import("./pages/Workspace").then((m) => ({ default: m.Methodology })));


const Landing = lazy(() => import("./pages/Landing").then((m) => ({ default: m.Landing })));

/** The root shows the introduction. A root link that names evidence still opens the workspace. */
export default function App() {
  const { pathname } = useLocation(),
    [params] = useSearchParams();
  const intro =
    pathname === "/" &&
    !["run", "source", "present", "tour"].some((k) => params.has(k));
  return (
    <>
      {intro ? (
        <Suspense fallback={<Loading />}>
          <Landing />
        </Suspense>
      ) : (
        <Workspace />
      )}
      <Cursor />
      <Toaster />
    </>
  );
}

function Workspace() {
  const { pathname } = useLocation(),
    nav = useNavigate(),
    [params] = useSearchParams(),
    query = useQueryClient();
  const [expandFocus, setExpandFocus] = useState(false);
  const [palette, setPalette] = useState(false);
  const [drawer, setDrawer] = useState(false),
    [compact, setCompact] = useState(localStorage.compact === "true"),
    [reduce, setReduce] = useState(localStorage.reduce === "true");
  const [presentStart, setPresentStart] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const retired = params.get("source") === "fixture";
  const src: Source =
    staticDemo || params.get("source") === "replay" ? "replay" : "api";
  const system = useRead("/health", health, true, 20000);
  const history = useRuns(!retired && src === "api"),
    path = pathname.split("/")[1],
    detail = ["monitor", "twins", "investigation"].includes(path);
  const runs = src === "api" ? (history.data ?? []) : [];
  const requested = (detail ? pathname.split("/")[2] : "") || params.get("run");
  const selected =
    runs.find((r) => r.run_id === (requested || localStorage.defaultRun)) ??
    (!requested
      ? (runs.find(
          (r) =>
            r.mode === "real" && r.suite === "pilot" && r.state === "COMPLETED",
        ) ?? runs[0])
      : undefined);
  const audit = useAudit(retired ? undefined : selected, src, !retired),
    data =
      audit.error ||
      (src === "api" && history.error) ||
      (src === "replay" && requested && requested !== audit.data?.run.run_id)
        ? undefined
        : audit.data,
    run = data?.run ?? selected,
    id = run?.run_id ?? "";
  const error = (src === "api" && history.error) || audit.error;
  const group = groups.find(([, links]) =>
    links.some(([k]) => k.split("/")[0] === path),
  );
  const title =
    group?.[1].find(([k]) => k.split("/")[0] === path)?.[1] ??
    (path === "investigation" ? "Investigation" : "Not found");
  const present = params.has("present");
  function url(to: string, rid = id) {
    const next = new URL(to, location.origin);
    if (src !== "api") next.searchParams.set("source", src);
    else if (rid) next.searchParams.set("run", rid);
    return next.pathname + next.search;
  }
  function source(value: Source) {
    nav("/dashboard" + (value === "api" ? "" : "?source=" + value));
  }
  function pick(rid: string) {
    if (rid === "replay" || rid === "api") source(rid);
    else
      nav(
        (detail && path !== "investigation"
          ? "/" + path
          : path === "investigation"
            ? "/twins"
            : pathname) +
          "?run=" +
          rid,
      );
  }
  function preference(key: string, v: boolean) {
    localStorage.setItem(key, String(v));
    if (key === "compact" && path === "investigation") setExpandFocus(!v);
    if (key === "compact") setCompact(v);
    else setReduce(v);
  }
  useEffect(() => {
    if (path !== "investigation") setExpandFocus(false);
    document.title = title + " · NyayaLens";
    window.scrollTo(0, 0);
    document.querySelector("main")?.focus({ preventScroll: true });
  }, [pathname, title]);
  const chosen = feature(data?.cases ?? []),
    twin =
      chosen?.family === "hiring"
        ? chosen
        : data?.cases.find((c) => c.family === "hiring"),
    badLang = data?.cases.find(
      (c) => c.family === "privacy" && c.review_required,
    )?.requests[0]?.language;
  const sequence = [
    "/dashboard",
    "/failures",
    twin ? "/twins/" + id + "/" + twin.case_id : "/twins",
    twin
      ? "/investigation/" + id + "/" + twin.case_id + "?step=4"
      : "/reliability",
    "/languages" + (badLang ? "?language=" + encodeURIComponent(badLang) : ""),
    "/mitigation",
    "/mitigation?utility=1",
    "/reports",
  ];
  const index = Math.max(
    0,
    Math.min(sequence.length - 1, Number(params.get("present")) || 0),
  );
  const slide = (i: number) => {
    const next = url(sequence[i]);
    nav(next + (next.includes("?") ? "&" : "?") + "present=" + i);
  };
  useEffect(() => {
    if (present && presentStart == null) setPresentStart(Date.now());
    if (!present) {
      setPresentStart(null);
      setElapsed(0);
    }
    if (present) window.scrollTo(0, 0);
  }, [index, present, presentStart]);
  useEffect(() => {
    if (!present || presentStart == null) return;
    const id = setInterval(() => setElapsed((e) => e + 1), 1000);
    return () => clearInterval(id);
  }, [present, presentStart]);
  const exit = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    const next = new URLSearchParams(params);
    next.delete("present");
    nav(pathname + "?" + next);
  };
  const tourStep = params.has("tour")
    ? Math.min(8, Math.max(0, parseInt(params.get("tour")!) || 0))
    : -1;
  function move(n: number) {
    if (n < 0) {
      const next = new URLSearchParams(params);
      next.delete("tour");
      nav(pathname + "?" + next, { replace: true });
      return;
    }
    const page = url(sequence[[0, 0, 0, 0, 2, 3, 4, 5, 7][n]]);
    nav(page + (page.includes("?") ? "&" : "?") + "tour=" + n, {
      replace: n > 0,
    });
  }
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (
        document.querySelector("dialog[open]") ||
        (e.target as HTMLElement)?.closest?.(
          "input,textarea,select,[contenteditable]",
        )
      )
        return;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k" && !present) {
        e.preventDefault();
        setPalette(true);
        return;
      }
      if (e.key === "Escape" && tourStep >= 0) move(-1);
      if (!present || e.altKey || e.ctrlKey || e.metaKey) return;
      if (e.key === "Escape") exit();
      if (e.key === "ArrowLeft" && index > 0) slide(index - 1);
      if (e.key === "ArrowRight" && index < sequence.length - 1)
        slide(index + 1);
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  const badge = run && (
    <span className={"tag " + (run.mode === "simulation" ? "amber" : "blue")}>
      <Database />
      {origin(run, src)}
    </span>
  );
  const pages = {
    dashboard: Dashboard,
    monitor: Monitor,
    "monitor/:runId": Monitor,
    twins: Twins,
    "twins/:runId/:caseId": Twins,
    "investigation/:runId/:caseId": Investigation,
    failures: Failures,
    fairness: Fairness,
    languages: Languages,
    reliability: Reliability,
    mitigation: Mitigation,
    "repair-lab": RepairLab,
    comparison: Arena,
    reports: Reports,
  };
  const absent = error ? (
    <Empty error title="Evidence unavailable">
      <p>
        {error.message}{" "}
        {src === "api"
          ? "Check the local API or explicitly open a saved source."
          : "The saved pilot could not be loaded."}
      </p>
      <div className="line">
        <button onClick={() => query.invalidateQueries()}>Retry</button>
        {src === "api" && (
          <button className="primary" onClick={() => source("replay")}>
            Open offline replay
          </button>
        )}
      </div>
    </Empty>
  ) : audit.isFetching || history.isFetching ? (
    <Loading />
  ) : (
    <Empty title={requested ? "Audit not found" : "No audit selected"}>
      <Link to="/history">Browse audit history</Link>
      <button onClick={() => source("replay")}>Open offline replay</button>
    </Empty>
  );
  return (
    <Context.Provider
      value={{
        data,
        runs: src === "api" ? runs : run ? [run] : [],
        src,
        id,
        url,
        health: system.isError ? undefined : system.data,
        compact: compact || (path === "investigation" && !expandFocus),
        reduce,
        tour: () => move(0),
        preference,
        pick,
        source,
      }}
    >
      <MotionConfig reducedMotion={reduce ? "always" : "user"}>
        <div
          className={
            "shell" +
            ((compact || (path === "investigation" && !expandFocus)) && !present
              ? " compact"
              : "") +
            (present ? " presenting" : "") +
            (reduce ? " reduced" : "")
          }
        >
          <a href="#main" className="skip">
            Skip to content
          </a>
          {!present && <Nav />}
          <div
            className="workspace"
            data-scene={present ? index + 1 : undefined}
          >
            <header>
              {present ? (
                <>
                  <img src="/favicon.svg" width="34" alt="NyayaLens" />
                  <strong>{run?.model}</strong>
                  <code>{short(id)}</code>
                  {badge}
                  <div className="grow" />
                  <button
                    title="Previous scene (←)"
                    aria-label="Previous slide"
                    disabled={!index}
                    onClick={() => slide(index - 1)}
                  >
                    <ArrowLeft />
                  </button>
                  {index + 1} / {sequence.length}
                  <div className="sceneDots" role="group" aria-label="Chapters">
                    {sequence.map((_, i) => (
                      <button
                        key={i}
                        aria-label={"Go to chapter " + (i + 1)}
                        aria-current={i === index ? "step" : undefined}
                        onClick={() => slide(i)}
                      />
                    ))}
                  </div>
                  {presentStart && (
                    <span className="presentTimer" aria-live="off">
                      {String(Math.floor(elapsed / 60)).padStart(2, "0")}
                      :
                      {String(elapsed % 60).padStart(2, "0")}
                    </span>
                  )}
                  <button
                    title="Restart presentation"
                    aria-label="Restart presentation"
                    onClick={() => {
                      setPresentStart(Date.now());
                      slide(0);
                    }}
                  >
                    ↺
                  </button>
                  <button
                    title="Next scene (→)"
                    aria-label="Next slide"
                    disabled={index === sequence.length - 1}
                    onClick={() => slide(index + 1)}
                  >
                    <ArrowRight />
                  </button>
                  {document.fullscreenEnabled && (
                    <button
                      title="Toggle fullscreen"
                      aria-label="Toggle fullscreen"
                      onClick={() =>
                        document.fullscreenElement
                          ? document.exitFullscreen()
                          : document.documentElement.requestFullscreen()
                      }
                    >
                      <Maximize />
                    </button>
                  )}
                  <button onClick={exit}>
                    <X />
                    Exit
                  </button>
                </>
              ) : (
                <>
                  <button
                    className="mobile quiet"
                    aria-label="Open navigation"
                    onClick={() => setDrawer(true)}
                  >
                    <Menu />
                  </button>
                  <div className="crumb grow">
                    <span>{group?.[0] ?? "Workspace"}</span>
                    <ChevronRight />
                    <strong>{title}</strong>
                  </div>
                  <span className="connection">
                    <i
                      className={
                        system.isError ? "off" : system.data ? "on" : ""
                      }
                    />
                    {staticDemo
                      ? "Read-only archive"
                      : system.isError
                        ? "API offline"
                        : system.data
                          ? "API connected"
                          : "Connecting"}
                  </span>
                  <select
                    title={id}
                    aria-label="Selected audit"
                    className="auditSelect"
                    value={src === "api" ? id : src}
                    onChange={(e) => pick(e.target.value)}
                  >
                    {!staticDemo && src !== "api" && (
                      <option value="api">Return to API</option>
                    )}
                    {src === "api" && !id && (
                      <option value="">Select audit</option>
                    )}
                    {runs.map((r) => (
                      <option key={r.run_id} value={r.run_id}>
                        {human(r.name || r.suite)} · {short(r.run_id)}
                        {r.mode === "simulation" ? " · Simulation" : ""}
                      </option>
                    ))}
                    <option value="replay">Offline replay · Pilot</option>
                  </select>
                  <button
                    className="quiet command"
                    title="Search pages and cases (Ctrl + K)"
                    aria-label="Command palette"
                    onClick={() => setPalette(true)}
                  >
                    <Search />
                    <kbd>Ctrl K</kbd>
                  </button>
                  {data && (
                    <button
                      className="presentBtn"
                      aria-label="Presentation mode"
                      title="Presentation mode"
                      onClick={() => slide(0)}
                    >
                      <Presentation />
                    </button>
                  )}
                  <Link
                    aria-label="New Audit"
                    className="button primary"
                    to={url("/audits/new")}
                  >
                    <Plus />
                    <span>New Audit</span>
                  </Link>
                </>
              )}
            </header>
            {present && (
              <div
                className="sceneBar"
                aria-hidden="true"
                style={{ transform: `scaleX(${(index + 1) / sequence.length})` }}
              />
            )}
            {drawer && (
              <Dialog title="NyayaLens" close={() => setDrawer(false)} drawer>
                <Nav mobile close={() => setDrawer(false)} />
              </Dialog>
            )}
            {data &&
              !["dashboard", "failure-discovery", "failure-minimizer"].includes(path) &&
              !(path === "repair-lab" && repairFocus(params)) &&
              !present && (
              <div className="strip">
                <SlotSummary />
              </div>
            )}
            {palette && (
              <Palette
                close={() => setPalette(false)}
                present={() => slide(0)}
              />
            )}
            {data && tourStep >= 0 && !present && (
              <Tour step={tourStep} move={move} />
            )}
            <main id="main" tabIndex={-1}>
              <motion.div
                className="stack"
                key={path === "audits" ? pathname : pathname + id}
                initial={{ opacity: 0.35, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: reduce ? 0 : 0.36, ease: [0.22, 0.8, 0.24, 1] }}
              >
                {present && <Scene index={index} />}
                <Suspense fallback={<Loading />}>
                <Routes>
                  <Route
                    path="/"
                    element={<Navigate replace to={"/dashboard?" + params} />}
                  />
                  {Object.entries(pages).map(([key, Page]) => (
                    <Route
                      key={key}
                      path={key}
                      element={
                        retired ? (
                          <Empty title="Test data unavailable">
                            <button onClick={() => source("replay")}>
                              Open offline replay
                            </button>
                          </Empty>
                        ) : data || key === "repair-lab" ? (
                          <Page />
                        ) : (
                          absent
                        )
                      }
                    />
                  ))}
                  <Route path="audits/new" element={<NewAudit />} />
                  <Route
                    path="history"
                    element={
                      error ? (
                        absent
                      ) : history.isLoading || audit.isLoading ? (
                        <Loading />
                      ) : (
                        <History />
                      )
                    }
                  />
                  <Route path="benchmark" element={<Benchmark />} />
                  <Route path="test-studio" element={<TestStudio />} />
                  <Route path="failure-discovery" element={<FailureDiscovery />} />
                  <Route path="failure-minimizer" element={<FailureMinimizer />} />
                  <Route path="methodology" element={<Methodology />} />
                  <Route path="settings" element={<Settings />} />
                  <Route
                    path="*"
                    element={<NotFound />}
                  />
                </Routes>
                </Suspense>
              </motion.div>
            </main>
          </div>
        </div>
      </MotionConfig>
    </Context.Provider>
  );
}
