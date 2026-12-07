import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { usePersistedNumber } from "../lib/usePersistedNumber";
import { Icon, type IconName } from "./Icon";
import { Splitter } from "./Splitter";

const RAIL_DEFAULT = 232;
const RAIL_MIN = 200;
const RAIL_MAX = 320;
const COLLAPSE_KEY = "aerosage.rail.collapsed";

const NAV: { to: string; label: string; key: string; icon: IconName }[] = [
  { to: "/", label: "Research", key: "R", icon: "research" },
  { to: "/compare", label: "Compare", key: "C", icon: "compare" },
  { to: "/repository", label: "Repository", key: "K", icon: "repository" },
  { to: "/documents", label: "Documents", key: "D", icon: "documents" },
  { to: "/history", label: "History", key: "H", icon: "history" },
  { to: "/settings", label: "Settings", key: "S", icon: "settings" },
];

function SystemStrip() {
  const [health, setHealth] = useState<{ ok: boolean; ingestion: Record<string, number>; backlog: number } | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () =>
      Promise.all([api.health(), api.ingestion()])
        .then(([h, i]) => alive && setHealth({ ok: h.database === "ok", ingestion: i.ingestion, backlog: i.embedding_backlog ?? 0 }))
        .catch(() => alive && setHealth({ ok: false, ingestion: {}, backlog: 0 }));
    load();
    const t = setInterval(load, 15000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  const ing = health?.ingestion ?? {};
  return (
    <div className="strip mono" aria-label="System status">
      <span className={`chip ${health?.ok ? "ok" : health === null ? "" : "fail"}`}>
        <i className="dot" />{health === null ? "Connecting" : health.ok ? "API online" : "API offline"}
      </span>
      <span className="chip">Ready <b>{ing.ready ?? 0}</b></span>
      <span className={`chip ${(ing.queued ?? 0) + (ing.processing ?? 0) > 0 ? "busy" : ""}`}>
        Processing <b>{(ing.queued ?? 0) + (ing.processing ?? 0)}</b>
      </span>
      {(ing.failed ?? 0) > 0 && <span className="chip fail">Failed <b>{ing.failed}</b></span>}
      {(health?.backlog ?? 0) > 0 && (
        <span className="chip busy" title="Searchable now with the backup model; primary embeddings are added when the provider's quota allows">
          Index catching up <b>{health!.backlog}</b>
        </span>
      )}
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { email, signOut } = useAuth();
  const [railWidth, setRailWidth] = usePersistedNumber("aerosage.rail.width", RAIL_DEFAULT, RAIL_MIN, RAIL_MAX);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === "1");

  function toggleRail() {
    setCollapsed((c) => {
      localStorage.setItem(COLLAPSE_KEY, c ? "0" : "1");
      return !c;
    });
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
        e.preventDefault();
        toggleRail();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div
      className={`shell${collapsed ? " rail-collapsed" : ""}`}
      style={{ "--rail-width": `${railWidth}px` } as CSSProperties}
    >
      <a href="#main" className="skip-link">Skip to content</a>
      <nav className="rail" aria-label="Primary">
        <div className="brand">
          <img src="/mark.svg" alt="" width={30} height={30} />
          <span className="display wordmark">AERO<b>SAGE</b></span>
          <button
            type="button"
            className="btn btn-ghost btn-icon rail-toggle"
            onClick={toggleRail}
            aria-expanded={!collapsed}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={`${collapsed ? "Expand" : "Collapse"} sidebar (Ctrl+B)`}
          >
            <Icon name="sidebar" />
          </button>
        </div>
        <ul>
          {NAV.map((n) => (
            <li key={n.to}>
              <NavLink to={n.to} end={n.to === "/"} title={collapsed ? n.label : undefined} className={({ isActive }) => (isActive ? "active" : undefined)}>
                <Icon name={n.icon} />
                <span className="nav-label">{n.label}</span>
                <kbd className="mono key" title={`Alt+${n.key}`}>{n.key}</kbd>
              </NavLink>
            </li>
          ))}
        </ul>
        <div className="rail-foot">
          <div className="user" title={email ?? ""}>
            <span className="avatar" aria-hidden="true">{(email ?? "?").slice(0, 1).toUpperCase()}</span>
            <span className="mono email">{email}</span>
          </div>
          <button className="btn btn-ghost btn-sm" onClick={signOut}>Sign out</button>
        </div>
      </nav>
      {collapsed ? <div className="rail-edge" aria-hidden="true" /> : (
        <Splitter
          label="Resize sidebar"
          value={railWidth}
          min={RAIL_MIN}
          max={RAIL_MAX}
          step={8}
          fromPointer={(x) => x}
          onChange={setRailWidth}
          onReset={() => setRailWidth(RAIL_DEFAULT)}
        />
      )}
      <div className="frame">
        <SystemStrip />
        <main id="main" className="main">{children}</main>
      </div>
    </div>
  );
}
