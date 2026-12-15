import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, MAX_MESSAGE } from "../lib/api.js";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { useDocumentTitle, useLoad } from "../lib/hooks.js";
import { claimToAudit } from "../lib/cases.js";
import { inr, plural, seconds, clauseNumber, stripCaseContext } from "../lib/format.js";
import { CUT, RUN_PILL, VERDICT, kindLabel, stepLabel } from "../lib/labels.js";
import { tf } from "../tf/index.js";
import { BotAvatar, Check, Icon } from "../components/Icons.jsx";
import { ErrorNote, FileBadge, MoneyText, Pill, RichText, Skeleton, Spinner } from "../components/ui.jsx";
import LetterCard, { letterText } from "../components/LetterCard.jsx";
import QuestionCard from "../components/QuestionCard.jsx";
import { StatusBanners } from "../App.jsx";

const ACTIVE = new Set(["queued", "running", "waiting_approval", "waiting_answer"]);
const NOTICE_MS = 10_000;

// A model-switch notice ("Model 1 failed …, switched to Model 2") hides itself NOTICE_MS after it appears. The caller
// keys it by run and notice count, so a new notice mounts a fresh banner that shows for its own 10 s.
function NoticeBanner({ text }) {
  const [shown, setShown] = useState(true);
  useEffect(() => {
    const t = setTimeout(() => setShown(false), NOTICE_MS);
    return () => clearTimeout(t);
  }, []);
  if (!shown) return null;
  return (
    <div className="banner warn" role="status">
      <Icon name="warn" size={14} />
      <span className="grow">{text}</span>
    </div>
  );
}
const FOLLOW_UPS = ["What if they refuse?", "Which room should I pick next time?"];

// Policy chats: a tile per policy, a greeting when one is picked, and starter questions. Each starter is worded so the
// launcher's policy context steers the agent to one tool (search_policy / room_limits / explain / get_policy / scan_policy).
const POLICY_EMOJI = { basic: "🛡️", plus: "✨", senior: "👵", trap: "⚠️" };
const POLICY_PROMPTS = [
  { emoji: "📋", text: "Give me a short summary of this policy" },
  { emoji: "🛏️", text: "Which hospital room can I pick without a deduction?" },
  { emoji: "👁️", text: "Is cataract surgery covered, and is there a waiting period?" },
  { emoji: "💸", text: "Is there a co-pay, and what does co-pay mean?" },
  { emoji: "📄", text: "Which documents do I need to file a claim?" },
  { emoji: "⚖️", text: "Are any clauses unfair or against IRDAI rules?" },
];
const POLICY_FOLLOW_UPS = ["What is not covered?", "Explain proportionate deduction", "Are any clauses against IRDAI rules?"];

// The label of a choice button, shown in place of its longer instruction once sent.
function labelStore(sid) {
  const key = `bimaaudit.labels.${sid}`;
  return {
    get() {
      try {
        return JSON.parse(sessionStorage.getItem(key) || "{}");
      } catch {
        return {};
      }
    },
    set(instruction, label) {
      const m = this.get();
      m[instruction] = label;
      sessionStorage.setItem(key, JSON.stringify(m));
    },
  };
}

/** tool names out of the launcher's step texts ("calling get_claim, audit_claim") */
export function stepsFromRunEvents(events) {
  const out = [];
  for (const e of events || []) {
    const m = String(e.text || "").match(/^calling (.+)$/);
    if (m) for (const name of m[1].split(",").map((s) => s.trim()).filter(Boolean)) out.push({ id: `${e.t}-${name}`, tool: name, done: true, args: {} });
  }
  return out;
}

function caseFromView(view) {
  for (const t of (view && view.turns) || []) for (const s of t.steps) if (s.args && s.args.case_id) return s.args.case_id;
  for (const a of (view && view.pending) || []) if (a.arguments && a.arguments.case_id) return a.arguments.case_id;
  return null;
}

