import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api.js";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { useDocumentTitle, useLoad } from "../lib/hooks.js";
import { ago, count, inr } from "../lib/format.js";
import { APPROVING_DOES, LETTER_TOOLS, VERDICT, kindLabel, recipient, redraftLine, verifyExtra } from "../lib/labels.js";
import { Check, Icon } from "../components/Icons.jsx";
import { AutoTextarea, Empty, ErrorNote, MoneyText, Pill, Skeleton, SkeletonCard } from "../components/ui.jsx";
import { ArgsSummary, MAX_REASON, TrustControl, badFigures, editReason, figuresBadge, letterText, trustText, useDecision, useVerify } from "../components/LetterCard.jsx";
import QuestionCard from "../components/QuestionCard.jsx";
import { StatusBanners } from "../App.jsx";

function subject(text, a, caseId) {
  const own = a && a.tool_name === "send_email" ? String((a.arguments && a.arguments.subject) || "").trim() : "";
  if (own) return { line: own, rest: text };
  const first = String(text || "").split("\n").map((l) => l.trim()).find(Boolean) || "";
  if (/^(grievance|subject|re)\b[:\s]/i.test(first)) return { line: first.replace(/^subject:\s*/i, ""), rest: String(text).slice(String(text).indexOf(first) + first.length).trim() };
  return { line: `${kindLabel(a)}, claim ${caseId || ""}`.trim(), rest: text };
}

/** The page's heading for what is selected. Shown across the top, so the three columns below start on one line. */
function introFor(a) {
  if (!a) return null;
  if (a.kind === "question") return { title: "The agent has a question for you", lead: "It paused until you answer. Pick an option or type a short answer." };
  if (!LETTER_TOOLS.has(a.tool_name)) return { title: "The agent wants to make this change", lead: "Check what it wants to change. Approve, or say no." };
  const noun = a.tool_name === "submit_grievance" ? "grievance" : a.tool_name === "send_document_request" || a.tool_name === "send_email" ? "email" : "complaint";
  return { title: `The agent wants to send this ${noun}`, lead: "Read it like you'd read any letter. Green figures were checked against the audit. Approve, edit, or say no." };
}

