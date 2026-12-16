// Plain-English labels. Words only; no figures are made here.

export const STEP = {
  list_cases: "Looked up the claims on file",
  get_claim: "Read your claim details and the bill",
  read_bill_pdf: "Read the hospital bill (PDF)",
  read_settlement_pdf: "Read the insurer's settlement letter (PDF)",
  save_extracted_bill: "Asked to save the bill it read",
  suggest_categories: "Matched bill items to policy categories",
  set_row_category: "Asked to set a bill item's category",
  mark_accident: "Asked to record your accident answer",
  get_policy: "Read your policy",
  scan_policy: "Checked your policy against IRDAI rules",
  list_policy_wordings: "Looked up the policy wordings",
  read_policy_pdf: "Read the policy wording (PDF)",
  save_policy_pack: "Asked to save the policy's rules",
  audit_claim: "Worked out every rupee with the rules engine",
  check_documents: "Checked which documents are missing",
  verify_text: "Checked the draft's figures against the audit",
  submit_grievance: "Prepared the grievance for your OK",
  send_document_request: "Prepared the email to the hospital for your OK",
  check_escalation: "Checked the escalation deadlines",
  list_open_grievances: "Listed open grievances",
  file_bima_bharosa_complaint: "Prepared the Bima Bharosa complaint for your OK",
  file_ombudsman_complaint: "Prepared the Ombudsman complaint for your OK",
  estimate_out_of_pocket: "Estimated what you will pay",
  batch_summary: "Summed up the batch",
  email_brief: "Gathered the audit's facts for the email",
  check_email: "Checked the email's figures against the audit",
  send_email: "Prepared the email for your OK",
};

export const stepLabel = (tool) => STEP[tool] || `Used ${String(tool || "a tool").replace(/_/g, " ")}`;

export const KIND = {
  submit_grievance: "Grievance to insurer",
  send_document_request: "Email to hospital",
  file_bima_bharosa_complaint: "Bima Bharosa complaint",
  file_ombudsman_complaint: "Ombudsman complaint",
  save_extracted_bill: "Save extracted bill",
  set_row_category: "Bill item category",
  mark_accident: "Accident answer",
  save_policy_pack: "Save policy rules",
  send_email: "Email",
};
export const kindLabel = (a) => {
  if (a && a.tool_name === "send_email" && !a.kind_label) return `Email to ${emailParty(a.arguments && a.arguments.party)}`;
  return (a && (a.kind_label || KIND[a.tool_name])) || "Action to approve";
};

export const LETTER_TOOLS = new Set(["submit_grievance", "send_document_request", "file_bima_bharosa_complaint", "file_ombudsman_complaint", "send_email"]);

/** Which textcheck kind to verify a letter with. */
export const VERIFY_KIND = {
  submit_grievance: "grievance",
  send_document_request: "document_request",
  file_bima_bharosa_complaint: "complaint",
  file_ombudsman_complaint: "complaint",
  send_email: "email",
};

/** What the figure check needs besides the text. An email is checked for its party and with its subject. */
export function verifyExtra(a) {
  if (!a || a.tool_name !== "send_email") return null;
  const args = a.arguments || {};
  return { party: emailParty(args.party), subject: String(args.subject || "") };
}

/** 'hospital' or 'insurer' from the email tool's party argument. */
export const emailParty = (p) => (/hospital|billing/i.test(String(p || "")) ? "hospital" : "insurer");

export function recipient(a, policy) {
  const insurer = (policy && policy.insurer) || "the insurer";
  switch (a && a.tool_name) {
    case "submit_grievance":
      return { to: insurer, role: "Grievance Redressal Officer" };
    case "send_document_request":
      return { to: (a.arguments && a.arguments.to) || "the hospital", role: "Billing desk" };
    case "file_bima_bharosa_complaint":
      return { to: "IRDAI Bima Bharosa", role: "Complaint portal" };
    case "file_ombudsman_complaint":
      return { to: "Insurance Ombudsman", role: "Office of the Ombudsman" };
    case "send_email":
      return emailParty(a.arguments && a.arguments.party) === "hospital" ? { to: "the hospital", role: "Billing desk" } : { to: insurer, role: "Claims team" };
    default:
      return { to: "Your claim folder", role: "Saved locally" };
  }
}

export const APPROVING_DOES = {
  submit_grievance: "Files the grievance once on the insurer's portal and starts the 14-day reply clock. Sending twice is impossible, even if the agent retries.",
  send_document_request: "Sends the email once to the hospital, asking for the missing documents. Sending twice is impossible, even if the agent retries.",
  file_bima_bharosa_complaint: "Files the complaint once on IRDAI Bima Bharosa. Sending twice is impossible, even if the agent retries.",
  file_ombudsman_complaint: "Files the complaint once with the Insurance Ombudsman. Sending twice is impossible, even if the agent retries.",
  send_email: "Saves this email once to the demo's mock outbox, addressed as shown. It is not a grievance and starts no deadline. Sending twice is impossible, even if the agent retries.",
};

