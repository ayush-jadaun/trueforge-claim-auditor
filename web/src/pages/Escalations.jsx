import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api.js";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { useDocumentTitle, useLoad } from "../lib/hooks.js";
import { ago, cronText, inr, plural, shortDate } from "../lib/format.js";
import { GRIEVANCE_STATUS, WATCHER_AGENT, escalateTask } from "../lib/labels.js";
import { tf } from "../tf/index.js";
import { Icon } from "../components/Icons.jsx";
import { Empty, ErrorNote, Pill, Skeleton, Spinner } from "../components/ui.jsx";
import { StatusBanners } from "../App.jsx";

const WATCHER = "claim-escalation-watcher";
const TAT = 14;

export default function Escalations() {
  const { approvals } = useAppData();
  const rows = useClaimRows();
  const byCase = Object.fromEntries(rows.map((r) => [r.case_id, r]));
  const g = useLoad(() => api.grievances(), [], { interval: 30000 });
  const ov = useLoad(() => api.overview(), [], { interval: 30000 });
  useDocumentTitle("Escalations");
  const items = (g.data && g.data.items) || [];
  const open = items.filter((i) => !["resolved", "not_maintainable", "nothing_to_escalate"].includes(i.status));
  const drafts = approvals.filter((a) => a.tool_name === "submit_grievance");
  const escDrafts = approvals.filter((a) => a.tool_name === "file_bima_bharosa_complaint" || a.tool_name === "file_ombudsman_complaint");
  const nd = ov.data && ov.data.next_deadline;
  const due = items.filter((i) => i.due);
  const [picked, setPicked] = useState(() => new Set());
  const togglePick = (id, on) =>
    setPicked((p) => {
      const n = new Set(p);
      if (on) n.add(id);
      else n.delete(id);
      return n;
    });

  return (
    <div className="page">
      <StatusBanners />
      <header className="topbar">
        <div className="topbar-in">
          <div style={{ display: "flex", flexDirection: "column" }}>
            <h1 className="h-title">Escalations</h1>
            <span className="h-sub">Every open grievance, its deadline, and the next door if the insurer refuses</span>
          </div>
          <span className="h-sub">IRDAI 14-day rule · Ombudsman Rules 14(3)–(5)</span>
        </div>
      </header>
      <main className="main">
        <div className="stats" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))" }}>
          <div className="stat">
            <span className="k">Open grievances</span>
            <span className="v">{g.data ? open.length : "—"}</span>
            <span className="s">{drafts.length ? `${drafts.length} more waiting for your approval` : "none waiting for your approval"}</span>
          </div>
          <div className="stat">
            <span className="k">Next deadline</span>
            <span className="v">{nd ? plural(nd.days_left, "day") : "—"}</span>
            <span className="s">{nd ? `${nd.what} on ${(byCase[nd.case_id] && byCase[nd.case_id].claim_id) || nd.case_id}` : ov.error ? "Overview not available" : "No deadline running"}</span>
          </div>
          <div className="stat">
            <span className="k">You may be owed</span>
            <span className="v">{ov.data ? inr(ov.data.owed_total) : "—"}</span>
            <span className="s">{ov.data ? `across ${plural(ov.data.underpaid_count, "underpaid claim")} · well under the ₹50 lakh Ombudsman limit` : "from the rules engine"}</span>
          </div>
        </div>

        <WatcherCard escDrafts={escDrafts} />

        {due.length ? <EscalateBar due={due} picked={[...picked].filter((id) => due.some((d) => d.case_id === id))} onClear={() => setPicked(new Set())} /> : null}

        {g.loading && !g.data ? (
          <Skeleton h={220} r={16} />
        ) : g.error && !g.data ? (
          <Empty title="Couldn't load the grievances">{g.error.status === 404 ? "This launcher doesn't have /api/grievances yet." : g.error.message}</Empty>
        ) : null}

        {items.map((it) => (
          <GrievanceCard key={`${it.case_id}-${it.reference}`} it={it} row={byCase[it.case_id]} onChanged={() => g.reload()} picked={picked.has(it.case_id)} onPick={(on) => togglePick(it.case_id, on)} />
        ))}

        {drafts.map((a) => (
          <article key={a.id} className="card card-16" style={{ borderColor: "var(--warn-line)", overflow: "hidden" }}>
            <div className="row" style={{ padding: "20px 22px", justifyContent: "space-between", gap: 16, flexWrap: "wrap" }}>
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <div className="row" style={{ gap: 10 }}>
                  <h2 style={{ fontSize: 18 }}>{(byCase[a.case_id] && byCase[a.case_id].claim_id) || a.case_id}</h2>
                  <Pill tone="warn">Not filed yet</Pill>
                </div>
                <span className="muted" style={{ fontSize: 14 }}>
                  Grievance drafted
                  {byCase[a.case_id] && Number(byCase[a.case_id].owed) > 0 ? (
                    <>
                      {" "}
                      for <span className="mono">{inr(byCase[a.case_id].owed)}</span>
                    </>
                  ) : null}
                  . The clock starts once you approve it.
                </span>
              </div>
              <Link to={`/approvals/${encodeURIComponent(a.id)}`} className="btn btn-primary">
                Review &amp; approve
              </Link>
            </div>
          </article>
        ))}

        {g.data && !items.length && !drafts.length ? <Empty title="No open grievances">When a grievance is filed, its 14-day clock and the next steps show up here.</Empty> : null}

        <p className="footnote">Deadlines come from the escalation rules in the engine, not from the model. Possible grounds to question, not legal advice.</p>
      </main>
    </div>
  );
}

