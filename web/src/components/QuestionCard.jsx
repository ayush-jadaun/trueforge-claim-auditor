// The agent's question (TrueForge ask_user_question -> tool.response_required): option buttons in the style of the
// chat's choice buttons, plus a short free-text answer. Answering sends a user.tool_response through the adapter.
// Agent text is rendered as plain text only.
import { useState } from "react";
import { useAppData } from "../lib/appdata.jsx";
import { tf } from "../tf/index.js";
import { Icon } from "./Icons.jsx";
import { AutoTextarea } from "./ui.jsx";

export const MAX_ANSWER = 1000;

/** The text sent back for a set of picked options (multi-select joins them). */
export function answerText(picked, free = "") {
  const typed = String(free || "").trim();
  if (typed) return typed.slice(0, MAX_ANSWER);
  return (Array.isArray(picked) ? picked : [picked]).map((x) => String(x || "").trim()).filter(Boolean).join(", ").slice(0, MAX_ANSWER);
}

export function useAnswer(q, { onDone } = {}) {
  const { reloadApprovals } = useAppData();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [sent, setSent] = useState(null);
  const send = async (content) => {
    const text = String(content || "").trim();
    if (!text || busy || sent) return;
    setBusy(true);
    setError(null);
    try {
      await tf.answer(q, text);
      setSent(text);
      reloadApprovals();
      if (onDone) onDone(text);
    } catch (e) {
      const s = e?.statusCode ?? e?.status;
      setError(s === 409 ? "This question was already answered." : s === 403 ? "TrueForge only lets the session's creator answer this one." : e?.message || "Couldn't send your answer");
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, sent, send };
}

/**
 * q: {question, options[], multi, answer, ...ids}. With `answered` (text) it shows read-only with that option marked.
 * onAnswered(text) is called after the answer went through.
 */
export default function QuestionCard({ q, answered = null, readOnly = false, onAnswered = null }) {
  const a = useAnswer(q, { onDone: onAnswered });
  const [picked, setPicked] = useState([]);
  const [free, setFree] = useState("");
  const done = answered ?? a.sent;
  const disabled = readOnly || a.busy || done !== null;
  const options = q.options || [];
  const chosen = (o) => (done !== null ? done === o || (q.multi && done.split(", ").includes(o)) : picked.includes(o));
  return (
    <div className="opts" aria-label="Question from the assistant">
      {options.map((o) => (
        <button
          key={o}
          type="button"
          className="opt"
          aria-pressed={chosen(o)}
          disabled={disabled}
          onClick={() => {
            if (q.multi) setPicked((p) => (p.includes(o) ? p.filter((x) => x !== o) : [...p, o]));
            else a.send(o);
          }}
        >
          <span className="radio" style={q.multi ? { borderRadius: 5 } : undefined} />
          <span className="grow t1" style={{ overflowWrap: "anywhere" }}>
            {o}
          </span>
        </button>
      ))}
      {done === null ? (
        <form
          className="row"
          style={{ gap: 8, marginTop: 2, alignItems: "flex-end" }}
          onSubmit={(e) => {
            e.preventDefault();
            a.send(answerText(picked, free));
          }}
        >
          <label className="sr" htmlFor={`qa-${q.tool_call_id}`}>
            Your answer
          </label>
          <AutoTextarea
            id={`qa-${q.tool_call_id}`}
            className="grow"
            maxLength={MAX_ANSWER}
            value={free}
            onChange={(e) => setFree(e.target.value)}
            onEnter={(e) => e.currentTarget.form.requestSubmit()}
            placeholder={options.length ? (q.multi ? "Pick one or more above, or type your answer…" : "Or type your answer…") : "Type your answer…"}
            disabled={disabled}
          />
          <button type="submit" className="btn btn-primary btn-md" disabled={disabled || !answerText(picked, free)}>
            {a.busy ? <span className="spin" /> : <Icon name="up" size={14} width={2.4} />}
            Send
          </button>
        </form>
      ) : null}
      {a.error ? (
        <span className="err" role="alert" style={{ fontSize: 13 }}>
          {a.error}
        </span>
      ) : null}
      {readOnly && done === null ? (
        <span className="muted" style={{ fontSize: 13 }}>
          TrueForge isn't reachable on :8790, so you can't answer from here right now.
        </span>
      ) : null}
    </div>
  );
}
