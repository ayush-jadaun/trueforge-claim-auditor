import { useState } from "react";
import { Link } from "react-router-dom";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { useDocumentTitle, useLoad } from "../lib/hooks.js";
import { api } from "../lib/api.js";
import { ago, cronText, inr, plural, secs, shortDate } from "../lib/format.js";
import { VERDICT } from "../lib/labels.js";
import { isEstimate } from "../lib/runs.js";
import { tf } from "../tf/index.js";
import { Icon } from "../components/Icons.jsx";
import { Empty, ErrorNote, Pill, Skeleton } from "../components/ui.jsx";
import { StatusBanners } from "../App.jsx";

const INBOX = "claim-inbox-watcher";

export default function Batch() {
  useDocumentTitle("Batch inbox");
  const { approvals, claims, cases, launcherOk, reloadClaims } = useAppData();
  const rows = useClaimRows();
  const sch = useLoad(() => tf.listSchedules(), [], { interval: 30000 });
  const runs = useLoad(() => tf.listScheduleRuns(INBOX, { limit: 5 }), [], { interval: 15000 });
  const pf = useLoad(() => api.portfolio(), [], { interval: 30000 });
  const fan = useLoad(() => api.fanout(), []);
  const [busy, setBusy] = useState(false);
  const [started, setStarted] = useState(null);
  const [error, setError] = useState(null);
  const s = (sch.data || []).find((x) => x.name === INBOX);
  const last = (runs.data || [])[0];
  const loaded = Array.isArray(claims) || cases.length > 0;
  const fresh = rows.filter((r) => !r.audited && !isEstimate(r));
  const byId = Object.fromEntries(rows.map((r) => [r.case_id, r]));
  const byCase = {};
  for (const a of approvals) if (a.case_id && !byCase[a.case_id]) byCase[a.case_id] = a;

  async function runAll() {
    setBusy(true);
    setError(null);
    try {
      const r = await tf.runSchedule(INBOX);
      setStarted(r);
      runs.reload();
      reloadClaims();
      pf.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page">
      <StatusBanners />
      <header className="topbar">
        <div className="topbar-in">
          <div style={{ display: "flex", flexDirection: "column" }}>
            <h1 className="h-title">Batch inbox</h1>
            <span className="h-sub">A second agent audits every new claim in parallel. It can read and audit, never send.</span>
          </div>
          <button className="btn btn-primary" onClick={runAll} disabled={busy || !s}>
            <Icon name="play" size={15} fill="fill" />
            {busy ? "Starting…" : "Audit all new claims"}
          </button>
        </div>
      </header>
      <main className="main">
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 16 }}>
          <section className="card row" style={{ padding: 20, gap: 18, gridColumn: "span 2", minWidth: 0 }}>
            <span style={{ width: 44, height: 44, borderRadius: 12, background: "var(--sel)", display: "flex", alignItems: "center", justifyContent: "center", flex: "none" }}>
              <Icon name="batch" size={20} stroke="var(--teal)" />
            </span>
            <div className="grow" style={{ display: "flex", flexDirection: "column", gap: 3 }}>
              <span style={{ fontSize: 15, fontWeight: 600 }}>Inbox watcher{s ? ` · ${cronText(s.cron, s.timezone).replace(/^Every/, "every")}` : ""}</span>
              <span className="muted" style={{ fontSize: 13 }}>
                {sch.loading && !sch.data
                  ? "Checking the schedule…"
                  : s
                    ? `Picks up new claim folders on its own and audits them. Currently ${s.status === "active" ? "on" : "paused"}${s.status === "active" ? "." : " — turn it on in TrueForge."}`
                    : sch.error
                      ? "Can't read schedules from TrueForge right now."
                      : "Not set up yet. Run python scripts/setup_agent.py --schedule once."}
              </span>
            </div>
            <span role="switch" aria-checked={!!s && s.status === "active"} aria-label="Inbox watcher" aria-readonly="true" className="toggle" title="Read-only here; change it in TrueForge" style={{ opacity: s ? 1 : 0.5 }}>
              <span />
            </span>
          </section>
          <FanoutCard fan={fan} last={last} fresh={fresh} />
        </div>

        {started ? (
          <div className="banner ok" role="status" style={{ borderRadius: 12, border: "1px solid var(--line-2)" }}>
            <span className="grow">
              Batch started. Results land below as each claim finishes; anything to send moves to <Link to="/approvals">Approvals</Link>
              {started.session_id ? (
                <>
                  {" "}
                  · <Link to={`/session/${encodeURIComponent(started.session_id)}`}>follow the run</Link>
                </>
              ) : null}
              .
            </span>
          </div>
        ) : null}
        <ErrorNote error={error} prefix="Couldn't start the batch" />

        <Portfolio pf={pf} byId={byId} byCase={byCase} loaded={loaded} offline={launcherOk === false} />

        <p className="footnote">The batch agent has every sending tool disabled by TrueForge, so it can't file or email anything.</p>
      </main>
    </div>
  );
}

