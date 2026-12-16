import { useState } from "react";
import { useAppData } from "../lib/appdata.jsx";
import { useDocumentTitle, useLoad } from "../lib/hooks.js";
import { api, isMock } from "../lib/api.js";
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
    <div className="set-row">
      <span className="name">
        <span className="dot" style={{ background: color }} />
        {label}
        <small>{ok === true ? "connected" : ok === false ? "not reachable" : "checking…"}</small>
      </span>
      <span className="val mono" title={detail}>
        {detail}
      </span>
    </div>
  );
}

function Block({ title, sub, children }) {
  return (
    <section className="card set-block">
      <div>
        <h2>{title}</h2>
        {sub ? <p>{sub}</p> : null}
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
  const { data: cache } = useLoad(api.cache, [], { interval: 10000, enabled: !isMock() });
  const attempts = (cache?.hits || 0) + (cache?.misses || 0);
  const models = (config && config.models) || [];
  const slots = [1, 2, 3].map((n) => models.find((m) => Number(m.slot) === n) || null);

  return (
    <div className="page">
      <StatusBanners />
      <header className="topbar">
        <div className="topbar-in">
          <div className="topbar-title">
            <h1 className="h-title">Settings</h1>
            <span className="h-sub">Agent, models and appearance</span>
          </div>
        </div>
      </header>
      <main className="main" style={{ maxWidth: 1040, width: "100%" }}>
        <Block title="Connection" sub="The agent runs on TrueForge in the background. You never need to open it.">
          <Status ok={tfOk} label="TrueForge" detail={`${host(config && config.trueforge_url, "localhost:8790")}${tfMode === "launcher" ? " · via launcher" : ""}`} />
          <Status ok={launcherOk} label="Launcher API" detail={isMock() ? "sample data (?mock=1)" : `${window.location.host}/api`} />
          <p className="footnote" style={{ marginTop: 10 }}>
            The chat talks to TrueForge directly when it can, and through the launcher otherwise. Add <span className="mono">?tf=launcher</span> to the address to force the launcher path.
          </p>
        </Block>

        <Block title="Models, in fallback order" sub="If a model fails or goes quiet, the next one takes over in a fresh session. Sends never repeat.">
          <div style={{ display: "flex", flexDirection: "column" }}>
            {slots.map((m, i) => (
              // name on the first line, the model's full id under it: the id is long, so it gets its own line and an
              // ellipsis (full text on hover) instead of wrapping mid-name
              <div key={i} className="set-row" style={{ justifyContent: "flex-start", gap: 12 }}>
                <span className={`slot${i === 0 ? " first" : ""}`}>{i + 1}</span>
                <span className="grow">
                  <span className="name">
                    {m ? m.label || m.name : `Model ${i + 1}`}
                    {m ? null : <small>not set</small>}
                  </span>
                  <span className="val mono" title={m ? m.name : undefined}>
                    MODEL_{i + 1}
                    {m ? ` = ${m.name}` : ""}
                  </span>
                </span>
                {m ? <Pill tone={i === 0 ? "ok" : "neutral"}>{i === 0 ? "Primary" : "Backup"}</Pill> : null}
              </div>
            ))}
            <p className="muted" style={{ fontSize: 13, margin: "14px 0 0" }}>
              Switch model after no response for <span className="money" style={{ color: "var(--ink)" }}>{config && config.watchdog_seconds ? config.watchdog_seconds : "—"}</span> seconds.
            </p>
            <p className="footnote" style={{ marginTop: 6 }}>
              Read-only here. Change <span className="mono">MODEL_1…3</span> and the watchdog in <span className="mono">.env</span>, then restart the launcher.
            </p>
          </div>
        </Block>

        {cache && (
          <Block title="Answer cache" sub="Since launcher startup. Approvals and filings always stay live.">
            <div className="set-row">
              <span className="name">Storage</span>
              <Pill tone={cache.backend === "redis" ? "ok" : "neutral"}>
                {{ redis: "Redis connected", offline: "Redis unavailable · policies only", local: "Local · policies only", judge: "Judge mode · disabled" }[cache.backend]}
              </Pill>
            </div>
            <div className="set-row">
              <span className="name">Answers reused</span>
              <span className="val mono">{cache.hits || 0} / {attempts} {attempts ? `(${Math.round(100 * (cache.hits || 0) / attempts)}%)` : ""}</span>
            </div>
            <div className="set-row">
              <span className="name">Estimated tokens saved</span>
              <span className="val mono">{(cache.tokens_saved || 0).toLocaleString("en-IN")}</span>
            </div>
            {cache.priced_hits > 0 && (
              <div className="set-row">
                <span className="name">Estimated savings · {cache.priced_hits} priced hits</span>
                <span className="val mono">USD {cache.estimated_usd.toFixed(4)}</span>
              </div>
            )}
            <p className="footnote">Use Ask again or Re-audit live to skip a saved answer. Set JUDGE_MODE=1 and restart for live judging.</p>
          </Block>
        )}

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