export default function Approvals() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { approvals, approvalsLoading, approvalsError, tfOk } = useAppData();
  const rows = useClaimRows();
  const byCase = useMemo(() => Object.fromEntries(rows.map((r) => [r.case_id, r])), [rows]);
  const [justDone, setJustDone] = useState(null);
  // after "don't send" with a reason: wait for the agent's next draft in the same session, then open it
  const [awaiting, setAwaiting] = useState(null);
  useEffect(() => {
    if (!awaiting) return;
    const next = approvals.find((a) => a.session_id === awaiting.session_id && a.id !== awaiting.id);
    if (next) {
      setAwaiting(null);
      setJustDone({ text: `Here's the new draft. ${redraftLine(awaiting.reason)}`, tone: "ok" });
      navigate(`/approvals/${encodeURIComponent(next.id)}`, { replace: true });
    }
  }, [approvals, awaiting, navigate]);

  const sel = useMemo(() => {
    if (!approvals.length) return null;
    const want = id ? decodeURIComponent(id) : null;
    return approvals.find((a) => a.id === want) || (want ? null : approvals[0]);
  }, [approvals, id]);
  const missingId = id && !sel && !approvalsLoading;
  useDocumentTitle(sel ? `${kindLabel(sel)} · ${sel.case_id || ""}` : "Approvals");
  const intro = introFor(sel);

  return (
    <div className="page">
      <StatusBanners />
      <header className="topbar">
        <div className="topbar-in narrow">
          <nav aria-label="Breadcrumb" className="crumbs">
            <Link to="/approvals">Approvals</Link>
            {sel ? (
              <>
                <span aria-hidden="true">/</span>
                <b>
                  {kindLabel(sel)}
                  {sel.kind === "question" && !sel.case_id ? "" : ` · ${(byCase[sel.case_id] && byCase[sel.case_id].claim_id) || sel.case_id || "claim"}`}
                </b>
              </>
            ) : null}
          </nav>
          {sel ? (
            <span className="row" style={{ gap: 6, fontSize: 13, color: "var(--muted)" }}>
              <span className="dot" style={{ background: "var(--warn-dot)" }} />
              Agent paused · nothing sent until you decide
            </span>
          ) : null}
        </div>
      </header>

      <div className="ap-wrap">
        {intro || justDone || awaiting ? (
          <div className="ap-top">
            {intro ? (
              <div className="ap-intro">
                <h1 className="h-page">{intro.title}</h1>
                <p className="h-lead">{intro.lead}</p>
              </div>
            ) : null}
            {justDone ? (
              <div className="banner notice ok fade-in" role="status">
                <Check size={15} />
                <span className="grow">{justDone.text}</span>
                <button className="link-btn" onClick={() => setJustDone(null)}>
                  Dismiss
                </button>
              </div>
            ) : null}
            {awaiting ? (
              <div className="banner notice fade-in" role="status">
                <span className="spin" />
                <span className="grow">Waiting for the agent's new draft… It shows up here when it's ready.</span>
              </div>
            ) : null}
          </div>
        ) : null}
        <nav aria-label="Waiting for you" className="ap-list">
          <div className="ap-list-head">
            <span>Waiting for you</span>
            <span className="n">{approvals.length}</span>
          </div>
          {approvalsLoading && !approvals.length ? (
            <div className="ap-list-pad">
              <Skeleton h={60} r={10} />
              <Skeleton h={60} r={10} />
            </div>
          ) : approvals.length ? (
            approvals.map((a) => {
              const r = byCase[a.case_id];
              const sched = a.from_schedule;
              return (
                <Link key={a.id} to={`/approvals/${encodeURIComponent(a.id)}`} className="ap-item" aria-current={sel && sel.id === a.id ? "true" : undefined}>
                  <span className="a1">
                    <span title={a.kind_label}>{a.kind_label}</span>
                    {sched ? <Pill tone="neutral">Watcher</Pill> : null}
                  </span>
                  <span className="a2" title={a.kind === "question" ? String(a.question || "") : undefined}>
                    {a.kind === "question" ? `“${String(a.question || "")}”` : (r && r.claim_id) || a.case_id || "—"}
                    {a.kind === "question" ? null : a.tool_name === "submit_grievance" && r && Number(r.owed) > 0 ? (
                      <>
                        {" "}
                        · asks <span className="money">{inr(r.owed)}</span>
                      </>
                    ) : a.tool_name === "send_document_request" && a.arguments.to ? (
                      ` · to ${a.arguments.to}`
                    ) : null}
                  </span>
                  <span className="a3">{ago(a.created_at)}</span>
                </Link>
              );
            })
          ) : (
            <p className="ap-list-empty">Nothing is waiting. When the agent wants to send something, it pauses and shows up here.</p>
          )}
          <ErrorNote error={approvalsError && !approvals.length ? approvalsError : null} prefix="Couldn't load approvals" />
        </nav>

        <main className="ap-main">
          {sel && sel.kind === "question" ? (
            <QuestionDetail
              key={sel.id}
              q={sel}
              readOnly={tfOk === false}
              onDone={(text) => {
                setJustDone({ text: `Answer sent: “${text}”. The agent is continuing.` });
                navigate("/approvals", { replace: true });
              }}
            />
          ) : sel ? (
            <ApprovalDetail
              key={sel.id}
              a={sel}
              row={byCase[sel.case_id]}
              readOnly={tfOk === false}
              onDone={(kind, result) => {
                if (kind === "approve") {
                  const t = trustText(result);
                  setJustDone({ text: LETTER_TOOLS.has(sel.tool_name) ? `Approved. The agent is sending it now; the reference will show on the claim.${t ? ` ${t}.` : ""}` : `Approved.${t ? ` ${t}.` : ""}` });
                } else if (result && result.reason) {
                  setJustDone({ text: `${redraftLine(result.reason)} Nothing was sent.` });
                  setAwaiting({ session_id: sel.session_id, id: sel.id, reason: result.reason });
                } else {
                  setJustDone({ text: "Not sent. The agent won't ask again for this one." });
                }
                navigate("/approvals", { replace: true });
              }}
            />
          ) : approvalsLoading ? (
            <SkeletonCard lines={6} />
          ) : (
            <div className="card card-pad" style={{ padding: 24 }}>
              <h1 className="h-page">{missingId ? "This one has been decided" : "You're all caught up"}</h1>
              <p className="h-lead">
                {missingId ? "It isn't waiting for you any more. Pick another one on the left, or check the claim." : "Nothing is waiting for your OK. Scheduled watcher runs that want to file something show up here too."}
              </p>
              <div className="row" style={{ gap: 8, marginTop: 4 }}>
                <Link className="btn btn-outline btn-sm" to="/escalations">
                  Escalations
                </Link>
                <Link className="btn btn-primary btn-sm" to="/">
                  New chat
                </Link>
              </div>
            </div>
          )}
        </main>

        <Aside a={sel} row={sel && byCase[sel.case_id]} />
      </div>
    </div>
  );
}