function WatcherCard({ escDrafts }) {
  const sch = useLoad(() => tf.listSchedules(), [], { interval: 30000 });
  const runs = useLoad(() => tf.listScheduleRuns(WATCHER, { limit: 3 }), [], { interval: 30000 });
  const [busy, setBusy] = useState(false);
  const [started, setStarted] = useState(null);
  const [error, setError] = useState(null);
  const s = (sch.data || []).find((x) => x.name === WATCHER);

  async function runNow() {
    setBusy(true);
    setError(null);
    try {
      const r = await tf.runSchedule(WATCHER);
      setStarted(r);
      runs.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card card-16" style={{ overflow: "hidden" }}>
      <div className="row" style={{ padding: 20, gap: 18, flexWrap: "wrap" }}>
        <span style={{ width: 44, height: 44, borderRadius: 12, background: "var(--sel)", display: "flex", alignItems: "center", justifyContent: "center", flex: "none" }}>
          <Icon name="clock" size={20} stroke="var(--teal)" />
        </span>
        <div className="grow" style={{ display: "flex", flexDirection: "column", gap: 3 }}>
          <span className="row" style={{ gap: 10, fontSize: 15, fontWeight: 600 }}>
            Escalation watcher{s ? ` · ${cronText(s.cron, s.timezone).replace(/^Every/, "every")}` : ""}
            {s ? <Pill tone={s.status === "active" ? "ok" : "neutral"}>{s.status === "active" ? "Active" : "Paused"}</Pill> : null}
          </span>
          <span className="muted" style={{ fontSize: 13 }}>
            {sch.loading && !sch.data ? (
              "Checking the schedule…"
            ) : s ? (
              "Finds grievances past their deadline, drafts the complaint and pauses for your OK before filing."
            ) : sch.error ? (
              "Can't read schedules from TrueForge right now."
            ) : (
              <>
                Not set up yet. Run <span className="mono">python scripts/setup_agent.py --schedule</span> once.
              </>
            )}
          </span>
        </div>
        <button className="btn btn-primary" onClick={runNow} disabled={busy || !s}>
          <Icon name="play" size={15} fill="fill" />
          {busy ? "Starting…" : "Run watcher now"}
        </button>
      </div>
      {started ? (
        <div className="banner ok" role="status" style={{ borderTop: "1px solid var(--line)", borderBottom: 0 }}>
          <span className="grow">
            Watcher started. If anything is due it pauses for you in <Link to="/approvals">Approvals</Link>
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
      {error ? (
        <div style={{ padding: "0 20px 14px" }}>
          <ErrorNote error={error} prefix="Couldn't start the watcher" />
        </div>
      ) : null}
      <div className="card-foot" style={{ padding: "12px 20px", color: "var(--muted)" }}>
        <span className="row" style={{ gap: 14, flexWrap: "wrap" }}>
          <span>Last runs:</span>
          {runs.loading && !runs.data ? <Spinner /> : (runs.data || []).length ? (
            runs.data.slice(0, 3).map((r) => (
              <span key={r.id} className="row" style={{ gap: 6 }}>
                <span className="dot" style={{ width: 6, height: 6, background: r.status === "failed" ? "var(--cut)" : r.status === "triggered" ? "var(--teal)" : "var(--muted-2)" }} />
                {r.session_id ? <Link to={`/session/${encodeURIComponent(r.session_id)}`}>{ago(r.triggered_at || r.created_at || r.scheduled_for) || r.status}</Link> : <span>{ago(r.triggered_at || r.created_at || r.scheduled_for) || r.status}</span>}
                <span>{r.status === "scheduled" ? "(scheduled)" : r.status === "failed" ? "(failed)" : ""}</span>
              </span>
            ))
          ) : (
            <span>none yet</span>
          )}
        </span>
        {escDrafts.length ? (
          <Link to={`/approvals/${encodeURIComponent(escDrafts[0].id)}`} style={{ fontWeight: 600 }}>
            {plural(escDrafts.length, "complaint")} waiting for you
          </Link>
        ) : null}
      </div>
    </section>
  );
}

/** Start the escalation watcher for chosen cases: a new session whose task is "Escalate only: <ids>". */
export async function startEscalation(tfImpl, ids) {
  return tfImpl.startAgentTask(WATCHER_AGENT, escalateTask(ids), { kind: "escalate", cases: ids.join(",") });
}

function EscalateBar({ due, picked, onClear }) {
  const [busy, setBusy] = useState(null);
  const [started, setStarted] = useState(null);
  const [error, setError] = useState(null);
  async function go(ids, which) {
    setBusy(which);
    setError(null);
    try {
      const r = await startEscalation(tf, ids);
      setStarted({ ...r, ids });
      onClear();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }
  return (
    <section style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="esc-bar">
        <Icon name="warn" size={18} stroke="var(--warn)" />
        <span className="grow" style={{ fontSize: 14 }}>
          <b style={{ fontWeight: 600 }}>{plural(due.length, "case")} can be escalated now.</b>{" "}
          <span className="muted">Tick the ones to take further. The watcher drafts each complaint and waits for your OK before filing.</span>
        </span>
        <button className="btn btn-outline btn-md" disabled={!!busy || !picked.length} onClick={() => go(picked, "picked")}>
          {busy === "picked" ? "Starting…" : `Escalate selected${picked.length ? ` (${picked.length})` : ""}`}
        </button>
        <button className="btn btn-primary btn-md" disabled={!!busy} onClick={() => go(due.map((d) => d.case_id), "all")}>
          {busy === "all" ? "Starting…" : "Escalate all due"}
        </button>
      </div>
      {started ? (
        <div className="banner ok" role="status" style={{ borderRadius: 12, border: "1px solid var(--line-2)" }}>
          <span className="grow">
            Watcher started for {started.ids.join(", ")}. Each complaint pauses in <Link to="/approvals">Approvals</Link> for your OK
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
      <ErrorNote error={error} prefix="Couldn't start the watcher" />
    </section>
  );
}

function route(it, re) {
  return (it.routes || []).find((r) => re.test(r.name)) || null;
}

function GrievanceCard({ it, row, onChanged, picked, onPick }) {
  const [form, setForm] = useState(false);
  const st = GRIEVANCE_STATUS[it.status] || { label: it.status, tone: "neutral" };
  const bb = route(it, /bima/i);
  const om = route(it, /ombudsman/i);
  const age = Number(it.age_days) || 0;
  const fill = Math.max(0, Math.min(100, (age / TAT) * 100));
  const name = (row && row.claim_id) || it.case_id;
  const resolved = it.status === "resolved";
  const stepState = (r, filed) => (filed ? "done" : r && r.eligible ? "due" : r ? "open" : "");
  return (
    <article className="card card-16" style={{ overflow: "hidden", borderColor: it.due ? "var(--warn-line)" : undefined }}>
      <div className="row" style={{ padding: "20px 22px", justifyContent: "space-between", alignItems: "flex-start", gap: 16, borderBottom: "1px solid var(--line)", flexWrap: "wrap" }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
            <h2 style={{ fontSize: 18 }}>
              <Link to={`/claims/${it.case_id}`} style={{ color: "var(--ink)" }}>
                {name}
              </Link>
            </h2>
            <Pill tone={st.tone}>{st.label}</Pill>
            {it.due ? <Pill tone="warn">Escalation due</Pill> : null}
            {it.due ? (
              <label className="pick">
                <input type="checkbox" checked={!!picked} onChange={(e) => onPick(e.target.checked)} />
                Escalate this one
              </label>
            ) : null}
          </div>
          <span className="muted" style={{ fontSize: 14 }}>
            Grievance <span className="mono">{it.reference}</span>
            {row && row.policy_name ? ` · ${row.policy_name}` : ""}
            {it.amount_in_dispute !== null && it.amount_in_dispute !== undefined ? (
              <>
                {" "}
                · asks <span className="mono">{inr(it.amount_in_dispute)}</span>
              </>
            ) : null}
            {row && row.paid !== null && row.paid !== undefined ? (
              <>
                {" "}
                · paid <span className="mono">{inr(row.paid)}</span> of <span className="mono">{inr(row.allows)}</span> allowed
              </>
            ) : null}
          </span>
        </div>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 2 }}>
          {it.days_left_in_window !== null && it.days_left_in_window !== undefined && !resolved ? (
            <span className="mono" style={{ fontSize: 24, fontWeight: 600 }}>
              {it.days_left_in_window} <span style={{ fontSize: 14, color: "var(--muted)", fontWeight: 400, fontFamily: "var(--font)" }}>{it.days_left_in_window === 1 ? "day left" : "days left"}</span>
            </span>
          ) : null}
          <span style={{ fontSize: 12, color: "var(--muted)" }}>
            day {age} of {TAT}
            {it.follow_up_date ? ` · follow up ${shortDate(it.follow_up_date)}` : ""}
          </span>
        </div>
      </div>
      {it.status === "invalid" ? (
        <div className="banner cut" style={{ borderBottom: "1px solid var(--cut-line)" }}>
          <Icon name="warn" size={15} stroke="var(--cut)" />
          <span className="grow">The insurer's reply on file can't be read: {it.detail || "check insurer_reply.json"}. Add the reply again below.</span>
        </div>
      ) : it.detail && it.status !== "wait" ? (
        <div className="banner" style={{ borderBottom: "1px solid var(--line)" }}>
          <span className="grow">Next step: {it.detail}</span>
        </div>
      ) : null}
      <div className="ladder">
        <div>
          <div className="node">
            <span className="circ done">
              <Icon name="check" size={14} width={3} />
            </span>
            <span className="line" style={{ background: `linear-gradient(90deg, var(--teal) ${fill}%, var(--line-2) ${fill}%)` }} />
          </div>
          <span className="t1">Grievance to insurer</span>
          <span className="t2">
            Filed {it.filed_at ? shortDate(it.filed_at) : ""}
            {age ? ` (${plural(age, "day")} ago)` : ""}.{" "}
            {it.reply ? `Insurer replied: ${it.reply.decision}${it.reply.reply_date ? ` on ${shortDate(it.reply.reply_date)}` : ""}.` : "Insurer must reply within 14 days."}
          </span>
        </div>
        <LadderStep r={bb} title="Bima Bharosa" filed={it.filed && it.filed.bima_bharosa} state={stepState(bb, it.filed && it.filed.bima_bharosa)} fallback="Opens on day 15 if there's no reply, or if you disagree with it." />
        <LadderStep r={om} title="Insurance Ombudsman" filed={it.filed && it.filed.ombudsman} state={stepState(om, it.filed && it.filed.ombudsman)} last fallback="Free. Within 1 year of the insurer's final reply. Claims up to ₹50 lakh." />
      </div>
      <div className="card-foot">
        <span className="muted">Got a reply? Add it and the agent will check it against the audit.</span>
        <button className="btn btn-ghost" style={{ height: 22, padding: 0, fontSize: 13 }} onClick={() => setForm(!form)} aria-expanded={form}>
          {form ? "Close" : "Add insurer's reply"}
        </button>
      </div>
      {form ? <ReplyForm caseId={it.case_id} onSaved={() => (setForm(false), onChanged())} /> : null}
    </article>
  );
}

function LadderStep({ r, title, filed, state, fallback, last }) {
  return (
    <div style={last ? { paddingRight: 0 } : undefined}>
      <div className="node">
        <span className={`circ ${state}`}>{state === "done" ? <Icon name="check" size={14} width={3} /> : null}</span>
        {last ? null : <span className="line" />}
      </div>
      <span className="t1" style={state ? undefined : { color: "var(--ink-2)" }}>
        {title}
      </span>
      <span className="t2">{filed ? <>Filed · <span className="mono">{filed}</span></> : r ? r.reason : fallback}</span>
      {r && r.rule ? <span className="t2" style={{ fontSize: 12 }}>{r.rule}</span> : null}
      {!filed && r ? (
        r.eligible ? (
          <span className="pill pill-warn" style={{ alignSelf: "flex-start" }}>
            Open now{r.deadline ? ` · until ${shortDate(r.deadline)}` : ""}
          </span>
        ) : r.from ? (
          <button disabled className="btn btn-muted btn-xs" style={{ alignSelf: "flex-start", height: 34 }}>
            Available from {shortDate(r.from)}
          </button>
        ) : null
      ) : null}
    </div>
  );
}

function ReplyForm({ caseId, onSaved }) {
  const [decision, setDecision] = useState("rejected");
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [paid, setPaid] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const needsDate = decision !== "none";
  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body = { decision };
    if (needsDate) body.reply_date = date;
    if (decision === "partial" || decision === "accepted") {
      const n = Number(String(paid).replace(/[,₹\s]/g, ""));
      if (!Number.isFinite(n) || n < 0) {
        setBusy(false);
        setError(new Error("Enter the amount they paid, in rupees"));
        return;
      }
      body.paid = n;
    }
    try {
      await api.insurerReply(caseId, body);
      onSaved();
    } catch (err) {
      setError(err && err.status === 409 ? new Error("No grievance has been filed for this claim yet, so there's no reply to record.") : err);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={save} style={{ padding: "16px 22px", borderTop: "1px solid var(--line)", display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="form-row">
        <label className="field">
          What did they say?
          <select className="input" value={decision} onChange={(e) => setDecision(e.target.value)}>
            <option value="rejected">Rejected the grievance</option>
            <option value="partial">Paid part of it</option>
            <option value="accepted">Paid it in full</option>
            <option value="none">No reply yet</option>
          </select>
        </label>
        {needsDate ? (
          <label className="field">
            Reply date
            <input className="input" type="date" value={date} max={new Date().toISOString().slice(0, 10)} onChange={(e) => setDate(e.target.value)} required />
          </label>
        ) : null}
        {decision === "partial" || decision === "accepted" ? (
          <label className="field">
            Amount they paid (₹)
            <input className="input mono" inputMode="decimal" value={paid} onChange={(e) => setPaid(e.target.value)} placeholder="e.g. 3000" required />
          </label>
        ) : null}
        <button className="btn btn-primary btn-md" disabled={busy}>
          {busy ? "Saving…" : "Save reply"}
        </button>
      </div>
      <ErrorNote error={error} />
      <span className="footnote">Saved to the claim folder as insurer_reply.json. The deadlines are recomputed by the engine.</span>
    </form>
  );
}