export default function Assistant() {
  const { runId, sessionId } = useParams();
  const [sp] = useSearchParams();
  const navigate = useNavigate();
  const { tfOk, launcherOk, reloadApprovals, reloadSessions } = useAppData();
  const rows = useClaimRows();

  // ---- the launcher run (first message + model fallback)
  const [run, setRun] = useState(null);
  const [runError, setRunError] = useState(null);
  useEffect(() => {
    setRun(null);
    setRunError(null);
    if (!runId) return undefined;
    let stop = false;
    let t = null;
    const tick = async () => {
      try {
        const r = await api.run(runId);
        if (stop) return;
        setRun(r);
        if (ACTIVE.has(r.state)) t = setTimeout(tick, 1500);
      } catch (e) {
        if (!stop) setRunError(e);
        if (!stop && e.status === 0) t = setTimeout(tick, 4000);
      }
    };
    tick();
    return () => {
      stop = true;
      clearTimeout(t);
    };
  }, [runId]);

  const sid = (run && run.session_id) || sp.get("s") || sessionId || null;

  // ---- the TrueForge session (all turns, steps, approvals)
  const [view, setView] = useState(null);
  const [viewError, setViewError] = useState(null);
  useEffect(() => {
    setView(null);
    setViewError(null);
    if (!sid) return undefined;
    return tf.followSession(sid, (v) => (setView(v), setViewError(null)), { onError: setViewError });
  }, [sid]);

  // ---- which policy (a policy chat has no claim)
  const policiesLoad = useLoad(() => api.policies(), []);
  const policies = policiesLoad.data || [];
  // The start page opens on the policy cards; a link from a claim (/?case=…) opens on the claim list instead.
  const [homeMode, setHomeMode] = useState(sp.get("case") ? "claims" : "policies");
  const [pickedPolicy, setPickedPolicy] = useState(""); // set only after "Yes" in the confirm pop-up
  const [confirming, setConfirming] = useState(null); // the policy whose card was clicked
  useEffect(() => {
    if (runId || sessionId) {
      setPickedPolicy("");
      setConfirming(null);
    } else setHomeMode(sp.get("case") ? "claims" : "policies");
  }, [runId, sessionId, sp.get("case")]); // eslint-disable-line react-hooks/exhaustive-deps
  const policyId = (run && run.policy_id) || sp.get("policy") || (!runId && !sid ? pickedPolicy : "") || "";
  const policyMeta = policies.find((p) => p.id === policyId) || null;
  const policyName = (policyMeta && policyMeta.name.replace(/^Synthetic /, "")) || policyId;
  const onCards = !runId && !sid && homeMode === "policies" && !pickedPolicy;

  // ---- which claim
  const [picked, setPicked] = useState(sp.get("case") || "");
  const caseId = policyId || (!runId && !sid && homeMode === "policies") ? "" : (run && run.case_id) || sp.get("case") || caseFromView(view) || (!runId && !sid ? picked : "") || "";
  useEffect(() => {
    if (!runId && !sid && !picked && rows.length) setPicked((rows.find((r) => r.stage !== "resolved") || rows[0]).case_id);
  }, [rows, runId, sid, picked]);

  // ---- the audit result: refreshed whenever a tool finishes or the run changes state
  const doneSteps = view && view.turns ? view.turns.reduce((n, t) => n + t.steps.filter((s) => s.done).length, 0) : 0;
  const result = useLoad(() => (caseId ? api.result(caseId) : null), [caseId, doneSteps, run && run.state, view && view.pending.length]);
  const res = result.data || null;
  const plain = res && res.plain;
  const row = rows.find((r) => r.case_id === caseId) || null;

  const pending = (view && view.pending) || [];
  const questions = (view && view.questions) || [];
  useEffect(() => {
    reloadApprovals();
    reloadSessions();
  }, [pending.length, questions.length, run && run.state]); // eslint-disable-line react-hooks/exhaustive-deps

  const chatMode = !!(runId || sid);
  const title = chatMode ? (policyId ? `Policy · ${policyName}` : `Audit ${(row && row.claim_id) || caseId || "chat"}`) : pickedPolicy ? `Chat · ${policyName}` : onCards ? "Your policies" : "New chat";
  useDocumentTitle(title);

  // ---- sending
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState(null);
  const [optimistic, setOptimistic] = useState(null);
  const turnsCount = view && view.turns ? view.turns.length : 0;
  useEffect(() => setOptimistic(null), [turnsCount]);
  const labels = useMemo(() => labelStore(sid || "new"), [sid]);

  const lastTurn = view && view.turns ? view.turns[view.turns.length - 1] : null;
  const working = (run && (run.state === "queued" || run.state === "running")) || (lastTurn && lastTurn.status === "running") || !!optimistic;
  const readOnly = chatMode && tfOk === false;
  const asking = questions.length > 0;
  const canSend = !sending && !working && !pending.length && !asking && !readOnly && (chatMode ? !!sid : homeMode === "policies" ? !!pickedPolicy : !!picked);

  async function send(text, label) {
    const msg = String(text || "").replace(/\s+/g, " ").trim();
    setSendError(null);
    if (!chatMode) {
      if (homeMode === "policies" ? !pickedPolicy : !picked) return;
      if (msg.length > MAX_MESSAGE) {
        setSendError(new Error(`Keep it under ${MAX_MESSAGE} characters`));
        return;
      }
      setSending(true);
      try {
        const r = homeMode === "policies"
          ? await api.startPolicyRun(pickedPolicy, msg || POLICY_PROMPTS[0].text)
          : await api.startRun(picked, msg || `Audit claim ${picked}`);
        setDraft("");
        navigate(`/chat/${r.run_id}`);
      } catch (e) {
        if (e.status === 409 && e.body && e.body.run) navigate(`/chat/${e.body.run.run_id}`);
        else setSendError(e);
      } finally {
        setSending(false);
      }
      return;
    }
    // The run failed (all models stalled or errored): its session is dead, and a message sent there would reach the
    // model without the selected claim. Start a fresh run for the same claim instead (launcher fallback + claim context).
    // Asking to audit a different claim also starts a fresh run, so the screen and the agent stay on the same claim.
    const other = claimToAudit(msg, rows, caseId);
    const restart = other || (run && run.state === "failed" && run.case_id);
    const restartPolicy = !other && run && run.state === "failed" && !run.case_id && run.policy_id;
    if ((restart || restartPolicy) && msg) {
      setSending(true);
      try {
        const r = restart ? await api.startRun(restart, msg) : await api.startPolicyRun(restartPolicy, msg);
        setDraft("");
        navigate(`/chat/${r.run_id}`);
      } catch (e) {
        if (e.status === 409 && e.body && e.body.run) navigate(`/chat/${e.body.run.run_id}`);
        else setSendError(e);
      } finally {
        setSending(false);
      }
      return;
    }
    if (!msg || !sid) return;
    if (msg.length > MAX_MESSAGE) {
      setSendError(new Error(`Keep it under ${MAX_MESSAGE} characters`));
      return;
    }
    setSending(true);
    if (label) labels.set(msg, label);
    try {
      // TrueForge fixes tools and model at session creation. Keep contextual audit
      // follow-ups in place; change sessions for a new task or calculator result.
      if (run?.task && (caseId || policyId)) {
        const { task } = await api.routeTask(msg, policyId);
        if (task !== run.task || task === "arithmetic") {
          const next = policyId ? await api.startPolicyRun(policyId, msg) : await api.startRun(caseId, msg);
          setDraft("");
          navigate(`/chat/${next.run_id}`);
          return;
        }
      }
      setOptimistic(label || msg);
      await tf.sendMessage(sid, msg);
      setDraft("");
    } catch (e) {
      setOptimistic(null);
      setSendError(e);
    } finally {
      setSending(false);
    }
  }

  async function retry() {
    try {
      const r = await api.retryRun(runId);
      navigate(`/chat/${r.run_id}`);
    } catch (e) {
      setSendError(e);
    }
  }

  const pill = asking || (!view && run && run.state === "waiting_answer")
    ? RUN_PILL.waiting_answer
    : pending.length
    ? { label: "Waiting for you", tone: "warn" }
    : working
      ? { label: "Working", tone: "neutral" }
      : res && res.actions && res.actions.some((a) => a.kind === "insurer")
        ? { label: "Grievance sent", tone: "ok" }
        : run && run.state === "failed"
          ? RUN_PILL.failed
          : plain
            ? { label: "Audit done", tone: "ok" }
            : null;

  return (
    <>
      <section className="chat" aria-label="Chat">
        <StatusBanners />
        <header className="chat-head">
          <div className="row" style={{ gap: 10, minWidth: 0 }}>
            <h1>{title}</h1>
            {chatMode && pill ? <Pill tone={pill.tone}>{pill.label}</Pill> : null}
          </div>
          {caseId ? (
            <div className="row" style={{ gap: 8 }}>
              <Link className="btn btn-outline btn-sm" style={{ height: 34, borderRadius: 9 }} to={`/claims/${caseId}`}>
                Full audit
              </Link>
              {plain && plain.policy ? (
                <Link className="btn btn-outline btn-sm" style={{ height: 34, borderRadius: 9 }} to={`/policy/${plain.policy.id}?case=${caseId}`}>
                  Policy
                </Link>
              ) : null}
            </div>
          ) : chatMode && policyId ? (
            <Link className="btn btn-outline btn-sm" style={{ height: 34, borderRadius: 9 }} to={`/policy/${policyId}`}>
              Read the policy
            </Link>
          ) : null}
        </header>
        {run && run.notices && run.notices.length ? (
          <NoticeBanner key={`${run.run_id}:${run.notices.length}`} text={run.notices[run.notices.length - 1]} />
        ) : null}
        {chatMode && tfOk === false ? (
          <div className="banner warn" role="status">
            <span className="grow">TrueForge isn't reachable on :8790, so the chat is read-only.</span>
          </div>
        ) : null}

        <div className="chat-scroll">
          <div className={`chat-col${onCards ? " wide" : ""}`}>
            {!chatMode ? (
              homeMode === "policies" ? (
                pickedPolicy ? (
                  <PolicyGreeting policy={policyMeta} onPrompt={(q) => send(q)} canSend={canSend} />
                ) : (
                  <PolicyCards policies={policies} loading={policiesLoad.loading} error={policiesLoad.error} offline={launcherOk === false} onPick={setConfirming} onClaims={() => setHomeMode("claims")} />
                )
              ) : (
                <Welcome rows={rows} picked={picked} setPicked={setPicked} offline={launcherOk === false} onPolicies={() => setHomeMode("policies")} />
              )
            ) : runError && runError.status === 404 && !sid ? (
              <div className="empty">
                <b>This chat isn't on the launcher any more</b>
                <span>The launcher keeps runs in memory, so a restart forgets them. The claim and its audit are still here.</span>
                <Link to="/" className="btn btn-primary btn-sm">
                  New chat
                </Link>
              </div>
            ) : (
              <Transcript run={run} view={view} viewError={viewError} res={res} plain={plain} resultLoading={result.loading} labels={labels.get()} optimistic={optimistic} onChoice={(n) => send(n.instruction, n.label)} canChoose={canSend} onRetry={retry} readOnly={readOnly} />
            )}
          </div>
        </div>

        {confirming ? (
          <ConfirmChat
            policy={confirming}
            onNo={() => setConfirming(null)}
            onYes={() => {
              setPickedPolicy(confirming.id);
              setConfirming(null);
              setDraft("");
              setSendError(null);
            }}
          />
        ) : null}

        <div className="composer-wrap" hidden={onCards}>
          <div className="composer-col">
            {chatMode ? (
              <div className="chips">
                {(policyId ? POLICY_FOLLOW_UPS : FOLLOW_UPS).map((q) => (
                  <button key={q} className="chip-btn" disabled={!canSend} onClick={() => send(q)}>
                    {q}
                  </button>
                ))}
                <button className="chip-btn" onClick={() => navigate("/")}>
                  {policyId ? "Ask about another policy" : "Check another claim"}
                </button>
              </div>
            ) : null}
            <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault();
                send(draft);
              }}
            >
              <label htmlFor="ask" className="sr">
                Message the assistant
              </label>
              <textarea
                id="ask"
                rows={1}
                value={draft}
                maxLength={MAX_MESSAGE}
                placeholder={
                  chatMode
                    ? asking
                      ? "Answer the question above"
                      : pending.length
                        ? "Decide on the letter above first…"
                        : policyId
                          ? "Ask anything about your policy…"
                          : "Ask anything about your claim…"
                    : pickedPolicy
                      ? "Ask about this policy, or pick a suggestion above…"
                      : "Tell me what's wrong with this claim, or just press send…"
                }
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    if (canSend) send(draft);
                  }
                }}
                disabled={readOnly || asking}
              />
              <div className="composer-bar">
                <div className="row" style={{ gap: 6 }}>
                  {chatMode ? (
                    policyId ? (
                      <span className="claim-chip">Policy · {policyName}</span>
                    ) : caseId ? (
                      <span className="claim-chip">Claim · {(row && row.claim_id) || caseId}</span>
                    ) : null
                  ) : pickedPolicy ? (
                    <span className="claim-chip">
                      Policy · {policyName}
                      <button type="button" aria-label="Back to policies" onClick={() => setPickedPolicy("")} style={{ border: 0, background: "transparent", cursor: "pointer", color: "var(--muted)", padding: 0 }}>
                        ✕
                      </button>
                    </span>
                  ) : (
                    <label className="claim-chip">
                      Claim ·
                      <select aria-label="Claim" value={picked} onChange={(e) => setPicked(e.target.value)}>
                        {rows.map((r) => (
                          <option key={r.case_id} value={r.case_id}>
                            {r.claim_id && r.claim_id !== r.case_id ? `${r.claim_id} (${r.case_id})` : r.case_id}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  {draft.length > 200 ? (
                    <span className="count-note">
                      {draft.length}/{MAX_MESSAGE}
                    </span>
                  ) : null}
                </div>
                <button type="submit" className="send-btn" aria-label="Send" disabled={!canSend || (chatMode && !draft.trim())}>
                  {sending ? <span className="spin" /> : <Icon name="up" size={16} width={2.4} />}
                </button>
              </div>
            </form>
            <ErrorNote error={sendError} />
            {chatMode && asking ? (
              <span className="composer-note" role="status">
                Answer the question above to continue.
              </span>
            ) : null}
            <span className="composer-note">Every ₹ figure comes from the rules engine, not the AI. Nothing is sent without your OK.</span>
          </div>
        </div>
      </section>
      {policyId ? <PolicyRail policy={policyMeta} policyId={policyId} /> : onCards ? <HowItWorks /> : <Tracker caseId={caseId} res={res} loading={result.loading && !!caseId} row={row} pending={pending} />}
    </>
  );
}

// ------------------------------------------------------------------ new chat
function PolicyGreeting({ policy, onPrompt, canSend }) {
  const name = policy ? policy.name.replace(/^Synthetic /, "") : "";
  return (
    <div className="bot fade-in" key={policy ? policy.id : "none"}>
      <BotAvatar />
      <div className="bot-body">
        <p className="prose">
          Hello, Policyholder 👋
          <br />
          Thank you for choosing <b>{name}</b>{policy && policy.insurer ? ` from ${policy.insurer}` : ""}. I have your policy wording ready 📘. What would you like to know about your cover today? I'll answer from the policy's own clauses and cite each one, so you can check every answer yourself ✅.
        </p>
        <div className="opts" aria-label="Suggested questions">
          <span style={{ fontSize: 14, fontWeight: 600 }}>You may begin with one of these:</span>
          {POLICY_PROMPTS.map((p) => (
            <button key={p.text} type="button" className="opt" disabled={!canSend} onClick={() => onPrompt(p.text)}>
              <span style={{ fontSize: 18, width: 22, textAlign: "center", flex: "none" }}>{p.emoji}</span>
              <span className="grow t1" style={{ fontWeight: 500 }}>
                {p.text}
              </span>
              <Icon name="up" size={14} width={2.2} style={{ transform: "rotate(90deg)", flex: "none", color: "var(--muted)" }} />
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

function PolicyRail({ policy, policyId }) {
  return (
    <aside className="rail" aria-label="Policy">
      <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
        <span className="lbl">This policy</span>
        <span style={{ fontSize: 17, fontWeight: 650 }}>
          {POLICY_EMOJI[policyId] || "📘"} {policy ? policy.name.replace(/^Synthetic /, "") : policyId}
        </span>
        <span style={{ fontSize: 13, color: "var(--muted)" }}>{(policy && policy.insurer) || policyId}</span>
      </div>
      <section>
        <h2>What I can check</h2>
        <span>🔎 Whether something is covered, any exclusion or waiting period</span>
        <span>🛏️ Room and ICU rent limits, and which room to pick</span>
        <span>💸 Co-pay, sub-limits and the documents you need</span>
        <span>⚖️ Clauses you can question under IRDAI rules</span>
        <span>📖 What an insurance term means</span>
      </section>
      <section>
        <h2>Good to know</h2>
        <span className="muted">Every answer comes from the policy's own clauses, with the clause number. This chat only reads your policy; nothing is sent anywhere.</span>
        <Link to={`/policy/${policyId}`} style={{ fontWeight: 600 }}>
          Read the full policy wording
        </Link>
      </section>
    </aside>
  );
}

const ACCENTS = ["#31877c", "#4f63c9", "#b7791f", "#9b4dca", "#c2553a", "#2f7fb5"];

function ShieldMark({ size = 20 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3l7 3v5c0 4.5-3 8.5-7 10-4-1.5-7-5.5-7-10V6l7-3z" />
      <path d="M9 12l2 2 4-4" />
    </svg>
  );
}

function TickMark() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M5 12l5 5L20 7" />
    </svg>
  );
}

function PolicyStatus({ p }) {
  if (p.to_question === undefined) return null;
  return p.to_question ? (
    <span className="pill pill-warn pcard-pill">{plural(p.to_question, "clause")} to question</span>
  ) : (
    <span className="pill pill-ok pcard-pill">No flagged clauses</span>
  );
}

function PolicyFacts({ p }) {
  if (!p.room && !p.copay) return null;
  return (
    <dl className="pcard-facts">
      <div>
        <dt>Room rent</dt>
        <dd>{p.room}</dd>
      </div>
      <div>
        <dt>Co-pay</dt>
        <dd>{p.copay}</dd>
      </div>
      <div>
        <dt>Sub-limits</dt>
        <dd>{p.sub_limits ? p.sub_limits : "None"}</dd>
      </div>
    </dl>
  );
}

function PolicyCards({ policies, loading, error, offline, onPick, onClaims }) {
  return (
    <div className="fade-in pc-page">
      <header className="pc-hero">
        <span className="lbl">Policy assistant</span>
        <h2>Which policy would you like to talk about?</h2>
        <p>Choose a policy to start a conversation. Every answer is drawn from the policy's own clauses, with the clause number, so you can check it yourself.</p>
        <div className="pc-trust">
          <span>
            <TickMark /> Clause-cited answers
          </span>
          <span>
            <TickMark /> Checked against IRDAI rules
          </span>
          <span>
            <TickMark /> Read-only: nothing is sent
          </span>
        </div>
      </header>
      <div className="policy-grid" aria-label="Your policies">
        {policies.length ? (
          policies.map((p, i) => (
            <button key={p.id} type="button" className="pcard" style={{ "--acc": ACCENTS[i % ACCENTS.length] }} onClick={() => onPick({ ...p, accent: ACCENTS[i % ACCENTS.length] })}>
              <span className="pcard-top">
                <span className="pcard-badge">
                  <ShieldMark />
                </span>
                <PolicyStatus p={p} />
              </span>
              <span className="pcard-name">
                <span className="t1">{p.name.replace(/^Synthetic /, "")}</span>
                <span className="t2">{p.insurer || "Imported policy"}</span>
              </span>
              <PolicyFacts p={p} />
              <span className="pcard-foot">
                <span className="muted">{p.wording_pdf ? "Full wording available" : "Rule summary"}</span>
                <span className="go">Start chat →</span>
              </span>
            </button>
          ))
        ) : loading ? (
          <>
            <Skeleton h={250} r={16} />
            <Skeleton h={250} r={16} />
            <Skeleton h={250} r={16} />
          </>
        ) : (
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>{offline
            ? "Your policies will show here once the launcher is running."
            : error
              ? "Couldn't load the policies. Restart the launcher (python -m claimaudit.server) and refresh this page."
              : "No policies found."}</p>
        )}
      </div>
      <div className="pc-alt">
        <span className="grow" style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          <span style={{ fontWeight: 600, fontSize: 14 }}>Already have a settled claim?</span>
          <span className="muted" style={{ fontSize: 13 }}>Audit it line by line against your policy and see if the insurer paid too little.</span>
        </span>
        <button type="button" className="btn btn-outline btn-sm" onClick={onClaims}>
          Audit a claim →
        </button>
      </div>
    </div>
  );
}

function ConfirmChat({ policy, onYes, onNo }) {
  const yes = useRef(null);
  useEffect(() => {
    if (yes.current) yes.current.focus();
  }, []);
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onNo();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onNo]);
  const name = policy.name.replace(/^Synthetic /, "");
  return (
    <div className="modal-backdrop" onClick={onNo}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="confirm-chat-title" style={{ "--acc": policy.accent || "var(--teal)" }} onClick={(e) => e.stopPropagation()}>
        <div className="row" style={{ gap: 12 }}>
          <span className="pcard-badge">
            <ShieldMark />
          </span>
          <span style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <span className="lbl">Start a conversation</span>
            <h2 id="confirm-chat-title">Chat about {name}?</h2>
          </span>
        </div>
        <p className="muted">I'll answer your questions from this policy's own clauses (cover, limits, waiting periods, co-pay and more) and cite each one. This chat only reads the policy; nothing is sent anywhere.</p>
        <PolicyFacts p={policy} />
        <div className="row" style={{ gap: 10, justifyContent: "flex-end", marginTop: 4 }}>
          <button type="button" className="btn btn-outline" onClick={onNo}>
            Not now
          </button>
          <button type="button" className="btn btn-primary" ref={yes} onClick={onYes}>
            Yes, start chat
          </button>
        </div>
      </div>
    </div>
  );
}

function HowItWorks() {
  return (
    <aside className="rail" aria-label="How it works">
      <section>
        <h2>How it works</h2>
        <ol className="pc-steps">
          <li>
            <b>Choose a policy</b>
            <span className="muted">Pick the policy you want to ask about.</span>
          </li>
          <li>
            <b>Confirm</b>
            <span className="muted">Start a chat about that policy.</span>
          </li>
          <li>
            <b>Ask your question</b>
            <span className="muted">Type it, or start with a suggestion.</span>
          </li>
        </ol>
      </section>
      <section>
        <h2>Good to know</h2>
        <span className="muted">Every answer cites the policy clause it comes from. Every ₹ figure comes from the rules engine, not the AI.</span>
      </section>
    </aside>
  );
}

function Welcome({ rows, picked, setPicked, offline, onPolicies }) {
  const list = rows.slice(0, 7);
  return (
    <div className="bot fade-in">
      <BotAvatar />
      <div className="bot-body">
        <p className="prose">
          Hi. I check health-insurance settlements line by line against your policy and IRDAI's rules, and tell you in plain words if the insurer paid too little. <b>Pick a claim</b>, then tell me what's wrong — or just press send.
        </p>
        <div className="opts" role="radiogroup" aria-label="Claim to check">
          {list.length ? (
            list.map((r) => (
              <button key={r.case_id} type="button" className="opt" role="radio" aria-checked={picked === r.case_id} onClick={() => setPicked(r.case_id)}>
                <span className="radio" />
                <span className="grow" style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                  <span className="t1">{r.claim_id || r.case_id}</span>
                  <span className="t2">
                    {r.case_id}
                    {r.policy_name ? ` · ${r.policy_name}` : ""}
                    {r.bill ? ` · ${String(r.bill).toUpperCase()} bill` : ""}
                  </span>
                </span>
                <Pill tone={r.stage === "waiting_for_you" ? "warn" : r.audited ? "ok" : "neutral"}>{r.status_label || (r.audited ? "Audited" : "Not audited")}</Pill>
              </button>
            ))
          ) : offline ? (
            <p className="muted" style={{ fontSize: 13, margin: 0 }}>Your claims will show here once the launcher is running.</p>
          ) : (
            <>
              <Skeleton h={56} r={12} />
              <Skeleton h={56} r={12} />
            </>
          )}
        </div>
        <button type="button" className="btn btn-ghost" style={{ alignSelf: "flex-start", padding: 0, height: 28, fontSize: 14, color: "var(--teal-ink)" }} onClick={onPolicies}>
          ← Back to policies
        </button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ transcript
function Transcript({ run, view, viewError, res, plain, resultLoading, labels, optimistic, onChoice, canChoose, onRetry, readOnly }) {
  let turns;
  if (view && view.turns && view.turns.length) {
    turns = view.turns;
  } else {
    // launcher fallback (or before TrueForge answers): one turn made from the run
    turns = run
      ? [
          {
            id: "run",
            status: run.state === "done" ? "done" : run.state === "failed" ? "error" : run.state.startsWith("waiting") ? "paused" : "running",
            userText: stripCaseContext(run.instruction),
            steps: stepsFromRunEvents(run.events),
            text: run.result_line || "",
            error: run.error,
            startedAt: null,
            endedAt: null,
            approvals: (view && view.pending) || [],
            questions: (view && view.questions) || [],
            synthetic: true,
            stepText: run.step,
          },
        ]
      : [];
  }
  if (!turns.length) {
    return viewError ? <ErrorNote error={viewError} prefix="Couldn't load this chat" /> : <TranscriptSkeleton />;
  }
  // A previous audit for this case must not replace a greeting, calculation or lookup.
  let auditIdx = turns.findIndex((t) => t.steps.some((s) => s.tool === "audit_claim"));
  if (auditIdx < 0 && (!run?.task || run.task === "standard")) auditIdx = 0;
  const files = (plain && plain.facts && plain.facts.files) || [];
  return (
    <>
      {turns.map((t, i) => {
        const last = i === turns.length - 1;
        const showPlain = i === auditIdx && (plain || (resultLoading && t.status !== "running"));
        const user = labels[t.userText] || stripCaseContext(t.userText);
        return (
          <TurnView
            key={t.id}
            turn={t}
            user={user || (i === 0 && run ? stripCaseContext(run.instruction) : "")}
            files={i === 0 ? files : []}
            plain={showPlain ? plain : null}
            plainLoading={showPlain && !plain}
            res={res}
            last={last}
            run={run}
            onChoice={onChoice}
            canChoose={canChoose && last}
            onRetry={onRetry}
            readOnly={readOnly}
          />
        );
      })}
      {optimistic ? (
        <div className="bubble-wrap fade-in">
          <div className="bubble">{optimistic}</div>
        </div>
      ) : null}
      {optimistic ? (
        <div className="bot">
          <BotAvatar />
          <div className="bot-body" style={{ paddingTop: 6, color: "var(--muted)", fontSize: 14 }}>
            <Spinner label="Thinking…" />
          </div>
        </div>
      ) : null}
    </>
  );
}

function TranscriptSkeleton() {
  return (
    <div className="bot" aria-busy="true">
      <BotAvatar />
      <div className="bot-body">
        <Skeleton h={40} r={12} />
        <Skeleton h={14} w="80%" />
        <Skeleton h={14} w="65%" />
        <Skeleton h={120} r={14} />
      </div>
    </div>
  );
}

function stepsSummary(turn, plain) {
  const tools = new Set(turn.steps.map((s) => s.tool));
  const rows = plain && plain.facts && plain.facts.rows;
  const letter = plain && plain.facts && (plain.facts.files || []).some((f) => /settlement/i.test(f));
  let s;
  if (tools.has("audit_claim") && rows) s = `Checked ${rows} bill rows${letter ? " and the insurer's letter" : ""} against your policy`;
  else s = `Ran ${plural(turn.steps.length, "step")}`;
  if (turn.startedAt && turn.endedAt && turn.endedAt > turn.startedAt) s += ` · ${seconds((turn.endedAt - turn.startedAt) / 1000)}`;
  return s;
}

function Steps({ turn, plain }) {
  const [open, setOpen] = useState(false);
  const running = turn.status === "running";
  if (!turn.steps.length && !running) return null;
  const lastStep = turn.steps[turn.steps.length - 1];
  return (
    <div className="steps">
      <button onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="row" style={{ gap: 8 }}>
          {running ? <span className="spin" /> : <Check />}
          {running ? (lastStep ? `${stepLabel(lastStep.tool)}…` : turn.stepText ? `${turn.stepText}…` : "Starting…") : stepsSummary(turn, plain)}
        </span>
        {turn.steps.length ? <span className="steps-toggle">{open ? "Hide steps" : "Show steps"}</span> : null}
      </button>
      {open ? (
        <ol>
          {turn.steps.map((s) => (
            <li key={s.id}>
              {stepLabel(s.tool)} <span className="mono">{s.tool}</span>
              {!s.done && running ? " …" : ""}
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  );
}

function approvalState(a) {
  if (!a.decision) return { state: "pending" };
  if (a.decision.status === "deny") return { state: "denied", reason: a.decision.reason, asked: !!a.decision.reason };
  const r = a.response && typeof a.response === "object" ? a.response : null;
  if (r && r.error) return { state: "denied", reason: `The server refused it: ${r.error}` };
  if (r && (r.reference || r.submitted || r.filed || r.sent || r.already_sent)) return { state: "sent", reference: r.reference };
  return { state: "sent" };
}

const TURN_ENDED = new Set(["done", "cancelled", "error"]);

/** The agent's question as a bot bubble: its lead-in, the question text, then the answer options. */
function QuestionPrompt({ q, answered, open, readOnly, onAnswered }) {
  const lead = q.intro && q.intro !== q.question ? q.intro : "";
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {lead ? <p className="prose">{lead}</p> : null}
      <p className="prose" style={{ fontWeight: 600 }}>
        {q.question || "The assistant has a question for you."}
      </p>
      {open || answered !== null ? (
        <QuestionCard q={q} answered={answered} readOnly={readOnly} onAnswered={onAnswered} />
      ) : (
        <p className="prose muted">The assistant moved on without an answer.</p>
      )}
    </div>
  );
}

function TurnView({ turn, user, files, plain, plainLoading, res, last, run, onChoice, canChoose, onRetry, readOnly }) {
  const [showFull, setShowFull] = useState(false);
  const [localAnswers, setLocalAnswers] = useState({});
  const policy = plain && plain.policy;
  const approvals = turn.approvals || [];
  const questions = turn.questions || [];
  const hasPending = approvals.some((a) => !a.decision);
  const answerOf = (q) => (q.answer !== null && q.answer !== undefined ? q.answer : localAnswers[q.tool_call_id] ?? null);
  const turnEnded = TURN_ENDED.has(turn.status);
  const hasOpenQuestion = questions.some((q) => answerOf(q) === null && !turnEnded);
  const showChoices = !!(plain && last && !hasPending && !hasOpenQuestion && turn.status !== "running" && plain.next && plain.next.length && !(res && res.actions && res.actions.some((x) => x.kind === "insurer")));
  const restEl = (
    <>
      {plain ? <PlainAnswer plain={plain} caseId={res && res.case_id} /> : plainLoading ? <Skeleton h={110} r={14} /> : null}
      {turn.text && !approvals.length ? (
        plain ? (
          <div>
            <button className="btn btn-ghost" style={{ height: 28, padding: 0, fontSize: 13 }} onClick={() => setShowFull(!showFull)} aria-expanded={showFull}>
              {showFull ? "Hide the assistant's full reply" : "Show the assistant's full reply"}
            </button>
            {showFull ? <RichText text={turn.text} /> : null}
          </div>
        ) : (
          <RichText text={turn.text} />
        )
      ) : null}
      {approvals.map((a, i) => {
        const st = approvalState(a);
        const prev = i > 0 ? approvalState(approvals[i - 1]) : null;
        const redraft = !!(prev && prev.asked);
        const awaitingRedraft = st.asked && i === approvals.length - 1 && !["done", "cancelled", "error"].includes(turn.status);
        return (
          <div key={a.tool_call_id} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {st.state === "pending" ? (
              <p className="prose">
                {redraft
                  ? "Here's the new draft, following what you asked. Every figure was checked again."
                  : a.tool_name === "submit_grievance"
                    ? "Here's the letter. Every amount in green was checked against the audit."
                    : `Here's the ${kindLabel(a).toLowerCase()}. Nothing is sent until you approve it.`}
              </p>
            ) : null}
            <LetterCard approval={{ ...a, case_id: a.case_id || (res && res.case_id) }} policy={policy} state={st.state} reference={st.reference} reason={st.reason} asked={st.asked} />
            {awaitingRedraft ? (
              <p className="prose muted row" style={{ gap: 8 }} role="status">
                <span className="spin" />
                Waiting for the new draft…
              </p>
            ) : null}
            {st.state === "sent" && st.reference && !turn.text ? (
              <p className="prose">
                Done — sent as <b className="mono">{st.reference}</b>.
              </p>
            ) : null}
          </div>
        );
      })}
      {turn.text && approvals.length ? <RichText text={turn.text} /> : null}
      {turn.status === "error" || (turn.synthetic && run && run.state === "failed") ? (
        <div className="card card-pad" style={{ borderColor: "var(--cut-line)", gap: 8 }}>
          <span style={{ fontWeight: 600 }}>The assistant stopped before finishing.</span>
          <span className="muted" style={{ fontSize: 13 }}>{turn.error || (run && run.error) || "The model returned an error."}</span>
          {run && run.state === "failed" ? (
            <button className="btn btn-outline btn-sm" style={{ alignSelf: "flex-start" }} onClick={onRetry}>
              Try again
            </button>
          ) : null}
        </div>
      ) : null}
      {showChoices ? (
        <Choices next={plain.next} onChoice={onChoice} disabled={!canChoose} />
      ) : null}
    </>
  );
  // a question splits the turn: the question, then your answer as your own bubble, then what the agent did next
  const hasRest = !!(plain || plainLoading || turn.text || approvals.length || turn.status === "error" || (turn.synthetic && run && run.state === "failed") || showChoices);
  return (
    <>
      {user ? (
        <div className="bubble-wrap">
          <div className="bubble">{user}</div>
          {files.length ? (
            <div className="attach">
              {files.map((f) => (
                <span className="file" key={f}>
                  <FileBadge name={f} />
                  {f}
                </span>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
      <div className="bot fade-in">
        <BotAvatar />
        <div className="bot-body">
          <Steps turn={turn} plain={plain} />
          {questions.length
            ? questions.map((q) => (
                <QuestionPrompt
                  key={q.tool_call_id}
                  q={q}
                  answered={answerOf(q)}
                  open={!turnEnded && last}
                  readOnly={readOnly}
                  onAnswered={(text) => setLocalAnswers((m) => ({ ...m, [q.tool_call_id]: text }))}
                />
              ))
            : restEl}
        </div>
      </div>
      {questions.map((q) =>
        answerOf(q) !== null ? (
          <div className="bubble-wrap fade-in" key={`a-${q.tool_call_id}`}>
            <div className="bubble">{answerOf(q)}</div>
          </div>
        ) : null
      )}
      {questions.length && hasRest ? (
        <div className="bot fade-in">
          <BotAvatar />
          <div className="bot-body">{restEl}</div>
        </div>
      ) : null}
    </>
  );
}

function PlainAnswer({ plain, caseId }) {
  const m = plain.money || {};
  const cuts = plain.cuts || [];
  const bad = cuts.find((c) => c.verdict === "too_much");
  const sec = bad ? clauseNumber(bad.clause) : null;
  return (
    <>
      <p className="prose">
        <b>
          <MoneyText text={plain.headline} className={plain.verdict === "underpaid" ? "owed-fig" : ""} />
        </b>{" "}
        <MoneyText text={plain.summary} />
      </p>
      {m && (m.billed !== undefined || m.paid !== undefined) ? (
        <div className="money-card">
          {m.you_pay !== undefined && m.you_pay !== null ? (
            <div className="money-strip" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))" }}>
              <div>
                <div className="k">Hospital quote</div>
                <div className="v">{inr(m.billed)}</div>
              </div>
              <div>
                <div className="k">Insurer would cover</div>
                <div className="v">{inr(m.allows)}</div>
              </div>
              <div className="owed">
                <div className="k">You would pay</div>
                <div className="v">{inr(m.you_pay)}</div>
              </div>
            </div>
          ) : (
            <div className="money-strip">
              <div>
                <div className="k">Billed</div>
                <div className="v">{inr(m.billed)}</div>
              </div>
              <div>
                <div className="k">Policy allows</div>
                <div className="v">{inr(m.allows)}</div>
              </div>
              <div>
                <div className="k">Insurer paid</div>
                <div className="v">{inr(m.paid)}</div>
              </div>
              <div className="owed">
                <div className="k">You're owed</div>
                <div className="v">{inr(m.owed)}</div>
              </div>
            </div>
          )}
          <div style={{ display: "flex", flexDirection: "column" }}>
            {cuts.map((c) => {
              const v = CUT[c.verdict] || CUT.info;
              return (
                <Link key={c.key} to={`/claims/${caseId}#cut-${c.key}`} className={`cut-row${c.verdict === "too_much" ? " bad" : ""}`}>
                  <span className="dot" style={{ background: v.dot }} />
                  <span className="grow lab">{c.label}</span>
                  <Pill tone={v.tone}>{v.label}</Pill>
                  <span className="amt">{inr(c.amount)}</span>
                </Link>
              );
            })}
          </div>
          <div className="money-links">
            <Link to={`/claims/${caseId}`}>See why, line by line</Link>
            {plain.policy ? <Link to={`/policy/${plain.policy.id}?case=${caseId}${sec ? `#c-${sec}` : ""}`}>{sec ? `Read §${sec} in your policy` : "Read your policy"}</Link> : null}
          </div>
        </div>
      ) : null}
      {plain.problems && plain.problems.length ? (
        <div className="card" style={{ borderColor: "var(--warn-line)", overflow: "hidden" }}>
          {plain.problems.map((p, i) => (
            <div key={i} className="cut-row" style={{ alignItems: "flex-start", borderBottom: i === plain.problems.length - 1 ? 0 : undefined }}>
              <Icon name="warn" size={16} stroke="var(--warn)" style={{ marginTop: 2, flex: "none" }} />
              <span className="grow" style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                <span style={{ fontWeight: 600 }}>{p.label}</span>
                {p.fix ? <span className="muted" style={{ fontSize: 13 }}>{p.fix}</span> : null}
              </span>
              {p.source ? <span className="mono muted" style={{ fontSize: 12 }}>{p.source}</span> : null}
            </div>
          ))}
        </div>
      ) : null}
    </>
  );
}

function Choices({ next, onChoice, disabled }) {
  const [sel, setSel] = useState(() => (next.find((n) => n.recommended) || next[0]).id);
  return (
    <div className="opts">
      <span style={{ fontSize: 15, fontWeight: 600 }}>What would you like to do?</span>
      {next.map((n) => (
        <button key={n.id} className="opt" aria-pressed={sel === n.id} disabled={disabled} onClick={() => (setSel(n.id), onChoice(n))}>
          <span className="radio" />
          <span className="grow" style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <span className="t1">
              <MoneyText text={n.label} />
            </span>
            {n.sub ? <span className="t2">{n.sub}</span> : null}
          </span>
          {n.recommended ? (
            <span className="pill pill-ok" style={{ fontSize: 11, padding: "3px 8px" }}>
              Recommended
            </span>
          ) : null}
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ right rail
function Tracker({ caseId, res, loading, row, pending }) {
  const plain = res && res.plain;
  const audit = res && res.audit;
  const m = (plain && plain.money) || {};
  const files = (plain && plain.facts && plain.facts.files) || [];
  const sent = res && (res.actions || []).find((a) => a.kind === "insurer");
  const g = row && row.grievance;
  if (!caseId) return <aside className="rail" aria-label="Claim tracker" />;
  if (loading && !res) {
    return (
      <aside className="rail" aria-label="Claim tracker" aria-busy="true">
        <Skeleton h={40} />
        <Skeleton h={180} r={14} />
        <Skeleton h={120} r={14} />
      </aside>
    );
  }
  const policyBits = plain && plain.policy ? [plain.policy.name.replace(/^Synthetic /, ""), plain.policy.insurer.replace(/ Insurance Co\.?$/, "")] : [];
  if (plain && plain.facts && plain.facts.days) policyBits.push(`${plural(plain.facts.days, "day")} in hospital`);
  const decisionNow = pending.length > 0;
  const placeholder = pending.some((a) => /\[(policyholder|your) name\]/i.test(letterText(a)));
  return (
    <aside className="rail" aria-label="Claim tracker">
      <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
        <span className="lbl">This claim</span>
        <span style={{ fontSize: 17, fontWeight: 650 }}>{(row && row.claim_id) || (audit && audit.case) || caseId}</span>
        <span style={{ fontSize: 13, color: "var(--muted)" }}>{policyBits.length ? policyBits.join(" · ") : caseId}</span>
      </div>

      <section>
        <h2>Progress</h2>
        <ol className="progress">
          <li>
            <span className={`ring${res ? " done" : ""}`}>{res ? <Icon name="check" size={11} width={3.5} stroke="#fff" /> : null}</span>
            <span className="grow">Papers received</span>
            <span className="muted">{files.length ? plural(files.length, "file") : "—"}</span>
          </li>
          <li>
            <span className={`ring${audit ? " done" : ""}`}>{audit ? <Icon name="check" size={11} width={3.5} stroke="#fff" /> : null}</span>
            <span className="grow">Audit done</span>
            {audit && plain ? Number(m.owed) > 0 ? <span className="mono" style={{ color: "var(--teal-ink)" }}>{inr(m.owed)} owed</span> : <span className="muted">{(VERDICT[plain.verdict] || {}).label || ""}</span> : <span className="muted">not yet</span>}
          </li>
          <li>
            <span className={`ring${sent ? " done" : decisionNow ? " now" : ""}`}>{sent ? <Icon name="check" size={11} width={3.5} stroke="#fff" /> : null}</span>
            <span className="grow" style={{ fontWeight: 600 }}>Your decision</span>
            <span style={{ fontWeight: 600, color: sent ? "var(--teal-ink)" : decisionNow ? "var(--warn)" : "var(--muted)" }}>{sent ? "Approved" : decisionNow ? "Now" : "—"}</span>
          </li>
          <li>
            <span className={`ring${sent ? " next" : ""}`} />
            <span className="grow" style={{ color: sent ? "var(--ink)" : "var(--muted)" }}>Insurer replies</span>
            <span className="muted">{g && g.days_left !== undefined && g.days_left !== null ? `${plural(g.days_left, "day")} left` : "within 14 days"}</span>
          </li>
          <li>
            <span className="ring" />
            <span className="grow muted">Escalate, if needed</span>
            <Link to="/escalations" style={{ fontWeight: 600 }}>
              Plan
            </Link>
          </li>
        </ol>
      </section>

      {pending.length || sent || (plain && plain.problems && plain.problems.length) ? (
        <section>
          <h2>To do</h2>
          {pending.map((a) => (
            <label key={a.tool_call_id} className="todo">
              <input type="checkbox" checked={false} readOnly />
              <span>
                Approve the {kindLabel(a).toLowerCase()}
                {a.tool_name === "submit_grievance" && Number(m.owed) > 0 ? (
                  <>
                    {" "}
                    for <span className="mono">{inr(m.owed)}</span>
                  </>
                ) : null}
              </span>
            </label>
          ))}
          {placeholder ? (
            <label className="todo">
              <input type="checkbox" checked={false} readOnly />
              <span>Add your name to the letter</span>
            </label>
          ) : null}
          {sent ? (
            <label className="todo done">
              <input type="checkbox" checked readOnly />
              <span>Approve the grievance</span>
            </label>
          ) : null}
          {(plain && plain.problems ? plain.problems : []).map((p, i) => (
            <label key={i} className="todo">
              <input type="checkbox" checked={false} readOnly />
              <span>{p.fix || p.label}</span>
            </label>
          ))}
        </section>
      ) : null}

      {plain && plain.money ? (
        <section>
          <h2 style={{ marginBottom: 2 }}>Money</h2>
          <div className="kv">
            <span className="k">Billed</span>
            <span className="mono">{inr(m.billed)}</span>
          </div>
          <div className="kv">
            <span className="k">Policy allows</span>
            <span className="mono">{inr(m.allows)}</span>
          </div>
          <div className="kv">
            <span className="k">Insurer paid</span>
            <span className="mono">{inr(m.paid)}</span>
          </div>
          <div className="kv total">
            <span className="k">You're owed</span>
            <span className="mono v">{inr(m.owed)}</span>
          </div>
        </section>
      ) : !audit ? (
        <section>
          <h2>Not audited yet</h2>
          <span className="muted">Send a message and the assistant will audit this claim. Every figure comes from the rules engine.</span>
        </section>
      ) : null}

      {files.length || (plain && plain.policy) ? (
        <section>
          <h2 style={{ marginBottom: 2 }}>Files</h2>
          {files.map((f) => (
            <Link key={f} to={`/claims/${caseId}`} className="kv" style={{ color: "var(--ink)" }}>
              <span>{f}</span>
              <span className="muted">{/bill/i.test(f) && plain.facts.rows ? plural(plain.facts.rows, "row") : String(f).split(".").pop().toUpperCase()}</span>
            </Link>
          ))}
          {plain && plain.policy ? (
            <Link to={`/policy/${plain.policy.id}?case=${caseId}`} className="kv" style={{ color: "var(--ink)" }}>
              <span>Policy wording · {plain.policy.name.replace(/^Synthetic /, "")}</span>
              <span style={{ fontWeight: 600, color: "var(--teal-ink)" }}>View</span>
            </Link>
          ) : null}
        </section>
      ) : null}
    </aside>
  );
}