function ApprovalDetail({ a, row, readOnly, onDone }) {
  const text = letterText(a);
  const isLetter = LETTER_TOOLS.has(a.tool_name);
  const res = useLoad(() => (a.case_id ? api.result(a.case_id) : null), [a.case_id]);
  const plain = res.data && res.data.plain;
  const v = useVerify(a.case_id, isLetter ? text : "", a.tool_name, verifyExtra(a));
  const bad = badFigures(v);
  const d = useDecision(a, { onDone });
  const [raw, setRaw] = useState(false);
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState(false);
  const [edited, setEdited] = useState(text);
  const [trust, setTrust] = useState(false);
  const rc = recipient(a, plain && plain.policy);
  const sub = subject(text, a, (row && row.claim_id) || a.case_id);
  const files = (plain && plain.facts && plain.facts.files) || [];
  const disabled = !!d.busy || readOnly;
  // a letter whose text did not load (an older session read from TrueForge directly) is never approved unread
  const unread = isLetter && !text.trim();

  useEffect(() => setEdited(text), [text]);

  return (
    <>
      <div className="doc-card">
        <div className="doc-meta">
          <span className="k">To</span>
          <span>
            <b style={{ fontWeight: 600 }}>{rc.to}</b> — {rc.role} {isLetter ? <span style={{ fontSize: 12, color: "var(--muted)" }}>(mock portal)</span> : null}
          </span>
          {isLetter ? (
            <>
              <span className="k">Subject</span>
              <span style={{ fontWeight: 600 }}>{sub.line}</span>
            </>
          ) : null}
          {files.length && a.tool_name !== "send_email" ? (
            <>
              <span className="k">Attached</span>
              <span className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                {files.map((f) => (
                  <span key={f} className="file-chip" title={f}>
                    {f}
                  </span>
                ))}
              </span>
            </>
          ) : null}
        </div>
        {editing ? (
          <div className="doc-text" style={{ maxWidth: "none" }}>
            <label className="field">
              Edit the letter
              <textarea className="textarea" rows={16} value={edited} onChange={(e) => setEdited(e.target.value)} />
            </label>
            {editReason(edited).startsWith("Use exactly") ? null : (
              <span className="muted" style={{ fontSize: 13 }}>
                Long edits can't be passed on word for word, so the agent will redraft. Use the note below to say what should change.
              </span>
            )}
          </div>
        ) : (
          <div className="doc-text">
            {unread ? (
              <div className="banner notice" role="status">
                <Icon name="warn" size={15} />
                <span className="grow">
                  The draft's text didn't load here, so there is nothing to read or approve on this page.{" "}
                  <a href={d.sessionUrl} target="_blank" rel="noreferrer">
                    Read it in TrueForge
                  </a>
                </span>
              </div>
            ) : isLetter ? (
              String(sub.rest)
                .split(/\n{2,}/)
                .map((p) => p.trim())
                .filter(Boolean)
                .map((p, i) => (
                  <p key={i}>
                    <MoneyText text={p} fig bad={bad} />
                  </p>
                ))
            ) : (
              <ArgsSummary approval={a} />
            )}
          </div>
        )}
        <div className="card-foot" style={{ padding: "12px 24px", color: "var(--muted)" }}>
          <span>{isLetter ? (unread ? "No text loaded" : `${count(text.length)} characters`) : kindLabel(a)}</span>
          <button className="link-btn" onClick={() => setRaw(!raw)} aria-expanded={raw}>
            <Icon name="code" size={14} />
            {raw ? "Hide technical details" : "Technical details"}
          </button>
        </div>
        {raw ? (
          <div className="tech mono">
            <span>tool</span>
            <span>{a.tool_name} · approval required</span>
            <span>session</span>
            <span>{a.session_id}</span>
            <span>tool call</span>
            <span>{a.tool_call_id}</span>
            {Object.entries(a.arguments || {}).map(([k, val]) => (
              <TechRow key={k} k={k} val={val} />
            ))}
          </div>
        ) : null}

      <div className="actionbar">
        <label className="field">
          <span>
            Note to the agent <span className="hint">(optional)</span>
          </span>
          <AutoTextarea maxLength={MAX_REASON} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. mention I was in ICU for one night" disabled={disabled} />
        </label>
        <div className="actionbar-btns">
          <button className="btn btn-danger btn-md" disabled={disabled} onClick={() => d.deny(editing ? editReason(edited, note) : note.trim())}>
            {d.busy === "deny" ? "Sending…" : editing ? "Send my edit back" : "Don't send"}
          </button>
          {isLetter ? (
            <button className="btn btn-outline btn-md" disabled={disabled} onClick={() => setEditing(!editing)} aria-pressed={editing}>
              {editing ? "Cancel edit" : "Edit letter"}
            </button>
          ) : null}
          <button className="btn btn-primary btn-md" disabled={disabled || editing || unread} onClick={() => d.approve({ trust: trust && a.trustable })}>
            <Icon name="check" size={15} width={2.4} />
            {d.busy === "approve" ? "Sending…" : isLetter ? "Approve & send" : "Approve"}
          </button>
        </div>
        <div className="actionbar-note">
          <TrustControl approval={a} checked={trust} onChange={setTrust} disabled={disabled} />
        </div>
        {readOnly || d.error ? (
          <span className={`actionbar-note ${readOnly ? "muted" : "err"}`}>
            {readOnly ? "TrueForge isn't reachable on :8790, so this is read-only. " : `${d.error} `}
            <a href={d.sessionUrl} target="_blank" rel="noreferrer">
              Approve in TrueForge
            </a>
          </span>
        ) : null}
      </div>
      </div>
    </>
  );
}

