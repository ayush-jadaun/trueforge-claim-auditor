import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "./api.js";

/** Start an audit run for a case and jump to its chat. A 409 (already running) jumps to the live run instead. */
export function useStartRun() {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  async function start(caseId, instruction) {
    setBusy(caseId);
    setError(null);
    try {
      const r = await api.startRun(caseId, instruction || `Audit claim ${caseId}`);
      navigate(`/chat/${r.run_id}`);
    } catch (e) {
      if (e.status === 409 && e.body && e.body.run) navigate(`/chat/${e.body.run.run_id}`);
      else setError(e);
    } finally {
      setBusy(null);
    }
  }
  return { start, busy, error };
}

/** What the bill is, in words: "CSV bill", "PDF bill", or the launcher's own text for anything else ("Estimate (quote.csv)"). */
export function billLabel(bill) {
  const b = String(bill || "").trim();
  if (!b) return "";
  if (/^[a-z]{2,4}$/i.test(b)) return `${b.toUpperCase()} bill`;
  return b.charAt(0).toUpperCase() + b.slice(1);
}

/** Second line under a claim name, e.g. "sample-normal · Shield Plus" or "PDF bill · new". */
export function claimSub(r) {
  const pol = r.policy_name ? String(r.policy_name).replace(/^Synthetic /, "") : "";
  if (r.audited) return [r.case_id, pol].filter(Boolean).join(" · ");
  return [billLabel(r.bill), pol || "new"].filter(Boolean).join(" · ");
}

/**
 * Where a chat's session is in the TrueForge console. The launcher gives the address on the run; a chat opened by
 * session id builds it from the console address in /api/config. Null when there is no session (a saved answer).
 */
export function sessionLink(run, sid, config) {
  if (run && run.session_url) return run.session_url;
  const base = config && config.trueforge_url;
  return sid && base ? `${String(base).replace(/\/+$/, "")}/sessions/${encodeURIComponent(sid)}` : null;
}

export const isEstimate = (r) => /estimate|quote/i.test(r.case_id);