function FanoutCard({ fan, last, fresh }) {
  const f = fan.data;
  if (f && f.sequential && f.fanout) {
    return (
      <section className="stat">
        <span className="k">Measured fan-out · {plural((f.cases || []).length, "claim")}</span>
        <span className="fan">
          <span className="mono" style={{ fontSize: 15 }}>
            Sequential {secs(f.sequential.seconds)} · Parallel {secs(f.fanout.seconds)}
          </span>
          {f.speedup ? (
            <span className="mono" style={{ fontSize: 24, fontWeight: 600, color: "var(--teal-ink)" }}>
              {f.speedup}× faster
            </span>
          ) : null}
        </span>
        <span className="s">
          {f.measured_at ? `measured ${shortDate(f.measured_at)}` : "measured"} by scripts/measure_fanout.py · one sub-agent per claim
          {f.valid === false ? " · not every run finished" : ""}
        </span>
      </section>
    );
  }
  return (
    <section className="stat">
      <span className="k">Last batch run</span>
      <span className="v" style={{ fontSize: 24 }}>{last ? ago(last.triggered_at || last.created_at || last.scheduled_for) || last.status : "—"}</span>
      <span className="s">
        {last ? `${last.status}${fresh.length ? ` · ${plural(fresh.length, "claim")} still new` : " · inbox is empty"}` : `${plural(fresh.length, "new claim")} waiting · one sub-agent per claim`}
        {fan.error && fan.error.status === 404 ? " · fan-out not measured yet" : ""}
      </span>
    </section>
  );
}

function Portfolio({ pf, byId, byCase, loaded, offline }) {
  const p = pf.data;
  return (
    <section className="card" style={{ overflow: "hidden" }}>
      <div className="card-head">
        <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          <h2>Portfolio</h2>
          <span className="mono" style={{ fontSize: 14, fontWeight: 600 }}>{p ? p.headline : pf.loading ? "Working it out…" : "—"}</span>
        </div>
        <span className="h-sub">Anything to send moves to Approvals</span>
      </div>
      {pf.loading && !p ? (
        <div style={{ padding: 16 }}>{offline ? <Empty title="Claims aren't available">Start the launcher to see the portfolio.</Empty> : <Skeleton h={120} />}</div>
      ) : pf.error && !p ? (
        <div style={{ padding: 16 }}>
          {offline || pf.error.status === 0 ? <Empty title="Claims aren't available">Start the launcher to see the portfolio.</Empty> : <ErrorNote error={pf.error} prefix="Couldn't load the portfolio" />}
        </div>
      ) : p && p.rows.length ? (
        <div style={{ overflowX: "auto" }}>
          <table className="t" style={{ minWidth: 720 }}>
            <thead>
              <tr>
                <th scope="col" style={{ width: "30%" }}>Claim</th>
                <th scope="col" style={{ width: "16%", textAlign: "right" }}>You're owed</th>
                <th scope="col" style={{ width: "22%" }}>Result</th>
                <th scope="col" style={{ width: "32%" }}>Next step</th>
              </tr>
            </thead>
            <tbody>
              {p.rows.map((r) => {
                const v = VERDICT[r.verdict] || { label: r.verdict || "—", tone: "neutral" };
                const row = byId[r.case_id];
                const appr = byCase[r.case_id];
                const owed = r.owed !== null && r.owed !== undefined && Number(r.owed) > 0;
                return (
                  <tr key={r.case_id}>
                    <th scope="row" style={{ fontWeight: 600 }}>
                      <Link to={`/claims/${encodeURIComponent(r.case_id)}`} style={{ color: "var(--ink)", display: "flex", flexDirection: "column", gap: 2 }}>
                        <span>{(row && row.claim_id) || r.case_id}</span>
                        {row && row.claim_id && row.claim_id !== r.case_id ? <span className="muted" style={{ fontSize: 12, fontWeight: 400 }}>{r.case_id}</span> : null}
                      </Link>
                    </th>
                    <td className="mono" style={{ textAlign: "right", color: owed ? "var(--teal-ink)" : "var(--muted)", fontWeight: owed ? 600 : 400 }}>
                      {owed ? inr(r.owed) : "—"}
                    </td>
                    <td>
                      <Pill tone={v.tone}>{v.label}</Pill>
                    </td>
                    <td style={{ fontSize: 13 }}>
                      {appr ? (
                        <Link to={`/approvals/${encodeURIComponent(appr.id)}`} style={{ fontWeight: 600 }}>
                          Review {String(appr.kind_label || "letter").toLowerCase()}
                        </Link>
                      ) : r.next_step ? (
                        <Link to={`/claims/${encodeURIComponent(r.case_id)}`} style={{ fontWeight: 600 }}>
                          {r.next_step}
                        </Link>
                      ) : (
                        <span className="muted">Nothing to do</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ padding: 16 }}>
          <Empty title="No claims yet">{loaded ? "Add a claim folder under cases/ and it shows up here." : "Loading…"}</Empty>
        </div>
      )}
    </section>
  );
}
