import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, MAX_MESSAGE } from "../lib/api.js";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { useAutosize, useDocumentTitle, useLoad } from "../lib/hooks.js";
import { claimToAudit } from "../lib/cases.js";
import { followUps } from "../lib/prompts.js";
import { rulesFromSteps, useRuleCatalogue } from "../lib/rules.js";
import { isEstimate, sessionLink } from "../lib/runs.js";
import { ago, count, dropEmptyResultLine, inr, plural, seconds, clauseNumber, stripCaseContext } from "../lib/format.js";
import { CUT, RUN_PILL, VERDICT, emailParty, kindLabel, stepLabel } from "../lib/labels.js";
import { tf } from "../tf/index.js";
import { BotAvatar, Check, Icon } from "../components/Icons.jsx";
import { ErrorNote, FileBadge, MoneyText, Pill, RichText, Skeleton, Spinner } from "../components/ui.jsx";
import LetterCard, { letterText } from "../components/LetterCard.jsx";
import QuestionCard from "../components/QuestionCard.jsx";
import GovRules from "../components/GovRules.jsx";
import UploadClaim from "../components/UploadClaim.jsx";
import { StatusBanners } from "../App.jsx";
import { ClaimBrief, HowItWorks, PolicyBrief, PolicyRail, StartPage, estimateInstruction, policyTitle } from "./NewChat.jsx";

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
const START_TAB = "bimaaudit.start";
const DEFAULT_POLICY_QUESTION = "Give me a short summary of this policy";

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
  const location = useLocation();
  const navigate = useNavigate();
  const { tfOk, launcherOk, config, approvals, claims, cases, reloadApprovals, reloadSessions, reloadClaims } = useAppData();
  const rows = useClaimRows();
  const rowsLoaded = Array.isArray(claims) || cases.length > 0;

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
  // the same session in the TrueForge console (turns, tool calls, approvals); a saved answer has none
  const tfSession = sessionLink(run, sid, config);

  // ---- the TrueForge session (all turns, steps, approvals)
  const [view, setView] = useState(null);
  const [viewError, setViewError] = useState(null);
  useEffect(() => {
    setView(null);
    setViewError(null);
    if (!sid) return undefined;
    return tf.followSession(sid, (v) => (setView(v), setViewError(null)), { onError: setViewError });
  }, [sid]);

  // ---- what the chat is about: one claim or one policy
  // Before a chat exists the person picks it on the start page (or arrives with /?case=… or /?policy=…). Nothing is
  // selected for them: an untouched start page shows the lists, not somebody else's claim.
  const chatMode = !!(runId || sid);
  const policiesLoad = useLoad(() => api.policies(), []);
  const policies = policiesLoad.data || [];
  const [tab, setTabState] = useState(() => {
    if (sp.get("policy")) return "policies";
    if (sp.get("case")) return "claims";
    try {
      return localStorage.getItem(START_TAB) === "policies" ? "policies" : "claims";
    } catch {
      return "claims";
    }
  });
  const setTab = (t) => {
    setTabState(t);
    try {
      localStorage.setItem(START_TAB, t);
    } catch {
      /* private mode */
    }
  };
  // The chosen claim or policy is the address itself (/?case=… or /?policy=…), not state on this page. Leaving to read
  // the policy and coming back, the browser's Back button and a reload all land on the same brief.
  const picked = chatMode ? "" : sp.get("case") || "";
  const pickedPolicy = chatMode ? "" : sp.get("policy") || "";
  const setPicked = (id) => navigate(id ? `/?case=${encodeURIComponent(id)}` : "/");
  const setPickedPolicy = (id) => navigate(id ? `/?policy=${encodeURIComponent(id)}` : "/");
  // every navigation (New chat, "Another claim", choosing a row) begins with an empty message box
  useEffect(() => {
    setDraft("");
    setSendError(null);
  }, [location.key, runId, sessionId]); // eslint-disable-line react-hooks/exhaustive-deps
  const policyId = (run && run.policy_id) || (chatMode ? sp.get("policy") : pickedPolicy) || "";
  const policyMeta = policies.find((p) => p.id === policyId) || null;
  // until the list has loaded there is only the id ("basic"), which is not a name to show
  const policyPending = !policyMeta && policiesLoad.loading;
  const policyName = policyPending ? "" : policyTitle(policyMeta, policyId);
  const policyLabel = policyName ? `Policy · ${policyName}` : "Policy";
  const caseId = policyId ? "" : (run && run.case_id) || (chatMode ? sp.get("case") || caseFromView(view) : picked) || "";
  const onStart = !chatMode && !picked && !pickedPolicy;
  const approvalFor = (cid) => approvals.find((a) => a.case_id === cid) || null;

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

  const claimName = (row && row.claim_id) || caseId;
  const title = chatMode ? (policyId ? policyLabel : `${run && run.task === "email" ? "Email about" : "Audit"} ${claimName || "chat"}`) : pickedPolicy ? policyName || "Policy" : picked ? claimName : "New chat";
  useDocumentTitle(title);

  // ---- sending
  const [draft, setDraft] = useState("");
  const draftRef = useAutosize(draft);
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
  // A replay has no session: the next message starts a new chat on the same selection.
  const noSession = !!(run && run.cached && !sid);
  const canSend = !sending && !working && !pending.length && !asking && !readOnly && (chatMode ? !!sid || noSession : !!(picked || pickedPolicy));

  /** Start a chat and go to it. If that claim or policy already has a chat running, go to that one. */
  async function begin(start, busyKey = true) {
    setSendError(null);
    setSending(busyKey);
    try {
      const r = await start();
      setDraft("");
      navigate(`/chat/${r.run_id}`);
    } catch (e) {
      if (e.status === 409 && e.body && e.body.run) navigate(`/chat/${e.body.run.run_id}`);
      else setSendError(e);
    } finally {
      setSending(false);
    }
  }

  /** The Audit / Estimate button on a claim: one click from the list or the brief, no message needed. */
  const auditClaim = (r) => begin(() => api.startRun(r.case_id, isEstimate(r) ? estimateInstruction(r.case_id) : `Audit claim ${r.case_id}`), r.case_id);

  /** A claim uploaded from the start page: audit it with the same instruction as any other claim, or open its brief. */
  const [uploading, setUploading] = useState(false);
  function uploaded(saved, audit) {
    setUploading(false);
    reloadClaims();
    const id = saved.case_id;
    const estimate = saved.files.includes("estimate.json") && !saved.files.includes("claim.json");
    if (audit) begin(() => api.startRun(id, estimate ? estimateInstruction(id) : `Audit claim ${id}`), id);
    else setPicked(id);
  }

  async function send(text, label) {
    const msg = String(text || "").replace(/\s+/g, " ").trim();
    setSendError(null);
    if (!chatMode) {
      if (!picked && !pickedPolicy) return;
      if (msg.length > MAX_MESSAGE) {
        setSendError(new Error(`Keep it under ${MAX_MESSAGE} characters`));
        return;
      }
      await begin(() => (pickedPolicy ? api.startPolicyRun(pickedPolicy, msg || DEFAULT_POLICY_QUESTION) : api.startRun(picked, msg || `Audit claim ${picked}`)));
      return;
    }
    if (noSession && msg) {
      await begin(() => (policyId ? api.startPolicyRun(policyId, msg) : api.startRun(caseId, msg)));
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
      // An email chat is the exception: "make it shorter" belongs to the draft in this session.
      if (run?.task && run.task !== "email" && (caseId || policyId)) {
        const { task, standalone } = await api.routeTask(msg, policyId, caseId);
        const repeat = msg.toLowerCase() === run.instruction?.trim().toLowerCase();
        if (task !== run.task || task === "arithmetic" || repeat || standalone) {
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

  /** "Ask again" on a saved answer: the same question, sent to the model this time. */
  const askAgain = () => begin(() => policyId
    ? api.startPolicyRun(policyId, run.instruction, { fresh: true })
    : api.startRun(caseId, run.instruction, { fresh: true }));

  // ---- suggested questions: worked out from this chat's claim or policy, minus what was already asked here
  const asked = [run && stripCaseContext(run.instruction), ...((view && view.turns) || []).map((t) => stripCaseContext(t.userText)), optimistic].filter(Boolean);
  const emailChat = !!(run && run.task === "email");
  const chips = chatMode ? followUps({ policyId, policy: policyMeta, row, plain, res, pending, asking, asked, email: emailChat ? run.instruction : "" }) : [];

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
          : emailChat
            ? run.state === "done" ? { label: /email saved/i.test(run.result_line || "") ? "Email saved" : "No email sent", tone: /email saved/i.test(run.result_line || "") ? "ok" : "neutral" } : null
            : plain
              ? { label: "Audit done", tone: "ok" }
              : null;

  return (
    <>
      <section className="chat" aria-label="Chat">
        <StatusBanners />
        <header className="chat-head">
          <div className="row" style={{ gap: 10, minWidth: 0 }}>
            <h1 title={title}>{title}</h1>
            {chatMode && pill ? <Pill tone={pill.tone}>{pill.label}</Pill> : null}
          </div>
          <div className="row" style={{ gap: 8, flex: "none" }}>
            {tfSession ? (
              <a className="btn btn-outline btn-md" href={tfSession} target="_blank" rel="noreferrer" title="Open this session in TrueForge: its turns, tool calls and approvals">
                TrueForge session
              </a>
            ) : null}
            {caseId ? (
              <>
                <Link className="btn btn-outline btn-md" to={`/claims/${caseId}`}>
                  Full audit
                </Link>
                {plain && plain.policy ? (
                  <Link className="btn btn-outline btn-md" to={`/policy/${plain.policy.id}?case=${caseId}`}>
                    Policy
                  </Link>
                ) : null}
              </>
            ) : policyId ? (
              <Link className="btn btn-outline btn-md" to={`/policy/${policyId}`}>
                Read the policy
              </Link>
            ) : null}
          </div>
        </header>
        {run && run.notices && run.notices.length ? (
          <NoticeBanner key={`${run.run_id}:${run.notices.length}`} text={run.notices[run.notices.length - 1]} />
        ) : null}
        {chatMode && tfOk === false ? (
          <div className="banner warn" role="status">
            <span className="grow">TrueForge isn't reachable, so the chat is read-only.</span>
          </div>
        ) : null}

        <div className="chat-scroll">
          <div className={`chat-col${onStart ? " wide" : ""}`}>
            {onStart ? (
              <StartPage
                tab={tab}
                setTab={setTab}
                rows={rows}
                rowsLoaded={rowsLoaded}
                policies={policies}
                policiesLoading={policiesLoad.loading}
                policiesError={policiesLoad.error}
                offline={launcherOk === false}
                approvalFor={approvalFor}
                busy={sending}
                onAudit={auditClaim}
                onPickClaim={setPicked}
                onPickPolicy={setPickedPolicy}
                onUpload={() => setUploading(true)}
              />
            ) : !chatMode && pickedPolicy ? (
              <PolicyBrief policy={policyMeta} policyId={pickedPolicy} loading={policyPending} canSend={canSend} onBack={() => (setPickedPolicy(""), setTab("policies"))} onAsk={(q) => send(q)} />
            ) : !chatMode ? (
              <ClaimBrief
                row={row}
                caseId={picked}
                plain={plain}
                res={res}
                loading={result.loading}
                approval={approvalFor(picked)}
                starting={!!sending}
                canSend={canSend}
                onBack={() => (setPicked(""), setTab("claims"))}
                onAudit={() => auditClaim(row || { case_id: picked })}
                onAsk={(q, label) => send(q, label)}
              />
            ) : runError && runError.status === 404 && !sid ? (
              <div className="empty">
                <b>This chat isn't on the launcher any more</b>
                <span>The launcher keeps runs in memory, so a restart forgets them. The claim and its audit are still here.</span>
                <Link to="/" className="btn btn-primary btn-sm">
                  New chat
                </Link>
              </div>
            ) : (
              <Transcript run={run} view={view} viewError={viewError} res={res} plain={plain} resultLoading={result.loading} labels={labels.get()} optimistic={optimistic} onChoice={(n) => send(n.instruction, n.label)} canChoose={canSend} onRetry={retry} onFresh={askAgain} readOnly={readOnly} />
            )}
            {onStart ? <ErrorNote error={sendError} prefix="Couldn't start the audit" /> : null}
          </div>
        </div>

        <div className="composer-wrap" hidden={onStart}>
          <div className="composer-col">
            {chatMode ? (
              <div className="chips">
                {chips.map((q) => (
                  <button key={q} className="chip-btn" disabled={!canSend} onClick={() => send(q)} title={q}>
                    {q}
                  </button>
                ))}
                <button className="chip-btn quiet" onClick={() => navigate("/")}>
                  <Icon name="plus" size={13} width={2.2} />
                  {policyId ? "Another policy" : "Another claim"}
                </button>
              </div>
            ) : null}
            <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault();
                if (canSend && draft.trim()) send(draft);
              }}
            >
              <label htmlFor="ask" className="sr">
                Message the assistant
              </label>
              <textarea
                id="ask"
                ref={draftRef}
                rows={1}
                value={draft}
                maxLength={MAX_MESSAGE}
                placeholder={
                  asking
                    ? "Answer the question above"
                    : pending.length
                      ? "Decide on the letter above first…"
                      : policyId
                        ? "Ask anything about this policy…"
                        : chatMode
                          ? "Ask anything about this claim…"
                          : "Ask about this claim, or tell me what looks wrong…"
                }
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    if (canSend && draft.trim()) send(draft);
                  }
                }}
                disabled={readOnly || asking}
              />
              <div className="composer-bar">
                <div className="row" style={{ gap: 8 }}>
                  {policyId || caseId ? (
                    <span className="claim-chip" title={policyId ? policyName : claimName}>
                      <span>
                        {policyId ? policyLabel : `Claim · ${claimName}`}
                      </span>
                      {chatMode ? null : (
                        <button type="button" className="chip-x" aria-label={policyId ? "Choose another policy" : "Choose another claim"} onClick={() => (policyId ? setPickedPolicy("") : setPicked(""))}>
                          <Icon name="x" size={11} width={2.6} />
                        </button>
                      )}
                    </span>
                  ) : null}
                  {draft.length > MAX_MESSAGE * 0.66 ? (
                    <span className={`count-note${draft.length >= MAX_MESSAGE ? " over" : ""}`}>
                      {draft.length}/{MAX_MESSAGE}
                    </span>
                  ) : null}
                </div>
                <button type="submit" className="send-btn" aria-label="Send" disabled={!canSend || !draft.trim()}>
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
      {uploading ? <UploadClaim existing={rows.map((r) => r.case_id)} onClose={() => setUploading(false)} onDone={uploaded} /> : null}
      {policyId ? <PolicyRail policy={policyMeta} policyId={policyId} /> : onStart ? <HowItWorks /> : <Tracker caseId={caseId} res={res} loading={result.loading && !!caseId} row={row} pending={pending} />}
    </>
  );
}

