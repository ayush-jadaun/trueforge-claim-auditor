import { useEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { Icon, LogoMark } from "./Icons.jsx";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { sessionLabel } from "../lib/format.js";

const MAIN = [
  { id: "assistant", label: "Assistant", to: "/", icon: "chat", match: (p) => p === "/" || p.startsWith("/chat") || p.startsWith("/session") },
  { id: "overview", label: "Overview", to: "/overview", icon: "home" },
  { id: "claims", label: "Claims", to: "/board", icon: "board", match: (p) => p.startsWith("/board") || p.startsWith("/claims") },
  { id: "approvals", label: "Approvals", to: "/approvals", icon: "approve" },
];
const MANAGE = [
  { id: "policies", label: "Policies", to: "/policy/basic", icon: "shield", match: (p) => p.startsWith("/policy") },
  { id: "escalations", label: "Escalations", to: "/escalations", icon: "esc" },
  { id: "batch", label: "Batch inbox", to: "/batch", icon: "batch" },
];

function NavItem({ item, path, badge }) {
  const on = item.match ? item.match(path) : path.startsWith(item.to);
  return (
    <Link to={item.to} className="sb-item" aria-current={on ? "page" : undefined} title={item.label}>
      <span className="sb-ico">
        <Icon name={item.icon} size={17} width={1.8} />
      </span>
      <span className="grow sb-hide">{item.label}</span>
      {badge ? <span className="sb-badge sb-hide">{badge}</span> : null}
    </Link>
  );
}

export default function Sidebar() {
  const { approvals, sessions, launcherOk } = useAppData();
  const rows = useClaimRows();
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("bimaaudit.sb") === "1");
  const [searching, setSearching] = useState(false);
  const [q, setQ] = useState("");
  const inputRef = useRef(null);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        navigate("/");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);

  useEffect(() => {
    if (searching && inputRef.current) inputRef.current.focus();
  }, [searching]);

  const results = useMemo(() => {
    const s = q.trim().toLowerCase();
    if (!s) return [];
    return rows.filter((r) => [r.case_id, r.claim_id, r.policy_name, r.status_label].some((v) => String(v || "").toLowerCase().includes(s))).slice(0, 6);
  }, [q, rows]);

  const newCount = rows.filter((r) => r.stage === "new").length;
  const toggle = () => {
    const c = !collapsed;
    setCollapsed(c);
    localStorage.setItem("bimaaudit.sb", c ? "1" : "0");
  };
  const currentSession = new URLSearchParams(search).get("s") || (pathname.startsWith("/session/") ? pathname.split("/")[2] : null);

  return (
    <aside className={`sb${collapsed ? " collapsed" : ""}`} aria-label="App sidebar">
      <div className="sb-top">
        <Link to="/welcome" className="sb-brand sb-hide" aria-label="BimaAudit home">
          <LogoMark size={22} />
          <span>BimaAudit</span>
        </Link>
        <button className="sb-icon-btn" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!collapsed} onClick={toggle}>
          <Icon name="panel" size={16} width={1.8} />
        </button>
      </div>

      <div className="sb-group">
        <Link to="/" className="sb-item sb-new" title="New chat">
          <span className="sb-plus">
            <Icon name="plus" size={13} width={2.6} />
          </span>
          <span className="grow sb-hide">New chat</span>
          <span className="sb-kbd sb-hide">Ctrl K</span>
        </Link>
        {searching && !collapsed ? (
          <>
            <label className="sb-search">
              <Icon name="search" size={15} stroke="var(--icon)" />
              <span className="sr">Search claims</span>
              <input ref={inputRef} value={q} placeholder="Search claims" onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Escape" && (setSearching(false), setQ(""))} onBlur={() => !q && setSearching(false)} />
            </label>
            {q ? (
              <div className="sb-results">
                {results.length ? (
                  results.map((r) => (
                    <Link key={r.case_id} to={`/claims/${r.case_id}`} className="sb-item" onClick={() => (setQ(""), setSearching(false))} style={{ height: 30, fontSize: 13 }}>
                      <span className="grow ellipsis">{r.claim_id || r.case_id}</span>
                    </Link>
                  ))
                ) : (
                  <span className="sb-title" style={{ textTransform: "none", letterSpacing: 0, fontWeight: 500 }}>No claim matches “{q}”</span>
                )}
              </div>
            ) : null}
          </>
        ) : (
          <button className="sb-item" onClick={() => (collapsed ? navigate("/claims") : setSearching(true))} title="Search">
            <span className="sb-ico">
              <Icon name="search" size={17} width={1.8} />
            </span>
            <span className="sb-hide">Search</span>
          </button>
        )}
      </div>

      <nav aria-label="App" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div className="sb-group">
          {MAIN.map((it) => (
            <NavItem key={it.id} item={it} path={pathname} badge={it.id === "approvals" && approvals.length ? approvals.length : null} />
          ))}
        </div>
        <div className="sb-group">
          <span className="sb-title sb-hide">Manage</span>
          {MANAGE.map((it) => (
            <NavItem key={it.id} item={it} path={pathname} badge={it.id === "batch" && newCount ? newCount : null} />
          ))}
        </div>
      </nav>

      <div className="sb-recent sb-hide">
        <span className="sb-title">Recent</span>
        {sessions.length ? (
          sessions.slice(0, 8).map((s) => {
            const md = s.metadata || {};
            const to = md.run_id ? `/chat/${md.run_id}?s=${encodeURIComponent(s.id)}${md.case_id ? `&case=${encodeURIComponent(md.case_id)}` : ""}${md.policy_id ? `&policy=${encodeURIComponent(md.policy_id)}` : ""}` : `/session/${encodeURIComponent(s.id)}`;
            return (
              <Link key={s.id} to={to} className={currentSession === s.id ? "on" : ""} title={s.title || s.id}>
                <span className="dot" style={{ width: 6, height: 6, background: s.status === "paused" ? "var(--warn-dot)" : "transparent" }} />
                <span className="ellipsis">{sessionLabel(s.title, md.case_id)}</span>
              </Link>
            );
          })
        ) : (
          <span style={{ fontSize: 12, color: "var(--muted)", padding: "0 8px" }}>No chats yet</span>
        )}
      </div>

      <div className="sb-foot">
        <span className="avatar sb-hide" aria-hidden="true">
          You
        </span>
        <div className="grow sb-hide" style={{ display: "flex", flexDirection: "column" }}>
          <span style={{ fontSize: 13, fontWeight: 600 }}>Policyholder</span>
          <span style={{ fontSize: 11.5, color: "var(--muted)", display: "flex", alignItems: "center", gap: 5 }}>
            <span className="dot" style={{ width: 6, height: 6, background: launcherOk === false ? "var(--cut)" : "var(--teal)" }} />
            {launcherOk === false ? "Assistant offline" : "Assistant online"}
          </span>
        </div>
        <NavLink to="/settings" className="sb-gear" aria-label="Settings" aria-current={pathname.startsWith("/settings") ? "page" : undefined}>
          <Icon name="sliders" size={17} width={1.8} />
        </NavLink>
      </div>
    </aside>
  );
}
