import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api.js";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { useDocumentTitle, useLoad } from "../lib/hooks.js";
import { inr, plural, seconds } from "../lib/format.js";
import { RUN_PILL, stepLabel, toneFromStatusLabel } from "../lib/labels.js";
import { claimSub, isEstimate, useStartRun } from "../lib/runs.js";
import { Check, Icon } from "../components/Icons.jsx";
import { Empty, ErrorNote, Pill, Skeleton } from "../components/ui.jsx";
import { StatusBanners } from "../App.jsx";
import { stepsFromRunEvents } from "./Assistant.jsx";

const ACTIVE = new Set(["queued", "running", "waiting_approval", "waiting_answer"]);
const FILTERS = [
  { id: "all", label: "All", test: () => true },
  { id: "underpaid", label: "Underpaid", test: (r) => r.verdict === "underpaid" },
  { id: "needs", label: "Needs me", test: (r) => r.stage === "waiting_for_you" },
  { id: "new", label: "Not audited", test: (r) => !r.audited },
];

export default function Overview() {
  useDocumentTitle("Overview");
  const { approvals, claims, cases, launcherOk } = useAppData();
  const rows = useClaimRows();
  const ov = useLoad(() => api.overview(), [], { interval: 20000 });
  const o = ov.data;
  const letters = approvals.filter((a) => a.kind !== "question").length;
  const newCount = rows.filter((r) => !r.audited).length;
  const loaded = Array.isArray(claims) || cases.length > 0;

  return (
    <div className="page">
      <StatusBanners />
      <main className="main" style={{ maxWidth: 1360, width: "100%", margin: "0 auto", gap: 24 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <h1 className="h-title" style={{ fontSize: 26 }}>Overview</h1>
          <p className="muted" style={{ margin: 0, fontSize: 14 }}>Everything the agent did, and everything waiting for you — without leaving this page.</p>
        </div>

        <div className="stats">
          <div className="stat">
            <span className="k">Claims audited</span>
            <span className="v">
              {o ? o.audited : "—"} {o ? <small>of {o.claims_total}</small> : null}
            </span>
            <span className="s">{plural(newCount, "new claim")} in the inbox</span>
          </div>
          <div className="stat">
            <span className="k">You may be owed</span>
            <span className="v" style={{ color: o && Number(o.owed_total) > 0 ? "var(--teal-ink)" : undefined }}>{o ? inr(o.owed_total) : "—"}</span>
            <span className="s">{o ? `across ${plural(o.underpaid_count, "underpaid claim")}` : ov.error ? "Overview not available" : "from the rules engine"}</span>
          </div>
          <div className="stat">
            <span className="k">Waiting for you</span>
            <span className="v">{approvals.length}</span>
            <span className="s">{approvals.length ? `${plural(letters, "letter")}${approvals.length - letters ? ` · ${plural(approvals.length - letters, "question")}` : ""}` : "nothing to approve"}</span>
          </div>
          <div className="stat">
            <span className="k">Next deadline</span>
            <span className="v">{o && o.next_deadline ? plural(o.next_deadline.days_left, "day") : "—"}</span>
            <span className="s">{o && o.next_deadline ? o.next_deadline.what : "No deadline running"}</span>
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(380px, 1fr))", gap: 20, alignItems: "start" }}>
          <Decisions approvals={approvals} />
          <LiveAgent />
        </div>

        <ClaimsTable rows={rows} loaded={loaded} offline={launcherOk === false} />
      </main>
    </div>
  );
}

function Decisions({ approvals }) {
  return (
    <section className="card" style={{ overflow: "hidden" }}>
      <div className="card-head">
        <h2>Needs your decision</h2>
        <Link to="/approvals" style={{ fontSize: 13, fontWeight: 600 }}>
          Open approvals
        </Link>
      </div>
      <div style={{ display: "flex", flexDirection: "column" }}>
        {approvals.length ? (
          approvals.slice(0, 4).map((a) => (
            <div key={a.id} className="row" style={{ gap: 14, padding: "14px 18px", borderBottom: "1px solid var(--line)" }}>
              <span style={{ width: 36, height: 36, borderRadius: 10, background: "var(--warn-bg)", display: "flex", alignItems: "center", justifyContent: "center", flex: "none" }}>
                <Icon name={a.tool_name === "send_document_request" ? "mail" : "doc"} size={17} stroke="var(--warn)" />
              </span>
              <div className="grow" style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                <span style={{ fontWeight: 600, fontSize: 14 }}>
                  {a.kind_label}
                  {a.case_id ? ` — ${a.case_id}` : ""}
                </span>
                <span className="muted" style={{ fontSize: 13 }}>{a.kind === "question" ? `"${String(a.question || "").slice(0, 80)}"` : a.source === "watcher" ? "Drafted by the escalation watcher" : "Paused until you approve or decline"}</span>
              </div>
              <Link to={`/approvals/${encodeURIComponent(a.id)}`} className="btn btn-outline btn-xs">
                Review
              </Link>
            </div>
          ))
        ) : (
          <div style={{ padding: 16 }}>
            <Empty title="Nothing waiting">Letters and emails the agent drafts pause here until you say yes.</Empty>
          </div>
        )}
      </div>
    </section>
  );
}

function LiveAgent() {
  const runs = useLoad(() => api.runs(), [], { interval: 4000 });
  const list = Array.isArray(runs.data) ? runs.data : [];
  const run = list.find((r) => ACTIVE.has(r.state)) || list[0] || null;
  const steps = run ? stepsFromRunEvents(run.events) : [];
  const pill = run ? RUN_PILL[run.state] || { label: run.state, tone: "neutral" } : null;
  const waiting = run && (run.state === "waiting_approval" || run.state === "waiting_answer");

  return (
    <section className="card" style={{ overflow: "hidden" }} aria-live="polite">
      <div className="card-head">
        <h2>Agent, live</h2>
        {pill ? <Pill tone={pill.tone}>{pill.label}</Pill> : null}
      </div>
      <div style={{ padding: "10px 18px 14px" }}>
        {runs.loading && !runs.data ? (
          <Skeleton h={120} r={10} />
        ) : !run ? (
          <Empty title="No runs yet">Start an audit from a new chat and its steps show up here.</Empty>
        ) : (
          <ol className="steplist" style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 8 }}>
            {steps.slice(-6).map((s) => (
              <li key={s.id} className="row" style={{ gap: 10, fontSize: 14 }}>
                <Check size={16} />
                <span className="grow">{stepLabel(s.tool)}</span>
              </li>
            ))}
            {waiting ? (
              <li className="row" style={{ gap: 10, fontSize: 14, fontWeight: 600 }}>
                <span className="dot" style={{ background: "var(--warn-dot)", width: 10, height: 10 }} />
                <span className="grow">{run.state === "waiting_answer" ? "Question for you" : "Waiting for your approval"}</span>
                <Link to={`/chat/${run.run_id}`}>Review</Link>
              </li>
            ) : run.state === "running" || run.state === "queued" ? (
              <li className="row muted" style={{ gap: 10, fontSize: 14 }}>
                <span className="spin" />
                <span className="grow">{run.step || "Working…"}</span>
              </li>
            ) : null}
            {!steps.length && !waiting && run.state !== "running" ? <li className="muted" style={{ fontSize: 14 }}>{run.step || run.result_line || "Finished"}</li> : null}
          </ol>
        )}
      </div>
      {run ? (
        <div className="card-foot" style={{ color: "var(--muted)" }}>
          <span>
            {run.case_id} · {run.model_label || run.model || "model"}
            {run.attempt ? ` · try ${run.attempt}` : ""}
            {run.elapsed ? ` · ${seconds(run.elapsed)}` : ""}
          </span>
          <Link to={`/chat/${run.run_id}`} style={{ fontWeight: 600 }}>
            Open chat
          </Link>
        </div>
      ) : null}
      <ErrorNote error={runs.error && runs.error.status !== 0 ? runs.error : null} />
    </section>
  );
}