function QuestionDetail({ q, readOnly, onDone }) {
  const lead = q.intro && q.intro !== q.question ? q.intro : "";
  return (
    <>
      <div className="doc-card">
        <div className="card-pad" style={{ padding: 24, gap: 14 }}>
          {lead ? <p className="prose muted">{lead}</p> : null}
          <p className="prose" style={{ fontWeight: 600, fontSize: 16 }}>
            {q.question || "The agent asked a question."}
          </p>
          <QuestionCard q={q} readOnly={readOnly} onAnswered={onDone} />
        </div>
        <div className="card-foot" style={{ padding: "12px 24px", color: "var(--muted)", flexWrap: "nowrap" }}>
          <span className="ellipsis" title={q.session_title || q.session_id}>
            {q.case_id ? `Claim ${q.case_id} · ` : ""}
            {q.session_title || q.session_id}
            {q.created_at ? ` · ${ago(q.created_at)}` : ""}
          </span>
          <Link to={`/session/${encodeURIComponent(q.session_id)}`} className="link">
            Open the chat
          </Link>
        </div>
      </div>
    </>
  );
}

function TechRow({ k, val }) {
  const shown = typeof val === "string" ? (val.length > 90 ? `${val.slice(0, 90)}… (${count(val.length)} characters)` : val) : Array.isArray(val) ? `${val.length} items` : val && typeof val === "object" ? `${Object.keys(val).length} fields` : String(val);
  return (
    <>
      <span>{k}</span>
      <span style={{ overflowWrap: "anywhere" }}>{shown}</span>
    </>
  );
}

