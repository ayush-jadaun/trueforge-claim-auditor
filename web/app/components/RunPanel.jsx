"use client";

import { STATE_LABEL, stateTone } from "./format";

export default function RunPanel({ run, config, onRetry }) {
  if (!run) {
    return (
      <section className="panel" aria-live="polite">
        <h2>Run</h2>
        <p className="meta" style={{ margin: 0 }}>
          Pick a case and press Run. The agent runs as a TrueForge session; anything that sends a letter waits for your
          approval in TrueForge.
        </p>
      </section>
    );
  }
  const tone = stateTone(run.state);
  const waiting = run.state?.startsWith("waiting");
  const active = ["queued", "running", "waiting_approval", "waiting_answer"].includes(run.state);
  const tokens = run.tokens_in + run.tokens_out;

  return (
    <section className="panel" aria-live="polite">
      <h2>Run · {run.case_id}</h2>
      <div className={`state ${tone}`}>
        <span className="dot" aria-hidden="true" />
        {STATE_LABEL[run.state] || run.state}
      </div>
      <div className="step">{run.step}</div>
      <div className="meta">
        {run.model_label ? `Model ${run.slot} · ${run.model_label}` : "starting"} · try {run.attempt || 1} · {run.elapsed}s
        {tokens ? ` · ${tokens.toLocaleString("en-IN")} tokens` : ""}
      </div>

      {run.notices.map((n, i) => (
        <div className="notice" key={i} role="status">{n}</div>
      ))}
      {run.error && <div className="error" role="alert">{run.error}</div>}

      {waiting && run.session_url && (
        <div className="callout warn">
          <strong>{run.state === "waiting_answer" ? "The agent has a question." : "The agent wants to send something."}</strong>
          <div style={{ margin: "4px 0 8px" }}>Read it and decide in TrueForge. Nothing is sent until you approve.</div>
          <a className="btn primary" href={run.session_url} target="_blank" rel="noreferrer">
            {run.state === "waiting_answer" ? "Answer in TrueForge" : "Review & approve in TrueForge"} ↗
          </a>
        </div>
      )}

      <div className="row" style={{ marginTop: 10 }}>
        {run.session_url && !waiting && (
          <a className="btn" href={run.session_url} target="_blank" rel="noreferrer">Open TrueForge session ↗</a>
        )}
        {run.state === "failed" && <button className="btn primary" onClick={onRetry}>Retry</button>}
      </div>

      {run.attempts.length > 1 && (
        <details style={{ marginTop: 10 }}>
          <summary className="meta">{run.attempts.length} attempts</summary>
          <ul className="timeline">
            {run.attempts.map((a, i) => (
              <li key={i}>
                Model {a.slot} · {a.outcome} · {a.seconds}s{a.detail ? ` · ${a.detail.slice(0, 90)}` : ""}{" "}
                {a.session_url && <a href={a.session_url} target="_blank" rel="noreferrer">session ↗</a>}
              </li>
            ))}
          </ul>
        </details>
      )}

      {run.events.length > 0 && (
        <ul className="timeline" aria-label="Steps">
          {run.events.slice(-12).map((e, i) => (
            <li key={i}><span className="t">{e.t.toFixed(1)}s</span>{e.text}</li>
          ))}
        </ul>
      )}
      {active && config && (
        <div className="meta" style={{ marginTop: 8 }}>
          If a model stops responding for {config.watchdog_seconds}s, the next one takes over in a fresh session.
        </div>
      )}
      {run.result_line && <div className="callout" style={{ marginTop: 12 }}>{run.result_line}</div>}
    </section>
  );
}
