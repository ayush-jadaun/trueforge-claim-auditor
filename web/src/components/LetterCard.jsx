import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, MAX_MESSAGE } from "../lib/api.js";
import { useAppData, approvalId } from "../lib/appdata.jsx";
import { LETTER_TOOLS, ONE_BY_ONE_NOTE, TRUST_MINUTES, VERIFY_KIND, kindLabel, recipient, redraftLine, verifyExtra } from "../lib/labels.js";
import { clockTime, count, inr } from "../lib/format.js";
import { tf } from "../tf/index.js";
import { Check, Icon } from "./Icons.jsx";
import { AutoTextarea, MoneyText } from "./ui.jsx";

const cache = new Map();

/** POST /api/verify for a letter (cached per text). null while loading or when the endpoint isn't there. */
export function useVerify(caseId, text, tool, extra = null) {
  const kind = VERIFY_KIND[tool];
  const key = `${caseId}|${kind}|${extra ? JSON.stringify(extra) : ""}|${text}`;
  const [res, setRes] = useState(() => cache.get(key) || null);
  useEffect(() => {
    if (!caseId || !text || !kind) return undefined;
    if (cache.has(key)) {
      setRes(cache.get(key));
      return undefined;
    }
    let live = true;
    api
      .verify(caseId, text, kind, extra)
      .then((r) => {
        cache.set(key, r);
        if (live) setRes(r);
      })
      .catch(() => live && setRes({ unavailable: true }));
    return () => {
      live = false;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return res;
}

export function badFigures(v) {
  return (v && Array.isArray(v.bad_figures) ? v.bad_figures : []).map((b) => (typeof b === "object" ? b.value ?? b.figure ?? b.amount : b)).filter((x) => x !== undefined);
}

export function figuresBadge(v) {
  if (!v) return { ok: null, text: "Checking figures…" };
  if (v.unavailable) return { ok: null, text: "Figures not checked here" };
  const total = v.figures_total ?? v.figures_checked ?? 0;
  const ok = v.figures_ok ?? total - badFigures(v).length;
  return { ok: ok === total, text: `${ok} of ${total} figures match` };
}

/** Longest deny reason the launcher accepts (claimaudit/webapi.py MAX_REASON). */
export const MAX_REASON = 2000;

/** Deny reason for an edited letter: the edited text itself if it fits, otherwise a plain redraft request. */
export function editReason(text, note = "") {
  const exact = `Use exactly this text: ${String(text).trim()}`;
  if (exact.length <= MAX_REASON) return exact;
  const ask = note.trim() ? `Please redraft the letter. ${note.trim()}` : "Please redraft the letter with the changes I asked for.";
  return ask.slice(0, MAX_REASON);
}

export function letterText(a) {
  const args = (a && a.arguments) || {};
  return String(args.text ?? args.letter ?? args.body ?? "");
}

/** Approve / deny with busy + error state; refreshes the inbox afterwards. */
export function useDecision(approval, { onDone } = {}) {
  const { reloadApprovals, tfOk, config } = useAppData();
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null);
  const run = async (kind, reason, opts = {}) => {
    setBusy(kind);
    setError(null);
    try {
      const r = kind === "approve" ? await tf.approve(approval, opts.trust ? { trustMinutes: TRUST_MINUTES } : undefined) : await tf.deny(approval, reason);
      const result = { kind, reason: reason || "", trusted_until: (r && r.trusted_until) || null, trust_error: (r && r.trust_error) || null };
      setDone(result);
      reloadApprovals();
      if (onDone) onDone(kind, result);
    } catch (e) {
      const s = e?.statusCode ?? e?.status;
      setError(s === 409 ? "This was already decided." : s === 403 ? "TrueForge only lets the session's creator decide this one." : e?.message || "Couldn't send your decision");
    } finally {
      setBusy(null);
    }
  };
  const tfBase = (config && config.trueforge_url) || "http://localhost:8790";
  return {
    busy,
    error,
    done,
    readOnly: tfOk === false,
    sessionUrl: approval ? `${tfBase.replace(/\/$/, "")}/sessions/${approval.session_id}` : null,
    approve: (opts) => run("approve", undefined, opts),
    deny: (reason) => run("deny", reason),
  };
}

/** "Don't ask again for this tool for 10 minutes" (record-keeping tools) or the one-by-one note (sending tools). */
export function TrustControl({ approval, checked, onChange, disabled }) {
  if (!approval) return null;
  if (!approval.trustable) {
    return LETTER_TOOLS.has(approval.tool_name) ? <span className="trust-note">{ONE_BY_ONE_NOTE}</span> : null;
  }
  return (
    <label className="trust-box">
      <input type="checkbox" checked={!!checked} onChange={(e) => onChange(e.target.checked)} disabled={disabled} />
      <span>
        Don't ask again for this tool for {TRUST_MINUTES} minutes
        <span className="trust-note" style={{ display: "block" }}>Only for saving what was read from your files. {ONE_BY_ONE_NOTE}</span>
      </span>
    </label>
  );
}

/** What happened after a decision: "Trusted until 14:32", or why the trust rule wasn't set. */
export function trustText(done) {
  if (!done || done.kind !== "approve") return "";
  if (done.trusted_until) return `Trusted until ${clockTime(done.trusted_until)}`;
  if (done.trust_error) return `Approved this one; the ${TRUST_MINUTES}-minute rule wasn't set (${done.trust_error}).`;
  return "";
}

function Paragraphs({ text, bad, max }) {
  const paras = String(text || "").split(/\n{2,}/).map((p) => p.trim()).filter(Boolean);
  const shown = max ? paras.slice(0, max) : paras;
  return shown.map((p, i) => (
    <p key={i} style={i === 0 && /^(grievance|subject|re)\b/i.test(p) ? { fontWeight: 600 } : undefined}>
      <MoneyText text={p} fig bad={bad} />
    </p>
  ));
}

/** The approval card in the chat (Web-Assistant). state: pending | sent | denied */
export default function LetterCard({ approval, policy, state = "pending", reference, reason, asked, compact = true }) {
  const text = letterText(approval);
  const isLetter = LETTER_TOOLS.has(approval.tool_name);
  const v = useVerify(approval.case_id || approval.arguments?.case_id, isLetter ? text : "", approval.tool_name, verifyExtra(approval));
  const subject = approval.tool_name === "send_email" ? String(approval.arguments?.subject || "").trim() : "";
  const d = useDecision(approval);
  const [mode, setMode] = useState(null); // null | deny | edit
  const [denyText, setDenyText] = useState("");
  const [edited, setEdited] = useState(text);
  const [note, setNote] = useState("");
  const [trust, setTrust] = useState(false);
  const rc = recipient(approval, policy);
  const fb = figuresBadge(v);
  const bad = badFigures(v);
  const effective = state !== "pending" || !d.done ? state : d.done.kind === "approve" ? "sending" : "denied";

  const head =
    effective === "sent" ? `Sent${reference ? ` · ref ${reference}` : ""}` : effective === "sending" ? "Approved — sending now" : effective === "denied" ? "Not sent" : "Ready to send — needs your OK";
  const cls = effective === "sent" || effective === "sending" ? "letter sent" : effective === "denied" ? "letter denied" : "letter";
  const paras = text.split(/\n{2,}/).filter((p) => p.trim()).length;
  const disabled = !!d.busy || d.readOnly;

  return (
    <div className={`${cls} fade-in`}>
      <div className="letter-head">
        <span className="st">
          <span className="dot" style={{ background: "currentColor" }} />
          {head}
        </span>
        <span className="to">{isLetter ? `To ${rc.to} · ${rc.role}` : kindLabel(approval)}</span>
      </div>
      <div className="letter-body">
        {isLetter ? (
          <>
            {subject ? (
              <p className="letter-subject">
                <span>Subject</span>
                {subject}
              </p>
            ) : null}
            <Paragraphs text={text} bad={bad} max={compact ? 3 : 0} />
            {compact && paras > 3 ? (
              <Link to={`/approvals/${encodeURIComponent(approvalId(approval))}`} className="link" style={{ alignSelf: "flex-start" }}>
                Read the full letter
              </Link>
            ) : null}
          </>
        ) : (
          <ArgsSummary approval={approval} />
        )}
      </div>
      {isLetter ? (
        <div className="letter-checks">
          <span>
            {fb.ok === false ? <Icon name="warn" size={13} stroke="var(--cut)" /> : <Check size={13} width={3} />}
            {fb.text}
          </span>
          {v && !v.unavailable ? (
            <span>
              {(v.missing || []).length ? <Icon name="warn" size={13} stroke="var(--cut)" /> : <Check size={13} width={3} />}
              {(v.missing || []).length ? `Missing: ${v.missing.join(", ")}` : "Required facts included"}
            </span>
          ) : null}
          <span>
            <Check size={13} width={3} />
            Sent once only
          </span>
        </div>
      ) : null}
      {effective === "denied" && (reason || (d.done && d.done.reason)) ? (
        <div className="reason-box" style={{ fontSize: 13, color: "var(--muted)" }} role="status">
          {asked || (d.done && d.done.reason) ? redraftLine(reason || d.done.reason) : reason}
        </div>
      ) : null}
      {(effective === "sending" || effective === "sent") && trustText(d.done) ? (
        <div className="reason-box" style={{ fontSize: 13, color: d.done.trusted_until ? "var(--teal-ink)" : "var(--muted)" }} role="status">
          {trustText(d.done)}
        </div>
      ) : null}
      {effective === "pending" ? (
        <>
          {mode === "deny" ? (
            <div className="reason-box">
              <label className="field">
                <span>
                  Why not? The agent will redraft <span className="hint">(optional)</span>
                </span>
                <textarea className="textarea" rows={2} maxLength={MAX_REASON} value={denyText} onChange={(e) => setDenyText(e.target.value)} placeholder="e.g. mention I was in ICU for one night" autoFocus />
              </label>
              <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
                <span className="count-note" style={{ marginRight: "auto" }}>
                  {denyText.length > MAX_MESSAGE ? `${denyText.length}/${MAX_REASON}` : ""}
                </span>
                <button className="btn btn-outline btn-sm" onClick={() => setMode(null)} disabled={disabled}>
                  Cancel
                </button>
                <button className="btn btn-danger btn-sm" onClick={() => d.deny(denyText.trim())} disabled={disabled}>
                  {d.busy === "deny" ? "Sending…" : denyText.trim() ? "Don't send, redraft" : "Don't send"}
                </button>
              </div>
            </div>
          ) : null}
          {mode === "edit" ? (
            <div className="reason-box">
              <label className="field">
                Edit the letter
                <textarea className="textarea" rows={10} value={edited} onChange={(e) => setEdited(e.target.value)} />
              </label>
              {editReason(edited).startsWith("Use exactly") ? null : (
                <label className="field">
                  Long edits can't be passed on word for word, so the agent will redraft. Say what should change:
                  <AutoTextarea maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. add that I was in the ICU for one night" />
                </label>
              )}
              <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
                <button className="btn btn-outline btn-sm" onClick={() => setMode(null)} disabled={disabled}>
                  Cancel
                </button>
                <button className="btn btn-primary btn-sm" onClick={() => d.deny(editReason(edited, note))} disabled={disabled || edited.trim() === text.trim()}>
                  {d.busy === "deny" ? "Sending…" : "Ask for this version"}
                </button>
              </div>
            </div>
          ) : null}
          <div className="letter-trust">
            <TrustControl approval={approval} checked={trust} onChange={setTrust} disabled={disabled} />
          </div>
          <div className="letter-actions">
            {d.readOnly ? (
              <span className="note">
                TrueForge isn't reachable on :8790, so this is read-only. <a href={d.sessionUrl} target="_blank" rel="noreferrer">Approve in TrueForge</a>
              </span>
            ) : d.error ? (
              <span className="note err">
                {d.error}{" "}
                <a href={d.sessionUrl} target="_blank" rel="noreferrer">
                  Approve in TrueForge
                </a>
              </span>
            ) : null}
            <button className="btn btn-danger btn-md" onClick={() => setMode(mode === "deny" ? null : "deny")} disabled={disabled} aria-expanded={mode === "deny"}>
              Don't send
            </button>
            {isLetter ? (
              <button className="btn btn-outline btn-md" onClick={() => setMode(mode === "edit" ? null : "edit")} disabled={disabled} aria-expanded={mode === "edit"}>
                Edit
              </button>
            ) : null}
            <button className="btn btn-primary btn-md" onClick={() => d.approve({ trust: trust && approval.trustable })} disabled={disabled}>
              <Icon name="check" size={15} width={2.6} />
              {d.busy === "approve" ? "Sending…" : isLetter ? "Approve & send" : "Approve"}
            </button>
          </div>
        </>
      ) : null}
    </div>
  );
}

/** Non-letter approvals (save bill, set category, save policy pack): key facts, never raw JSON. */
export function ArgsSummary({ approval }) {
  const a = approval.arguments || {};
  const rows = [];
  if (a.case_id) rows.push(["Claim", a.case_id]);
  if (a.policy_id) rows.push(["Policy", a.policy_id]);
  if (a.row !== undefined) rows.push(["Bill row", String(a.row)]);
  if (a.category) rows.push(["Category", String(a.category).replace(/_/g, " ")]);
  if (typeof a.is_accident === "boolean") rows.push(["Your answer", a.is_accident ? "Yes, it was an accident" : "No, it was not an accident"]);
  if (Array.isArray(a.rows)) rows.push(["Rows to save", count(a.rows.length)]);
  else if (a.row_count !== undefined && a.row_count !== null) rows.push(["Rows to save", count(a.row_count)]);
  if (a.rows_total !== undefined && a.rows_total !== null) rows.push(["Total", inr(a.rows_total)]);
  if (a.file) rows.push(["File", a.file]);
  if (a.amount !== undefined) rows.push(["Amount", inr(a.amount)]);
  const meta = (
    <div className="doc-meta" style={{ padding: 0, border: 0 }}>
      {rows.length ? rows.map(([k, val]) => <FragmentRow key={k} k={k} v={val} />) : <span className="muted" style={{ gridColumn: "1 / -1" }}>The agent wants to {kindLabel(approval).toLowerCase()}.</span>}
    </div>
  );
  if (approval.tool_name !== "save_extracted_bill") return meta;
  return (
    <>
      {meta}
      <BillPreview caseId={approval.case_id || a.case_id} reviewId={a.review_id} />
    </>
  );
}

/** The rows the server read from bill.pdf, which is exactly what approving saves. */
function BillPreview({ caseId, reviewId }) {
  const [bill, setBill] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    setBill(null);
    setFailed(false);
    if (caseId) api.billPreview(caseId).then((r) => live && setBill(r)).catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [caseId]);
  if (failed) return <span className="muted">Couldn't show the rows here. Open the PDF before approving.</span>;
  if (!bill) return <span className="muted">Loading the rows…</span>;
  return (
    <>
      {reviewId && bill.review_id !== reviewId ? (
        <span role="alert" style={{ color: "var(--cut)" }}>The bill changed after the agent read it. Don't approve; ask it to read the bill again.</span>
      ) : null}
      <div className="bill-preview">
        <table className="t tight">
          <thead>
            <tr>
              {["Row", "Item", "Date", "Qty", "Rate", "Amount"].map((h, i) => (
                <th key={h} scope="col" className={i > 2 ? "r" : undefined}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {bill.rows.map((r) => (
              <tr key={r.row}>
                <td className="money dim">{r.row}</td>
                <td className="break">{r.description}</td>
                <td className="money" style={{ whiteSpace: "nowrap" }}>{r.date}</td>
                <td className="money r">{r.qty}</td>
                <td className="money r">{inr(r.rate)}</td>
                <td className="money r">{inr(r.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function FragmentRow({ k, v }) {
  return (
    <>
      <span className="k">{k}</span>
      <span>{v}</span>
    </>
  );
}