function ClaimsTable({ rows, loaded, offline }) {
  const [f, setF] = useState("all");
  const filter = FILTERS.find((x) => x.id === f);
  const { start, busy, error } = useStartRun();
  const shown = rows.filter(filter.test);
  return (
    <section className="card" style={{ overflow: "hidden" }}>
      <div className="card-head">
        <h2>Claims</h2>
        <div className="seg" role="tablist" aria-label="Filter claims">
          {FILTERS.map((x) => (
            <button key={x.id} role="tab" aria-selected={x.id === f} onClick={() => setF(x.id)}>
              {x.label}
            </button>
          ))}
        </div>
      </div>
      <ErrorNote error={error} prefix="Couldn't start the audit" />
      {!loaded ? (
        <div style={{ padding: 16 }}>{offline ? <Empty title="Claims aren't available">Start the launcher to see your claims.</Empty> : <Skeleton h={120} />}</div>
      ) : shown.length ? (
        <div style={{ overflowX: "auto" }}>
          <table className="t" style={{ minWidth: 820 }}>
            <thead>
              <tr>
                <th scope="col">Claim</th>
                <th scope="col" style={{ textAlign: "right" }}>Billed</th>
                <th scope="col" style={{ textAlign: "right" }}>Policy allows</th>
                <th scope="col" style={{ textAlign: "right" }}>Insurer paid</th>
                <th scope="col" style={{ textAlign: "right" }}>You're owed</th>
                <th scope="col">Status</th>
                <th scope="col">
                  <span className="sr">Open</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.case_id} className="hoverable">
                  <th scope="row">
                    <Link to={`/claims/${encodeURIComponent(r.case_id)}`} style={{ display: "flex", flexDirection: "column", gap: 2, color: "var(--ink)" }}>
                      <span style={{ fontWeight: 600 }}>{r.claim_id || r.case_id}</span>
                      <span className="muted" style={{ fontSize: 12 }}>{claimSub(r)}</span>
                    </Link>
                  </th>
                  {[r.billed, r.allows, r.paid].map((v, i) => (
                    <td key={i} className="mono" style={{ textAlign: "right", color: v === null || v === undefined ? "var(--muted)" : undefined }}>
                      {v === null || v === undefined ? "—" : inr(v)}
                    </td>
                  ))}
                  <td className="mono" style={{ textAlign: "right", color: Number(r.owed) > 0 ? "var(--teal-ink)" : "var(--muted)", fontWeight: Number(r.owed) > 0 ? 600 : 400 }}>
                    {r.owed === null || r.owed === undefined ? "—" : inr(r.owed)}
                  </td>
                  <td>
                    <Pill tone={r.stage === "with_insurer" || r.stage === "resolved" ? "ok" : toneFromStatusLabel(r.status_label)}>{r.status_label || "Not audited"}</Pill>
                  </td>
                  <td>
                    {r.audited ? (
                      <Link to={`/claims/${encodeURIComponent(r.case_id)}`} style={{ fontWeight: 600, fontSize: 13 }}>
                        Open
                      </Link>
                    ) : (
                      <button className="btn btn-outline btn-xs" disabled={!!busy} onClick={() => start(r.case_id, isEstimate(r) ? `Estimate what claim ${r.case_id} will pay before admission` : undefined)}>
                        {busy === r.case_id ? "Starting…" : isEstimate(r) ? "Estimate" : "Run"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ padding: 16 }}>
          <Empty title="Nothing here">No claims in this view right now.</Empty>
        </div>
      )}
    </section>
  );
}
