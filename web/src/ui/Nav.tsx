import { staticDemo } from "../api/client";
import { useState, useEffect, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { motion } from "motion/react";
import {
  ChevronDown,
  LayoutDashboard,
  SquarePlus,
  Activity,
  History,
  UsersRound,
  ScanSearch,
  Radar,
  Shrink,
  Scale,
  Languages,
  ShieldCheck,
  Wrench,
  Columns2,
  Files,
  BookOpen,
  FlaskConical,
  Settings,
  PanelLeftClose,
  PanelLeftOpen,
  Cpu,
  type LucideIcon,
} from "lucide-react";
import { useWorkspace } from "./shared";
export const groups: [string, [string, string, LucideIcon][]][] = [
  [
    "Workspace",
    [
      ["dashboard", "Overview", LayoutDashboard],
      ["audits/new", "New Audit", SquarePlus],
      ["monitor", "Live Monitor", Activity],
      ["history", "Audit History", History],
    ],
  ],
  [
    "Investigate",
    [
      ["twins", "Twin Explorer", UsersRound],
      ["failures", "Failure Explorer", ScanSearch],
      ["failure-discovery", "Failure Discovery", Radar],
      ["failure-minimizer", "Failure Minimizer", Shrink],
      ["fairness", "Fairness Lab", Scale],
      ["languages", "Language Lab", Languages],
      ["reliability", "Reliability Lab", ShieldCheck],
    ],
  ],
  [
    "Improve",
    [
      ["repair-lab", "Repair Lab", Wrench],
      ["mitigation", "Mitigation Lab", ShieldCheck],
      ["comparison", "Model Arena", Columns2],
      ["test-studio", "Test Studio", FlaskConical],
    ],
  ],
  [
    "Evidence",
    [
      ["benchmark", "Expanded Benchmark", FlaskConical],
      ["reports", "Reports", Files],
      ["methodology", "Methodology", BookOpen],
    ],
  ],
  ["System", [["settings", "Settings", Settings]]],
];
export function Nav({
  mobile = false,
  close,
}: {
  mobile?: boolean;
  close?: () => void;
}) {
  const [tooltip, setTooltip] = useState<{ name: string; y: number }>();
  function show(el: HTMLElement, title: string) {
    if (!mobile && el.closest("aside")!.clientWidth < 100)
      setTooltip({ name: title, y: el.getBoundingClientRect().top });
  }
  const { url, compact, preference, health } = useWorkspace();
  const { pathname } = useLocation();
  return (
    <aside>
      {!mobile && (
        <div className="brand">
          <Link to="/" aria-label="NyayaLens home">
            <img src="/favicon.svg" alt="" />
            <b>NyayaLens</b>
          </Link>
          <button
            className="quiet"
            aria-label={compact ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => preference("compact", !compact)}
          >
            {compact ? <PanelLeftOpen /> : <PanelLeftClose />}
          </button>
        </div>
      )}
      <nav aria-label="Main navigation" onScroll={() => setTooltip(undefined)}>
        {groups.map(([group, links]) => (
          <Group
            key={group}
            name={group}
            active={links.some(
              ([k]) =>
                pathname.startsWith("/" + k) ||
                (k === "twins" && pathname.startsWith("/investigation")),
            )}
          >
            {links.map(([path, title, Icon]) => (
              <NavLink
                key={path}
                to={url("/" + path)}
                onClick={close}
                onFocus={(e) => show(e.currentTarget, title)}
                onBlur={() => setTooltip(undefined)}
                onMouseEnter={(e) => show(e.currentTarget, title)}
                onMouseLeave={() => setTooltip(undefined)}
                aria-label={title}
                className={({ isActive }) =>
                  isActive ||
                  (path === "twins" && pathname.startsWith("/investigation"))
                    ? "active"
                    : ""
                }
              >
                {(pathname === "/" + path ||
                  pathname.startsWith("/" + path + "/") ||
                  (path === "twins" && pathname.startsWith("/investigation"))) && (
                  <motion.i
                    className="navIndicator"
                    layoutId={mobile ? "navDrawer" : "navRail"}
                    transition={{ type: "spring", stiffness: 420, damping: 38 }}
                    aria-hidden="true"
                  />
                )}
                <Icon />
                <span>{title}</span>
              </NavLink>
            ))}
          </Group>
        ))}
      </nav>
      {tooltip && (
        <div role="tooltip" className="sideTip" style={{ top: tooltip.y }}>
          {tooltip.name}
        </div>
      )}
      <div
        className="system"
        title={
          staticDemo
            ? "Evidence archive"
            : health?.ollama
              ? "Ollama online"
              : "Ollama unavailable"
        }
      >
        <Cpu />
        <div>
          <strong>
            {staticDemo
              ? "Evidence archive"
              : health?.ollama
                ? "Ollama online"
                : "Ollama unavailable"}
          </strong>
          <small>
            {staticDemo
              ? "Saved pilot"
              : health
                ? "API v" + health.version
                : "API disconnected"}{" "}
            · {health?.worker === "running" ? "Local execution" : "Read only"}
          </small>
        </div>
      </div>
    </aside>
  );
}

function Group({
  name,
  active,
  children,
}: {
  name: string;
  active: boolean;
  children: ReactNode;
}) {
  const key = "nav." + name;
  const [fold, set] = useState(!active && localStorage[key] === "true");
  const { pathname } = useLocation();
  useEffect(() => {
    if (active) set(false);
  }, [active, pathname]);
  return (
    <div className={fold ? "folded" : ""}>
      <button
        className="eyebrow navSection"
        aria-expanded={!fold}
        onClick={() => {
          localStorage[key] = String(!fold);
          set(!fold);
        }}
      >
        {name}
        <ChevronDown />
      </button>
      {children}
    </div>
  );
}