/** plain.cuts[].verdict -> pill */
export const CUT = {
  too_much: { label: "Cut too much", tone: "cut", dot: "var(--cut)" },
  correct: { label: "Correct", tone: "ok", dot: "var(--teal)" },
  under: { label: "Cut less than allowed", tone: "neutral", dot: "var(--muted-2)" },
  info: { label: "For your information", tone: "neutral", dot: "var(--muted-2)" },
};

/** plain.verdict -> header pill */
export const VERDICT = {
  underpaid: { label: "Underpaid", tone: "cut" },
  paid_correctly: { label: "Paid correctly", tone: "ok" },
  overpaid: { label: "Overpaid", tone: "neutral" },
  stopped: { label: "Needs a human", tone: "warn" },
  missing_documents: { label: "Documents missing", tone: "warn" },
  human_review: { label: "Needs a human", tone: "warn" },
  estimate: { label: "Estimate", tone: "neutral" },
  error: { label: "Case files broken", tone: "cut" },
};

export const STAGE = {
  new: { label: "New", dot: "#9AA59F" },
  audited: { label: "Audited", dot: "var(--forest)" },
  waiting_for_you: { label: "Waiting for you", dot: "var(--warn-dot)" },
  with_insurer: { label: "With insurer", dot: "#7CC4B8" },
  resolved: { label: "Resolved", dot: "var(--teal)" },
};

/** Record-keeping tools that may be trusted for a few minutes (claimaudit/webapi.py TRUSTABLE). Sending tools never. */
export const TRUSTABLE = new Set(["save_extracted_bill", "set_row_category"]);
export const TRUST_MINUTES = 10;
export const ONE_BY_ONE_NOTE = "Letters and complaints are always asked one by one, and the server never sends the same one twice.";

/** Approve body for the launcher (POST /api/sessions/{sid}/approval). trust_minutes only for trustable tools. */
export function approvalBody(a, { allow, reason, trustMinutes } = {}) {
  const body = { turn_id: a.turn_id, thread_id: a.thread_id, tool_call_id: a.tool_call_id, allow: !!allow };
  if (!allow && reason) body.reason = reason;
  if (allow && trustMinutes && TRUSTABLE.has(a.tool_name)) body.trust_minutes = trustMinutes;
  return body;
}

/** The watcher's task for chosen cases: the same words as the escalation_picker buttons (claimaudit/card.py). */
export function escalateTask(caseIds) {
  const ids = [...new Set((caseIds || []).map((x) => String(x).trim()).filter(Boolean))];
  return ids.length ? `Escalate only: ${ids.join(", ")}` : "Escalate none";
}
export const WATCHER_AGENT = "claim-escalation-watcher";

/** "Asked the agent to redraft: …" line after a deny with a reason; an edit is summarised, not echoed in full. */
export function redraftLine(reason) {
  const r = String(reason || "").trim();
  if (!r) return "";
  if (/^Use exactly this text:/.test(r)) return "Asked the agent to send your edited version instead.";
  return `Asked the agent to redraft: ${r}`;
}

export const GRIEVANCE_STATUS = {
  wait: { label: "Waiting for insurer", tone: "ok" },
  bima_bharosa: { label: "Bima Bharosa open", tone: "warn" },
  ombudsman: { label: "Ombudsman open", tone: "warn" },
  late: { label: "Past the deadline", tone: "cut" },
  resolved: { label: "Resolved", tone: "ok" },
  not_maintainable: { label: "Not maintainable", tone: "neutral" },
  nothing_to_escalate: { label: "Nothing to escalate", tone: "neutral" },
  invalid: { label: "Reply file needs fixing", tone: "cut" },
  no_reply_file: { label: "No reply recorded", tone: "neutral" },
};

export const RUN_PILL = {
  queued: { label: "Starting", tone: "neutral" },
  running: { label: "Working", tone: "neutral" },
  waiting_approval: { label: "Waiting for you", tone: "warn" },
  waiting_answer: { label: "Waiting for your answer", tone: "warn" },
  done: { label: "Audit done", tone: "ok" },
  failed: { label: "Stopped", tone: "cut" },
};

export function toneFromStatusLabel(label) {
  const s = String(label || "").toLowerCase();
  if (/waiting|missing|needs|due/.test(s)) return "warn";
  if (/breaks|underpaid|refused|failed|late/.test(s)) return "cut";
  if (/sent|paid|resolved|agreed|correct|filed/.test(s)) return "ok";
  return "neutral";
}