function CheckItem({ ok, title, sub }) {
  return (
    <li>
      {ok === false ? <Icon name="warn" size={18} stroke="var(--cut)" width={2.2} /> : ok === null ? <span className="spin" style={{ margin: 2 }} /> : <Check size={18} width={2.4} />}
      <div>
        <b>{title}</b>
        <div>{sub}</div>
      </div>
    </li>
  );
}

function Aside({ a, row }) {
  const text = a ? letterText(a) : "";
  const isLetter = a && LETTER_TOOLS.has(a.tool_name);
  const v = useVerify(a && a.case_id, isLetter ? text : "", a && a.tool_name, verifyExtra(a));
  if (!a) return <aside className="ap-aside" />;
  if (a.kind === "question") {
    return (
      <aside className="ap-aside">
        <section className="card card-pad card-16" style={{ gap: 10, fontSize: 14 }}>
          <h2>What answering does</h2>
          <p className="muted" style={{ lineHeight: 1.55 }}>
            Your answer goes back to the agent so it can carry on. It doesn't send anything to anyone; letters still wait for your OK.
          </p>
          {a.case_id ? (
            <Link to={`/claims/${a.case_id}`} style={{ fontWeight: 600, fontSize: 13 }}>
              Back to the audit
            </Link>
          ) : null}
        </section>
      </aside>
    );
  }
  const fb = figuresBadge(v);
  const live = v && !v.unavailable;
  const missing = live ? v.missing || [] : [];
  const promises = live ? [...(v.promises || []), ...(v.instructions || [])] : [];
  const verdict = row && row.verdict ? (VERDICT[row.verdict] || {}).label : null;
  return (
    <aside className="ap-aside">
      {isLetter && !text.trim() ? (
        <section className="card card-pad card-16">
          <h2>Checked before you see it</h2>
          <p className="muted" style={{ fontSize: 14, lineHeight: 1.55 }}>There is no text to check yet. Approving stays off until the draft can be read.</p>
        </section>
      ) : isLetter ? (
        <section className="card card-pad card-16">
          <h2>Checked before you see it</h2>
          <ul className="checks">
            <CheckItem ok={fb.ok} title={fb.ok === false ? "Some ₹ figures don't match the audit" : "Every ₹ figure matches the audit"} sub={v && v.unavailable ? "The check isn't available on this launcher" : `${fb.text.replace(" match", "")} found in the audit`} />
            <CheckItem ok={live ? !missing.length : null} title={missing.length ? "Something required is missing" : "Required facts present"} sub={missing.length ? missing.join(", ") : "Claim number, amounts, clause, deadline"} />
            <CheckItem ok={live ? !promises.length : null} title={promises.length ? "Wording to look at" : "No promises or threats"} sub={promises.length ? promises.join(", ") : "Language check passed"} />
            {verdict ? <CheckItem ok={row.verdict === "underpaid" || a.tool_name !== "submit_grievance"} title="Allowed for this claim" sub={`Audit says ${verdict.toLowerCase()}`} /> : null}
          </ul>
        </section>
      ) : null}
      <section className="card card-pad card-16" style={{ gap: 10, fontSize: 14 }}>
        <h2>What approving does</h2>
        <p className="muted" style={{ lineHeight: 1.55 }}>
          {APPROVING_DOES[a.tool_name] || "Lets the agent make this change to your claim's files. Nothing is sent to anyone."}
        </p>
        {a.case_id ? (
          <Link to={`/claims/${a.case_id}`} style={{ fontWeight: 600, fontSize: 13 }}>
            Back to the audit
          </Link>
        ) : null}
      </section>
    </aside>
  );
}
