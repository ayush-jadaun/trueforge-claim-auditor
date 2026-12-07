const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2, minimumFractionDigits: 2 });

export function money(v) {
  return v === null || v === undefined || Number.isNaN(Number(v)) ? "—" : inr.format(Number(v));
}

export const ACTIONS = {
  grievance: { label: "Grievance recommended", tone: "warn" },
  document_request: { label: "Documents missing", tone: "warn" },
  escalate: { label: "Escalation possible", tone: "warn" },
  none: { label: "No action needed", tone: "good" },
};

export const STATE_LABEL = {
  queued: "Queued",
  running: "Running",
  waiting_approval: "Waiting for your approval",
  waiting_answer: "Waiting for your answer",
  done: "Finished",
  failed: "All models failed",
};

export function stateTone(s) {
  if (s === "running" || s === "queued") return "running";
  if (s && s.startsWith("waiting")) return "waiting";
  return s || "";
}

export function ago(ts) {
  if (!ts) return "";
  const s = Math.max(0, Math.round(Date.now() / 1000 - ts));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  return new Date(ts * 1000).toLocaleString();
}

export const ACTION_KIND = {
  insurer: "Grievance to insurer",
  email: "Document request to hospital",
  ombudsman: "Insurance Ombudsman complaint",
  bima_bharosa: "Bima Bharosa complaint",
};