// ------------------------------------------------------------------ transcript
function Transcript({ run, view, viewError, res, plain, resultLoading, labels, optimistic, onChoice, canChoose, onRetry, onFresh, readOnly }) {
  const catalogue = useRuleCatalogue();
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
            text: run.answer || run.result_line || "", // a saved answer has no session: its text travels on the run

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
        const govRules = t.status === "running" ? [] : rulesFromSteps(t.steps, catalogue);
        const last = i === turns.length - 1;
        const showPlain = !run?.cached && i === auditIdx && (plain || (resultLoading && t.status !== "running"));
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
            govRules={govRules}
            onChoice={onChoice}
            canChoose={canChoose && last}
            onRetry={onRetry}
            readOnly={readOnly}
          />
        );
      })}
      {run && turns.length === 1 ? <RunMeta run={run} onFresh={onFresh} /> : null}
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

/**
 * What the first answer cost, under it. For a saved answer: that no model was called, when it was first given, and a
 * way to ask the model again. For a model answer: the tokens, and how many the provider served from its prompt cache.
 */
export function usageLine(run) {
  const tin = Number(run.tokens_in) || 0;
  if (!tin) return "";
  const cached = Math.min(tin, Number(run.tokens_cached) || 0);
  const share = Math.round((cached / tin) * 100);
  const parts = [run.model_label, `${count(tin)} tokens in`];
  if (cached) parts.push(`${share}% read from the provider's cache`);
  parts.push(`${count(Number(run.tokens_out) || 0)} out`);
  parts.push(costText(run.cost_inr));
  return parts.filter(Boolean).join(" · ");
}

