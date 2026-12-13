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

/** Second line under a claim name, e.g. "sample-normal · Shield Plus" or "PDF bill · new". */
export function claimSub(r) {
  const pol = r.policy_name ? String(r.policy_name).replace(/^Synthetic /, "") : "";
  if (r.audited) return [r.case_id, pol].filter(Boolean).join(" · ");
  return [r.bill ? `${String(r.bill).toUpperCase()} bill` : "", pol || "new"].filter(Boolean).join(" · ");
}

export const isEstimate = (r) => /estimate|quote/i.test(r.case_id);
