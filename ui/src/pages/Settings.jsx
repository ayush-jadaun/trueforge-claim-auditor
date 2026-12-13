import { useState } from "react";
import { useAppData } from "../lib/appdata.jsx";
import { useDocumentTitle } from "../lib/hooks.js";
import { isMock } from "../lib/api.js";
import { Pill } from "../components/ui.jsx";
import { StatusBanners } from "../App.jsx";

const THEMES = [
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
  { id: "system", label: "Match system" },
];

export function applyTheme(t) {
  try {
    localStorage.setItem("bimaaudit.theme", t);
  } catch {
    /* private mode */
  }
  const dark = t === "dark" || (t === "system" && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

function host(url, fallback) {
  try {
    return new URL(url).host;
  } catch {
    return fallback;
  }
}

function Status({ ok, label, detail }) {
  const color = ok === true ? "var(--teal)" : ok === false ? "var(--cut)" : "var(--muted-2)";
  return (
    <div className="row" style={{ justifyContent: "space-between", padding: "12px 0", borderBottom: "1px solid var(--line)", gap: 12, flexWrap: "wrap" }}>
      <span className="row" style={{ gap: 10, fontWeight: 600, fontSize: 14 }}>
        <span className="dot" style={{ background: color }} />
        {label}
        <span className="muted" style={{ fontWeight: 400, fontSize: 13 }}>
          {ok === true ? "connected" : ok === false ? "not reachable" : "checking…"}
        </span>
      </span>
      <span className="mono muted" style={{ fontSize: 13 }}>{detail}</span>
    </div>
  );
}

function Block({ title, sub, children }) {
  return (
    <section className="card" style={{ padding: 24, display: "grid", gridTemplateColumns: "minmax(200px, 1fr) minmax(0, 2fr)", gap: 24 }}>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <h2>{title}</h2>
        {sub ? <p className="muted" style={{ margin: 0, fontSize: 13, lineHeight: 1.5 }}>{sub}</p> : null}
      </div>
      <div style={{ minWidth: 0 }}>{children}</div>
    </section>
  );
}

export default function Settings() {
  useDocumentTitle("Settings");
  const { launcherOk, tfOk, tfMode, config } = useAppData();
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem("bimaaudit.theme") || "system";
    } catch {
      return "system";
    }
  });
  const models = (config && config.models) || [];
  const slots = [1, 2, 3].map((n) => models.find((m) => Number(m.slot) === n) || null);

  return (
    <div className="page">
      <StatusBanners />
      <header className="topbar">
        <div className="topbar-in">
          <div style={{ display: "flex", flexDirection: "column" }}>
            <h1 className="h-title">Settings</h1>
            <span className="h-sub">Agent, models and appearance</span>
          </div>
        </div>
      </header>
      <main className="main" style={{ maxWidth: 1000, width: "100%" }}>
        <Block title="Connection" sub="The agent runs on TrueForge in the background. You never need to open it.">
          <Status ok={tfOk} label="TrueForge" detail={`${host(config && config.trueforge_url, "localhost:8790")}${tfMode === "launcher" ? " · via launcher" : ""}`} />
          <Status ok={launcherOk} label="Launcher API" detail={isMock() ? "sample data (?mock=1)" : "127.0.0.1:8765"} />
          <p className="footnote" style={{ marginTop: 10 }}>
            The chat talks to TrueForge directly when it can, and through the launcher otherwise. Add <span className="mono">?tf=launcher</span> to the address to force the launcher path.
          </p>
        </Block>

        <Block title="Models, in fallback order" sub="If a model fails or goes quiet, the next one takes over in a fresh session. Sends never repeat.">
          <div style={{ display: "flex", flexDirection: "column" }}>
            {slots.map((m, i) => (
              <div key={i} className="row" style={{ gap: 12, padding: "12px 0", borderBottom: "1px solid var(--line)" }}>
                <span className={`slot${i === 0 ? " first" : ""}`}>{i + 1}</span>
                <span className="grow" style={{ fontSize: 14 }}>
                  <b style={{ fontWeight: 600 }}>MODEL_{i + 1}</b>{" "}
                  {m ? (
                    <>
                      <span className="mono muted" style={{ fontSize: 13 }}>{m.name}</span>
                      {m.label ? <span className="muted"> · {m.label}</span> : null}
                    </>
                  ) : (
                    <span className="muted">not set</span>
                  )}
                </span>
                {m ? <Pill tone={i === 0 ? "ok" : "neutral"}>{i === 0 ? "Primary" : "Backup"}</Pill> : null}
              </div>
            ))}
            <p className="muted" style={{ fontSize: 13, margin: "12px 0 0" }}>
              Switch model after no response for <span className="mono" style={{ color: "var(--ink)" }}>{config && config.watchdog_seconds ? config.watchdog_seconds : "—"}</span> seconds.
            </p>
            <p className="footnote" style={{ marginTop: 6 }}>
              Read-only here. Change <span className="mono">MODEL_1…3</span> and the watchdog in <span className="mono">.env</span>, then restart the launcher.
            </p>
          </div>
        </Block>

        <Block title="Appearance">
          <div role="radiogroup" aria-label="Theme" style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 140px))", gap: 12 }}>
            {THEMES.map((t) => (
              <button
                key={t.id}
                className="theme-opt"
                aria-pressed={theme === t.id}
                role="radio"
                aria-checked={theme === t.id}
                onClick={() => {
                  setTheme(t.id);
                  applyTheme(t.id);
                }}
              >
                <span className="pv" style={{ background: t.id === "dark" ? "#0F1F1C" : t.id === "light" ? "#F7F8F5" : "linear-gradient(90deg, #F7F8F5 50%, #0F1F1C 50%)", border: "1px solid var(--line-2)" }}>
                  {t.id !== "system" ? (
                    <>
                      <span style={{ width: 18, borderRadius: 4, background: t.id === "dark" ? "#173A35" : "#E5EFEB" }} />
                      <span style={{ flex: 1, borderRadius: 4, background: t.id === "dark" ? "#1B2B27" : "#fff" }} />
                    </>
                  ) : null}
                </span>
                {t.label}
              </button>
            ))}
          </div>
        </Block>
      </main>
    </div>
  );
}
