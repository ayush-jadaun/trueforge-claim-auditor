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
import { costText, stepsFromRunEvents } from "./Assistant.jsx";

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
      <header className="topbar">
        <div className="topbar-in narrow">
          <div className="topbar-title">
            <h1 className="h-title">Overview</h1>
            <span className="h-sub">What the agent did, and what is waiting for you</span>
          </div>
          <div className="topbar-actions">
            <Link to="/" className="btn btn-primary btn-md">
              <Icon name="plus" size={15} width={2.2} />
              New audit
            </Link>
          </div>
        </div>
      </header>
      <main className="main" style={{ maxWidth: 1360, width: "100%", margin: "0 auto" }}>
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

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(380px, 100%), 1fr))", gap: 20, alignItems: "start" }}>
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
        <Link to="/approvals" className="link">
          Open approvals
        </Link>
      </div>
      <div className="stack">
        {approvals.length ? (
          approvals.slice(0, 4).map((a, i, shown) => (
            <div key={a.id} className="row" style={{ gap: 12, padding: "12px var(--inset)", borderBottom: i === shown.length - 1 ? 0 : "1px solid var(--line)" }}>
              <span className="ico-tile sm warn">
                <Icon name={a.kind === "question" ? "q" : a.tool_name === "send_document_request" || a.tool_name === "send_email" ? "mail" : "doc"} size={17} width={1.9} />
              </span>
              <div className="grow stack" style={{ gap: 1 }}>
                <span className="ellipsis" style={{ fontWeight: 600 }} title={`${a.kind_label}${a.case_id ? ` · ${a.case_id}` : ""}`}>
                  {a.kind_label}
                  {a.case_id ? <span className="muted" style={{ fontWeight: 400 }}> · {a.case_id}</span> : null}
                </span>
                <span className="muted ellipsis" style={{ fontSize: 13 }} title={a.kind === "question" ? String(a.question || "") : undefined}>
                  {a.kind === "question" ? `“${String(a.question || "")}”` : a.source === "watcher" ? "Drafted by the escalation watcher" : "Paused until you approve or decline"}
                </span>
              </div>
              <Link to={`/approvals/${encodeURIComponent(a.id)}`} className="btn btn-outline btn-sm">
                Review
              </Link>
            </div>
          ))
        ) : (
          <div style={{ padding: "var(--inset)" }}>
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
      <div style={{ padding: "14px var(--inset) 16px" }}>
        {runs.loading && !runs.data ? (
          <Skeleton h={120} r={10} />
        ) : !run ? (
          <Empty title="No runs yet">Start an audit from a new chat and its steps show up here.</Empty>
        ) : (
          <ol style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 10 }}>
            {steps.slice(-6).map((s) => (
              <li key={s.id} className="row" style={{ gap: 10 }}>
                <span className="row" style={{ width: 16, justifyContent: "center", flex: "none" }}>
                  <Check size={15} />
                </span>
                <span className="grow break">{stepLabel(s.tool)}</span>
              </li>
            ))}
            {waiting ? (
              <li className="row" style={{ gap: 10, fontWeight: 600 }}>
                <span className="row" style={{ width: 16, justifyContent: "center", flex: "none" }}>
                  <span className="dot" style={{ background: "var(--warn-dot)", width: 9, height: 9 }} />
                </span>
                <span className="grow break">{run.state === "waiting_answer" ? "Question for you" : "Waiting for your approval"}</span>
                <Link to={`/chat/${run.run_id}`} className="link">
                  Review
                </Link>
              </li>
            ) : run.state === "running" || run.state === "queued" ? (
              <li className="row muted" style={{ gap: 10 }}>
                <span className="spin" style={{ margin: "0 1px" }} />
                <span className="grow break">{run.step || "Working…"}</span>
              </li>
            ) : null}
            {!steps.length && !waiting && run.state !== "running" ? <li className="muted">{run.step || run.result_line || "Finished"}</li> : null}
          </ol>
        )}
      </div>
      {run ? (
        <div className="card-foot" style={{ color: "var(--muted)", flexWrap: "nowrap" }}>
          <span className="ellipsis" title={`${run.case_id} · ${run.model_label || run.model || "model"}`}>
            {run.case_id} · {run.model_label || run.model || "model"}
            {run.attempt ? ` · try ${run.attempt}` : ""}
            {run.elapsed ? ` · ${seconds(run.elapsed)}` : ""}
            {costText(run.cost_inr) ? ` · ${costText(run.cost_inr)}` : ""}
          </span>
          <Link to={`/chat/${run.run_id}`} className="link">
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
                <th scope="col" style={{ width: "27%" }}>Claim</th>
                <th scope="col" className="r" style={{ width: "12%" }}>Billed</th>
                <th scope="col" className="r" style={{ width: "12%" }}>Policy allows</th>
                <th scope="col" className="r" style={{ width: "12%" }}>Insurer paid</th>
                <th scope="col" className="r" style={{ width: "12%" }}>You're owed</th>
                <th scope="col" style={{ width: "17%" }}>Status</th>
                <th scope="col" className="r" style={{ width: "8%" }}>
                  <span className="sr">Open</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.case_id} className="hoverable">
                  <th scope="row">
                    <Link to={`/claims/${encodeURIComponent(r.case_id)}`} className="claim-cell" title={r.claim_id || r.case_id}>
                      <span>{r.claim_id || r.case_id}</span>
                      <span>{claimSub(r)}</span>
                    </Link>
                  </th>
                  {[r.billed, r.allows, r.paid].map((v, i) => (
                    <td key={i} className="money r" style={{ color: v === null || v === undefined ? "var(--muted-2)" : undefined }}>
                      {v === null || v === undefined ? "—" : inr(v)}
                    </td>
                  ))}
                  <td className="money r" style={{ color: Number(r.owed) > 0 ? "var(--teal-ink)" : "var(--muted-2)", fontWeight: Number(r.owed) > 0 ? 600 : 400 }}>
                    {r.owed === null || r.owed === undefined ? "—" : inr(r.owed)}
                  </td>
                  <td>
                    <Pill tone={r.stage === "with_insurer" || r.stage === "resolved" ? "ok" : toneFromStatusLabel(r.status_label)}>{r.status_label || "Not audited"}</Pill>
                  </td>
                  <td className="r">
                    {r.audited ? (
                      <Link to={`/claims/${encodeURIComponent(r.case_id)}`} className="link">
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