/** Rupee cost of a run from the launcher's `cost_inr`; empty when the model has no configured price. */
export function costText(v) {
  if (typeof v !== "number" || !Number.isFinite(v)) return "";
  return v < 0.01 ? "under ₹0.01" : `about ${inr(v, { paise: true })}`;
}

function RunMeta({ run, onFresh }) {
  if (run.cached) {
    const saved = run.saved || {};
    const tokens = (Number(saved.tokens_in) || 0) + (Number(saved.tokens_out) || 0);
    return (
      <div className="run-meta" role="note">
        <Icon name="check" size={14} width={2.6} stroke="var(--teal)" />
        <span className="grow">
          {saved.kind === "audit" ? "Saved audit · read-only" : "Saved answer"} · {saved.source || "local"}
          {saved.at ? ` · ${ago(saved.at)}` : ""}. Inputs unchanged. No model call, TrueForge session or action
          {tokens ? ` (about ${count(tokens)} tokens saved)` : ""}.
        </span>
        <button type="button" className="link-btn" onClick={onFresh}>
          <Icon name="refresh" size={13} width={2.2} />
          {saved.kind === "audit" ? "Re-audit live" : "Ask again"}
        </button>
      </div>
    );
  }
  const line = run.state === "done" ? usageLine(run) : "";
  return line ? <div className="run-meta quiet">{line}</div> : null;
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

function TurnView({ turn, user, files, plain, plainLoading, res, last, run, govRules = [], onChoice, canChoose, onRetry, readOnly }) {
  const [showFull, setShowFull] = useState(false);
  const [localAnswers, setLocalAnswers] = useState({});
  // the claim's policy names the insurer on a letter, also in a turn that shows no audit card (an email chat)
  const policy = (plain && plain.policy) || (res && res.plain && res.plain.policy) || null;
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
            <button className="link-btn" onClick={() => setShowFull(!showFull)} aria-expanded={showFull}>
              {showFull ? "Hide the assistant's full reply" : "Show the assistant's full reply"}
            </button>
            {showFull ? <RichText text={turn.text} /> : null}
          </div>
        ) : (
          <RichText text={dropEmptyResultLine(turn.text)} />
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
                    : a.tool_name === "send_email"
                      ? `Here's the email to the ${emailParty(a.arguments && a.arguments.party)}. Every amount in green was checked against the audit. Change it or approve it.`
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
      <GovRules
        rules={govRules}
        compact
        title={govRules.length === 1 ? "Government rule behind this answer" : "Government rules behind this answer"}
        note="Looked up by the agent's tools for this answer. A rule is listed whether or not anyone broke it."
      />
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
  const hasRest = !!(plain || plainLoading || turn.text || approvals.length || govRules.length || turn.status === "error" || (turn.synthetic && run && run.state === "failed") || showChoices);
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
          {n.recommended ? <span className="pill pill-ok sm">Recommended</span> : null}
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
      <div className="rail-head">
        <span className="lbl">This claim</span>
        <b>{(row && row.claim_id) || (audit && audit.case) || caseId}</b>
        <span>{policyBits.length ? policyBits.join(" · ") : caseId}</span>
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
            {audit && plain ? Number(m.owed) > 0 ? <span className="money" style={{ color: "var(--teal-ink)" }}>{inr(m.owed)} owed</span> : <span className="muted">{(VERDICT[plain.verdict] || {}).label || ""}</span> : <span className="muted">not yet</span>}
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
                    for <span className="money">{inr(m.owed)}</span>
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
            <span className="money">{inr(m.billed)}</span>
          </div>
          <div className="kv">
            <span className="k">Policy allows</span>
            <span className="money">{inr(m.allows)}</span>
          </div>
          <div className="kv">
            <span className="k">Insurer paid</span>
            <span className="money">{inr(m.paid)}</span>
          </div>
          <div className="kv total">
            <span className="k">You're owed</span>
            <span className="money v">{inr(m.owed)}</span>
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
            <Link key={f} to={`/claims/${caseId}`} className="kv" style={{ color: "var(--ink)" }} title={f}>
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
