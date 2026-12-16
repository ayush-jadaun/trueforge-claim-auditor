// Dev fixtures, used only with ?mock=1. Shapes follow the API contract (plan section 3); the audit objects are real
// engine output for sample-settlement-pdf and sample-normal. Nothing here is used in a normal session.
import { buildView } from "../tf/events.js";

const now = () => new Date().toISOString();
const minsAgo = (m) => new Date(Date.now() - m * 60000).toISOString();
const secAgo = (s) => Date.now() / 1000 - s;

const P43 = "BASIC §4.3 If room rent exceeds limit, associated medical expenses are paid in the same proportion (not applied to pharmacy, consumables, implants, diagnostics — IRDAI Master Circular 2020)";
const P41 = "BASIC §4.1 Room rent limited to 1% of Sum Insured per day";
const PROP = "proportionate deduction: paid at 3,000.00/6,000.00 = 0.5000 of billed";

const line = (row, description, category, billed, admissible, reason = "", clause = "") => ({ row, description, category, billed, admissible, deduction: billed - admissible, reason, clause, source: `bill.csv row ${row}` });
const sline = (bill_row, description, category, billed, ours, insurer_paid, verdict, reason_code, insurer_clause = "") => ({
  bill_row, description, category, billed, ours, insurer_paid, insurer_deducted: billed - insurer_paid, over_deducted: Math.max(0, ours - insurer_paid), verdict, reason_code, insurer_clause, our_reason: "", our_clause: "", source: `settlement.pdf p.1 row ${bill_row}; bill.csv row ${bill_row}`,
});

const AUDIT_SPDF = {
  status: "ok",
  case: "SAMPLE-SETTLEMENT-PDF",
  policy: "Synthetic Shield Basic (fictional insurer: DemoCare Insurance Co.)",
  flags: [
    { flag: "OVER_DEDUCTED", detail: "row 5 ('Pharmacy'): insurer paid 7,500.00, policy allows 15,000.00 — over-deducted by 7,500.00 (insurer: PROPORTIONATE)", source: "settlement.pdf p.1 row 5", row: 5, amount: 7500 },
    { flag: "PROPORTIONATE_NOT_ALLOWED", detail: "row 5 (pharmacy) may not be cut proportionately", source: "settlement.pdf p.1 row 5", rule: "REG-NO-PROP-NON-AME" },
  ],
  lines: [
    line(1, "Private Room Rent", "room_rent", 24000, 12000, "room rent 6,000.00/day capped at 3,000.00/day (4 days)", P41),
    line(2, "Nursing Charges", "nursing", 4000, 2000, PROP, P43),
    line(3, "Surgeon Fee", "surgeon_fee", 20000, 10000, PROP, P43),
    line(4, "OT Charges", "ot_charges", 10000, 5000, PROP, P43),
    line(5, "Pharmacy", "pharmacy", 15000, 15000),
    line(6, "Ultrasound Abdomen", "diagnostics", 3000, 3000),
    line(7, "Syringe consumables", "consumables", 2000, 2000),
  ],
  summary: {
    billed: { value: 78000, source: "sum of 7 bill rows (csv)" },
    admissible_before_copay: { value: 49000, source: "sum of 'admissible' column of line table" },
    sublimit_applied: { value: 49000, source: "no sub-limit for this procedure" },
    copay_pct: { value: 10, source: "BASIC §6.1 Co-payment of 10% on every admissible claim" },
    copay_amount: { value: 4900, source: "10% x 49,000.00" },
    payable: { value: 44100, source: "after sub-limit minus co-pay" },
    insurer_paid: { value: 37350, source: "claim.json:insurer_settled_amount" },
    shortfall: { value: 6750, source: "payable minus insurer paid" },
  },
  missing_documents: [],
  recommended_action: "grievance",
  settlement: {
    decision: "partly_settled",
    total_paid: 37350,
    rejection_reason: "",
    lines: [
      sline(1, "Private Room Rent", "room_rent", 24000, 12000, 12000, "agreed", "ROOM_RENT_CAP", "Clause 4.1 room rent above 1% of SI"),
      sline(2, "Nursing Charges", "nursing", 4000, 2000, 2000, "agreed", "PROPORTIONATE", "Clause 4.3 proportionate deduction"),
      sline(3, "Surgeon Fee", "surgeon_fee", 20000, 10000, 10000, "agreed", "PROPORTIONATE", "Clause 4.3 proportionate deduction"),
      sline(4, "OT Charges", "ot_charges", 10000, 5000, 5000, "agreed", "PROPORTIONATE", "Clause 4.3 proportionate deduction"),
      sline(5, "Pharmacy", "pharmacy", 15000, 15000, 7500, "over_deducted", "PROPORTIONATE", "Clause 4.3 proportionate deduction"),
      sline(6, "Ultrasound Abdomen", "diagnostics", 3000, 3000, 3000, "agreed", ""),
      sline(7, "Syringe consumables", "consumables", 2000, 2000, 2000, "agreed", ""),
    ],
    claim_level: [{ description: "Co-payment 10%", reason_code: "COPAY", insurer_deducted: 4150, ours: 4900, difference: -750, insurer_clause: "Clause 6.1 co-payment", source: "settlement.pdf p.1 row 8", verdict: "under_deducted" }],
    over_deducted_total: 7500,
  },
  rights: [{ rule: "REG-NO-PROP-NON-AME", title: "No proportionate deduction on pharmacy, consumables, implants, devices, diagnostics", summary: "Medicines, consumables, implants, medical devices and diagnostics are never cut in proportion to room rent.", circular: "IRDAI circular on proportionate deduction norms, June 2020", verified: false, why: "row 5 (pharmacy) may not be cut proportionately" }],
};

const PLAIN_SPDF = {
  verdict: "underpaid",
  headline: "The insurer underpaid you by ₹6,750.",
  summary: "Three of their four cuts follow your policy. The fourth doesn't: they halved your medicines because your room cost more than your limit, and that's not allowed.",
  money: { billed: 78000, allows: 44100, paid: 37350, owed: 6750 },
  cuts: [
    { key: "pharmacy_proportionate", label: "Medicines halved — not allowed", verdict: "too_much", amount: 7500, rows: [5], clause: P43, why: "The insurer paid half your pharmacy bill because your room cost more than your limit. Medicines, consumables, implants and tests are never reduced because of the room.", rule: "REG-NO-PROP-NON-AME" },
    { key: "room_rent_cap", label: "Room cost twice your limit", verdict: "correct", amount: 12000, rows: [1], clause: P41, why: "Your plan pays room rent up to ₹3,000 a day. The room was ₹6,000 a day for 4 days.", rule: "ROOM_RENT_CAP" },
    { key: "proportionate", label: "Doctor, OT, nursing paid at 50%", verdict: "correct", amount: 17000, rows: [2, 3, 4], clause: P43, why: "When the room is over the limit, charges tied to the room are paid in the same ratio: ₹3,000 ÷ ₹6,000 = 50%.", rule: "PROPORTIONATE" },
    { key: "copay", label: "10% co-pay (your share)", verdict: "correct", amount: 4900, rows: [], clause: "BASIC §6.1 Co-payment of 10% on every admissible claim", why: "10% of the allowed ₹49,000. This is part of your plan, not a deduction to dispute.", rule: "COPAY" },
  ],
  problems: [],
  next: [
    { id: "grievance", label: "Ask the insurer for the ₹6,750", sub: "I'll draft a grievance. You read it before anything is sent.", recommended: true, instruction: "Draft and submit the grievance for claim sample-settlement-pdf" },
    { id: "explain", label: "Explain the room-rent rule first", sub: "In plain words, with your numbers.", recommended: false, instruction: "Explain the room-rent rule for claim sample-settlement-pdf in plain words" },
    { id: "report", label: "Just give me the report", sub: "Nothing is sent.", recommended: false, instruction: "Give me the audit report for claim sample-settlement-pdf; do not send anything" },
  ],
  policy: { id: "basic", name: "Synthetic Shield Basic", insurer: "DemoCare Insurance Co." },
  facts: { days: 4, rows: 7, files: ["bill.csv", "settlement.pdf"] },
};

const AUDIT_NORMAL = {
  status: "ok",
  case: "SAMPLE-NORMAL",
  policy: "Synthetic Shield Plus (fictional insurer: DemoCare Insurance Co.)",
  flags: [],
  lines: [
    line(1, "Room Rent", "room_rent", 18000, 18000),
    line(2, "Nursing Charges", "nursing", 4500, 4500),
    line(3, "Consultation", "doctor_fee", 3000, 3000),
    line(4, "Pharmacy", "pharmacy", 12500, 12500),
    line(5, "Blood Test CBC", "diagnostics", 1200, 1200),
    line(6, "Admission Kit", "non_payable", 800, 0, "non-payable item (IRDAI List I)", "PLUS §5.1 Items in IRDAI List I (non-medical / non-payable) are excluded"),
  ],
  summary: {
    billed: { value: 40000, source: "sum of 6 bill rows (csv)" },
    admissible_before_copay: { value: 39200, source: "sum of 'admissible' column of line table" },
    sublimit_applied: { value: 39200, source: "no sub-limit for this procedure" },
    copay_pct: { value: 0, source: "no co-pay applies" },
    copay_amount: { value: 0, source: "0% x 39,200.00" },
    payable: { value: 39200, source: "after sub-limit minus co-pay" },
    insurer_paid: { value: 35000, source: "claim.json:insurer_settled_amount" },
    shortfall: { value: 4200, source: "payable minus insurer paid" },
  },
  recommended_action: "grievance",
  missing_documents: [],
  rights: [],
};

const PLAIN_NORMAL = {
  verdict: "underpaid",
  headline: "The insurer underpaid you by ₹4,200.",
  summary: "Your policy allows ₹39,200 of the ₹40,000 bill. Only the admission kit is rightly excluded, but the insurer paid ₹35,000.",
  money: { billed: 40000, allows: 39200, paid: 35000, owed: 4200 },
  cuts: [{ key: "non_payable", label: "Admission kit not covered", verdict: "correct", amount: 800, rows: [6], clause: "PLUS §5.1 Items in IRDAI List I (non-medical / non-payable) are excluded", why: "Admission kits are on IRDAI's list of non-payable items.", rule: "NON_PAYABLE" }],
  problems: [],
  next: [{ id: "grievance", label: "Ask the insurer for the ₹4,200", sub: "I'll draft a grievance. You read it before anything is sent.", recommended: true, instruction: "Draft and submit the grievance for claim sample-normal" }],
  policy: { id: "plus", name: "Synthetic Shield Plus", insurer: "DemoCare Insurance Co." },
  facts: { days: 3, rows: 6, files: ["bill.csv"] },
};

const LETTER = `Dear Grievance Redressal Officer,

I am writing about the settlement of my reimbursement claim SAMPLE-SETTLEMENT-PDF under the Synthetic Shield Basic policy. You settled ₹37,350 against a bill of ₹78,000.

I accept the room-rent cap (§4.1), the proportionate deduction on nursing, surgeon and OT charges (§4.3), and the 10% co-payment (§6.1).

However, row 5 of your settlement letter pays ₹7,500 of a ₹15,000 pharmacy bill, citing proportionate deduction. Clause §4.3 of the policy states that this deduction is "not applied to pharmacy, consumables, implants, diagnostics", in line with the IRDAI circular on proportionate deduction norms (June 2020).

After the 10% co-payment, the amount payable under the policy is ₹44,100. I request that you pay the balance of ₹6,750 and reply within 14 days as required.

Yours faithfully,
[Policyholder name]`;

// ------------------------------------------------------------------ mock TrueForge state (one paused session)
const SID = "ses_mock_spdf";
const state = {
  sessions: {
    [SID]: { id: SID, title: "Audit sample-settlement-pdf · DeepSeek V4.1 Flash · try 1", created_at: minsAgo(3), metadata: { case_id: "sample-settlement-pdf", run_id: "a1b2c3d4e5", launcher: "claim-auditor" }, source: null, events: [] },
  },
  grievanceRef: null,
  reply: null,
  refusals: 0,
  trustedUntil: null,
  watcherRuns: [{ id: "run_w1", status: "triggered", session_id: null, scheduled_for: minsAgo(60 * 20), triggered_at: minsAgo(60 * 20), created_at: minsAgo(60 * 20), reason: null }],
};

let seq = 0;
const ev = (turnId, event) => ({ turnId, event: { id: `ev${++seq}`, createdAt: now(), threadId: "main", ...event } });
const call = (id, tool, args) => ({ id, type: "function", function: { name: "call_tool", arguments: JSON.stringify({ tool_name: tool, arguments: args }) }, toolInfo: { type: "truefoundry-system", name: "call_tool" } });

function seed() {
  const T = "turn_1";
  const C = "sample-settlement-pdf";
  const e = state.sessions[SID].events;
  e.push(ev(T, { type: "turn.created", turnId: T, input: [{ type: "user.message", content: "Audit claim sample-settlement-pdf. They paid much less than I expected." }], state: { status: "running" } }));
  const steps = [["c1", "get_claim", { case_id: C }], ["c2", "read_settlement_pdf", { case_id: C }], ["c3", "audit_claim", { case_id: C }], ["c4", "verify_text", { case_id: C, text: "…", kind: "grievance" }]];
  for (const [id, tool, args] of steps) {
    e.push(ev(T, { type: "model.message", content: null, toolCalls: [call(id, tool, args)] }));
    e.push(ev(T, { type: "tool.response", toolCallId: id, content: JSON.stringify({ ok: true }) }));
  }
  e.push(ev(T, { type: "model.message", content: null, toolCalls: [call("c5", "submit_grievance", { case_id: C, text: LETTER })] }));
  e.push(ev(T, { type: "tool.approval_required", toolCalls: [{ id: "c5", sourceEventId: `ev${seq}` }] }));
  e.push(ev(T, { type: "turn.update", state: { status: "paused" } }));
}
seed();

// A second paused session: a record-keeping tool (trustable), so the "Don't ask again for 10 minutes" box shows.
const SID2 = "ses_mock_pdfbill";
state.sessions[SID2] = { id: SID2, title: "Audit sample-pdf-bill · DeepSeek V4.1 Flash · try 1", created_at: minsAgo(6), metadata: { case_id: "sample-pdf-bill", launcher: "claim-auditor" }, source: null, events: [] };
(function seed2() {
  const T = "turn_1";
  const C = "sample-pdf-bill";
  const e = state.sessions[SID2].events;
  e.push(ev(T, { type: "turn.created", turnId: T, input: [{ type: "user.message", content: "Audit claim sample-pdf-bill." }], state: { status: "running" } }));
  e.push(ev(T, { type: "model.message", content: null, toolCalls: [call("p1", "read_bill_pdf", { case_id: C })] }));
  e.push(ev(T, { type: "tool.response", toolCallId: "p1", content: "{}" }));
  e.push(ev(T, { type: "model.message", content: null, toolCalls: [call("p2", "save_extracted_bill", { case_id: C, rows: [{}, {}, {}, {}, {}, {}, {}], file: "bill.pdf" })] }));
  e.push(ev(T, { type: "tool.approval_required", toolCalls: [{ id: "p2", sourceEventId: `ev${seq}` }] }));
  e.push(ev(T, { type: "turn.update", state: { status: "paused" } }));
})();

// A third session: the agent asked which claim (ask_user_question -> tool.response_required), as seen on a live
// TrueForge. Open it with ?mock=1 at /session/ses_mock_question (or from Approvals).
const SID3 = "ses_mock_question";
state.sessions[SID3] = { id: SID3, title: "Audit · DeepSeek V4.1 Flash · try 1", created_at: minsAgo(2), metadata: { launcher: "claim-auditor" }, source: null, events: [] };
(() => {
  const T = "turn_q1";
  const e = state.sessions[SID3].events;
  e.push(ev(T, { type: "turn.created", turnId: T, input: [{ type: "user.message", content: "Please check my claim, they cut a lot.\n\n[Selected claim in the app: x. The message is about this claim; never ask for a case id.]" }], state: { status: "running" } }));
  e.push(ev(T, { type: "model.message", content: "I need to know which case you mean. Let me look up your cases.", toolCalls: [call("q0", "list_cases", {})] }));
  e.push(ev(T, { type: "tool.response", toolCallId: "q0", content: "{}" }));
  e.push(ev(T, { type: "model.message", content: "I see several cases. Which one is yours?", toolCalls: [{ id: "q1", type: "function", function: { name: "ask_user_question", arguments: JSON.stringify({ question: "Which claim case would you like me to audit?", options: ["sample-settlement-pdf", "sample-normal", "sample-pdf-bill"] }) }, toolInfo: { type: "truefoundry-system", name: "ask_user_question" } }] }));
  e.push(ev(T, { type: "tool.response_required", toolCalls: [{ id: "q1", sourceEventId: `ev${seq}` }] }));
  e.push(ev(T, { type: "turn.update", state: { status: "paused" } }));
})();

function finishQuestion(q, content) {
  const s = state.sessions[q.session_id];
  const T = q.turn_id;
  s.events.push(ev(T, { type: "user.tool_response", toolCallId: q.tool_call_id, content }));
  s.events.push(ev(T, { type: "turn.update", state: { status: "running" } }));
  setTimeout(() => {
    s.events.push(ev(T, { type: "model.message", content: `Thanks, checking ${content}. (Mock: the audit would continue here.)` }));
    s.events.push(ev(T, { type: "turn.done", state: { status: "done" } }));
  }, 1200);
}

const TRUSTABLE = new Set(["save_extracted_bill", "set_row_category"]);

function view(sid) {
  const s = state.sessions[sid];
  if (!s) {
    const err = new Error("session not found");
    err.statusCode = 404;
    throw err;
  }
  return { source: "mock", ...buildView(s.events, sid) };
}

function lastTurn(sid) {
  const v = view(sid);
  return v.turns[v.turns.length - 1];
}

function finishApproval(a, allow, reason) {
  const s = state.sessions[a.session_id];
  const T = a.turn_id;
  s.events.push(ev(T, { type: "user.tool_approval", toolCallId: a.tool_call_id, approval: allow ? { status: "allow" } : { status: "deny", reason } }));
  s.events.push(ev(T, { type: "turn.update", state: { status: "running" } }));
  if (allow && a.tool_name === "submit_grievance") {
    state.grievanceRef = state.grievanceRef || `GRV-sample-settlement-pdf-${new Date().toISOString().slice(0, 10).replace(/-/g, "")}`;
    s.events.push(ev(T, { type: "tool.response", toolCallId: a.tool_call_id, content: JSON.stringify({ submitted: true, reference: state.grievanceRef, channel: "mock insurer grievance portal (outbox/insurer)" }) }));
    s.events.push(ev(T, { type: "model.message", content: `Done — filed with DemoCare as ${state.grievanceRef}. They have 14 days to reply. If they refuse or stay silent, I'll prepare a Bima Bharosa complaint for you to approve.\n\nResult: grievance submitted | ${state.grievanceRef}` }));
  } else if (allow && /^file_/.test(a.tool_name)) {
    const ref = `${a.tool_name === "file_ombudsman_complaint" ? "OMB" : "BB"}-${a.arguments.case_id}-${Date.now()}`;
    s.events.push(ev(T, { type: "tool.response", toolCallId: a.tool_call_id, content: JSON.stringify({ submitted: true, reference: ref }) }));
    s.events.push(ev(T, { type: "model.message", content: `${a.arguments.case_id}: filed with reference ${ref}.\n\nResult: 1 due · 1 filed · 0 not handled` }));
  } else if (allow) {
    s.events.push(ev(T, { type: "tool.response", toolCallId: a.tool_call_id, content: JSON.stringify({ saved: true }) }));
    s.events.push(ev(T, { type: "model.message", content: "Saved the bill rows. (Mock: the audit would continue here.)" }));
  } else if (reason && LETTER_TOOLS_MOCK.has(a.tool_name) && state.refusals < 2) {
    // Denied with a reason: the agent redrafts and asks again (at most 2 redrafts).
    state.refusals += 1;
    s.events.push(ev(T, { type: "tool.response", toolCallId: a.tool_call_id, content: JSON.stringify({ denied: true, reason }) }));
    const id = `${a.tool_call_id}r${state.refusals}`;
    setTimeout(() => {
      const text = /^Use exactly this text:/.test(reason) ? reason.replace(/^Use exactly this text:\s*/, "") : `${a.arguments.text}\n\n(Redraft ${state.refusals}: ${reason})`;
      s.events.push(ev(T, { type: "model.message", content: null, toolCalls: [call(id, a.tool_name, { ...a.arguments, text })] }));
      s.events.push(ev(T, { type: "tool.approval_required", toolCalls: [{ id, sourceEventId: `ev${seq}` }] }));
      s.events.push(ev(T, { type: "turn.update", state: { status: "paused" } }));
    }, 2500);
    return;
  } else {
    s.events.push(ev(T, { type: "tool.response", toolCallId: a.tool_call_id, content: JSON.stringify({ denied: true, reason }) }));
    s.events.push(ev(T, { type: "model.message", content: reason ? `Understood. Nothing was sent. You said: "${reason}".` : "Understood. Nothing was sent." }));
  }
  s.events.push(ev(T, { type: "turn.done", state: { status: "done" } }));
}

const LETTER_TOOLS_MOCK = new Set(["submit_grievance", "send_document_request", "file_bima_bharosa_complaint", "file_ombudsman_complaint"]);

function trust(a, minutes) {
  if (!minutes) return {};
  if (!TRUSTABLE.has(a.tool_name)) {
    const e = new Error("Letters and complaints are always asked one by one. Approve this one on its own.");
    e.status = 400;
    throw e;
  }
  state.trustedUntil = new Date(Date.now() + minutes * 60000).toISOString().replace(/\.\d+Z$/, "Z");
  return { trusted_until: state.trustedUntil };
}

// The escalation watcher started from the app with "Escalate only: <ids>": pauses at the first gated filing.
function startWatcher(text) {
  const sid = `ses_mock_watch_${Date.now().toString(36)}`;
  const ids = (String(text).match(/^Escalate only:\s*(.+)$/) || [, ""])[1].split(",").map((x) => x.trim()).filter(Boolean);
  state.sessions[sid] = { id: sid, title: `Escalation watcher · ${ids.join(", ") || "none"}`, created_at: now(), metadata: { launcher: "bimaaudit-ui", agent: "claim-escalation-watcher" }, source: null, events: [] };
  const s = state.sessions[sid];
  const T = "turn_1";
  s.events.push(ev(T, { type: "turn.created", turnId: T, input: [{ type: "user.message", content: text }], state: { status: "running" } }));
  setTimeout(() => {
    s.events.push(ev(T, { type: "model.message", content: null, toolCalls: [call("w1", "list_open_grievances", {})] }));
    s.events.push(ev(T, { type: "tool.response", toolCallId: "w1", content: "{}" }));
    if (!ids.length) {
      s.events.push(ev(T, { type: "model.message", content: "Nothing escalated." }));
      s.events.push(ev(T, { type: "turn.done", state: { status: "done" } }));
      return;
    }
    const first = ids[0];
    const tool = first === "sample-rejected" ? "file_ombudsman_complaint" : "file_bima_bharosa_complaint";
    s.events.push(ev(T, { type: "model.message", content: null, toolCalls: [call("w2", tool, { case_id: first, text: `Complaint about grievance on claim ${first.toUpperCase()}.\n\nThe insurer has not resolved my grievance within the time allowed. I request a review.\n\nYours faithfully,\n[Policyholder name]` })] }));
    s.events.push(ev(T, { type: "tool.approval_required", toolCalls: [{ id: "w2", sourceEventId: `ev${seq}` }] }));
    s.events.push(ev(T, { type: "turn.update", state: { status: "paused" } }));
  }, 1500);
  return { session_id: sid };
}

export function createMockTf() {
  return {
    name: "mock",
    async ping() {
      return true;
    },
    async listSessions() {
      return Object.values(state.sessions).map((s) => ({ id: s.id, title: s.title, created_at: s.created_at, status: view(s.id).status, metadata: s.metadata, source: s.source }));
    },
    async sessionView(sid) {
      return view(sid);
    },
    async pendingApprovals(sid) {
      return view(sid).pending;
    },
    async allApprovals() {
      const out = [];
      for (const s of Object.values(state.sessions)) for (const q of view(s.id).questions) out.push({ ...q, arguments: {}, case_id: s.metadata.case_id || null, kind_label: "Question", trustable: false, session_title: s.title, from_schedule: !!s.source, schedule_run_id: null, session: { id: s.id, title: s.title, metadata: s.metadata, source: s.source } });
      for (const s of Object.values(state.sessions)) for (const a of view(s.id).pending) out.push({ ...a, case_id: s.metadata.case_id || a.arguments.case_id, trustable: TRUSTABLE.has(a.tool_name), session_title: s.title, from_schedule: !!s.source, schedule_run_id: null, session: { id: s.id, title: s.title, metadata: s.metadata, source: s.source } });
      return out;
    },
    async approve(a, { trustMinutes } = {}) {
      const t = trust(a, trustMinutes);
      finishApproval(a, true);
      return { ok: true, allow: true, tool_name: a.tool_name, ...t };
    },
    async deny(a, reason) {
      finishApproval(a, false, reason);
      return { ok: true };
    },
    async answer(q, content) {
      if (!view(q.session_id).questions.some((x) => x.tool_call_id === q.tool_call_id)) {
        const e = new Error("this question is no longer open (already answered, or not found)");
        e.status = 409;
        throw e;
      }
      finishQuestion(q, String(content));
      return { ok: true, content: String(content) };
    },
    async sendMessage(sid, text) {
      const s = state.sessions[sid];
      const T = `turn_${s.events.length}`;
      s.events.push(ev(T, { type: "turn.created", turnId: T, input: [{ type: "user.message", content: text }], state: { status: "running" } }));
      setTimeout(() => {
        s.events.push(ev(T, { type: "model.message", content: null, toolCalls: [call(`m${seq}`, "audit_claim", { case_id: s.metadata.case_id })] }));
        s.events.push(ev(T, { type: "tool.response", toolCallId: `m${seq - 1}`, content: "{}" }));
        s.events.push(ev(T, { type: "model.message", content: "(Mock reply.) If the insurer refuses or doesn't answer within 14 days, you can complain on IRDAI Bima Bharosa, and after that to the Insurance Ombudsman — free, for claims up to ₹50 lakh." }));
        s.events.push(ev(T, { type: "turn.done", state: { status: "done" } }));
      }, 1200);
      return { ok: true };
    },
    async listSchedules() {
      return [
        { id: "sch_esc", name: "claim-escalation-watcher", agent: "claim-escalation-watcher", cron: "0 9 * * *", timezone: "Asia/Kolkata", status: "active", task: "Check open grievances and escalate overdue ones", last_run: state.watcherRuns[0] },
        { id: "sch_inbox", name: "claim-inbox-watcher", agent: "claim-auditor-batch", cron: "0 * * * *", timezone: "Asia/Kolkata", status: "paused", task: "Audit every new claim folder", last_run: null },
      ];
    },
    async runSchedule(name) {
      const run = { id: `run_${Date.now()}`, status: "triggered", session_id: null, scheduled_for: now(), triggered_at: now(), created_at: now(), reason: null };
      if (name === "claim-escalation-watcher") state.watcherRuns.unshift(run);
      return { run, session_id: null };
    },
    async startAgentTask(agent, text) {
      return startWatcher(text);
    },
    async listScheduleRuns(name) {
      return name === "claim-escalation-watcher" ? state.watcherRuns.slice(0, 5) : [];
    },
  };
}

const mockTf = createMockTf();

// ------------------------------------------------------------------ mock launcher API
const CASES = [
  ["sample-settlement-pdf", "csv", true],
  ["sample-normal", "csv", true],
  ["sample-missing-docs", "csv", true],
  ["sample-trap-policy", "csv", true],
  ["sample-pdf-bill", "pdf", false],
  ["sample-policy-pdf", "csv", false],
  ["sample-estimate", "csv", false],
].map(([case_id, bill, audited]) => ({ case_id, bill, audited }));

function claims() {
  const waiting = view(SID).pending.length > 0;
  const sent = !!state.grievanceRef;
  const row = (o) => ({ claim_id: o.case_id.toUpperCase(), policy_name: "Synthetic Shield Plus", bill: "csv", audited: false, verdict: null, billed: null, allows: null, paid: null, owed: null, status_label: "Not audited", stage: "new", updated_at: secAgo(3600 * 5), grievance: null, ...o });
  return [
    row({ case_id: "sample-settlement-pdf", policy_name: "Synthetic Shield Basic", audited: true, verdict: "underpaid", billed: 78000, allows: 44100, paid: 37350, owed: 6750, status_label: waiting ? "Letter waiting for you" : sent ? "Grievance sent" : "Underpaid", stage: waiting ? "waiting_for_you" : sent ? "with_insurer" : "audited", updated_at: secAgo(120), grievance: sent ? { reference: state.grievanceRef, filed_at: secAgo(60), days_left: 14 } : null }),
    row({ case_id: "sample-normal", audited: true, verdict: "underpaid", billed: 40000, allows: 39200, paid: 35000, owed: 4200, status_label: "Grievance sent", stage: "with_insurer", updated_at: secAgo(86400 * 5), grievance: { reference: "GRV-sample-normal-20261208", filed_at: secAgo(86400 * 5), days_left: 9 } }),
    row({ case_id: "sample-missing-docs", audited: true, verdict: "missing_documents", status_label: "Documents missing", stage: "audited", updated_at: secAgo(18 * 60) }),
    row({ case_id: "sample-trap-policy", policy_name: "Synthetic Trap Policy", audited: true, verdict: "human_review", status_label: "Policy breaks a rule", stage: "audited", updated_at: secAgo(3600) }),
    row({ case_id: "sample-pdf-bill", bill: "pdf" }),
    row({ case_id: "sample-policy-pdf", policy_name: "Metro Care (imported)" }),
    row({ case_id: "sample-estimate", verdict: null, status_label: "Not audited" }),
  ];
}

function grievances() {
  const items = [
    {
      case_id: "sample-normal", reference: "GRV-sample-normal-20261208", filed_at: "2026-12-08", age_days: 5, reply: null, status: "wait", days_left_in_window: 9, follow_up_date: "2026-12-22", amount_in_dispute: 4200,
      routes: [
        { name: "IRDAI Bima Bharosa", eligible: false, reason: "The insurer has 14 days to reply (until 22 Dec 2026).", rule: "IRDAI Master Circular 2024: 14-day grievance resolution", from: "2026-12-22" },
        { name: "Insurance Ombudsman", eligible: false, reason: "Opens if the insurer rejects, or does not reply within one month.", rule: "Insurance Ombudsman Rules 2017, Rule 14(3)", from: "2027-01-08", deadline: "2028-01-08" },
      ],
      filed: { bima_bharosa: null, ombudsman: null }, due: false,
    },
  ];
  items.push(
    {
      case_id: "sample-late-reply", reference: "GRV-sample-late-reply-20261110", filed_at: "2026-11-10", age_days: 33, reply: null, status: "bima_bharosa", days_left_in_window: null, follow_up_date: null, amount_in_dispute: 5200,
      routes: [
        { name: "IRDAI Bima Bharosa", eligible: true, reason: "Grievance not resolved to your satisfaction within 14 days", rule: "IRDAI Master Circular 2024: 14-day grievance resolution" },
        { name: "Insurance Ombudsman", eligible: false, reason: "Insurer has one month to reply; possible from 2026-12-10", rule: "Insurance Ombudsman Rules 2017, Rule 14(3)", from: "2026-12-16" },
      ],
      filed: { bima_bharosa: null, ombudsman: null }, due: true, detail: "Register the complaint on Bima Bharosa. Ombudsman possible from 2026-12-16.",
    },
    {
      case_id: "sample-rejected", reference: "GRV-sample-rejected-20261020", filed_at: "2026-10-20", age_days: 54, reply: { decision: "rejected", reply_date: "2026-11-02", paid: 0 }, status: "ombudsman", days_left_in_window: 324, follow_up_date: null, amount_in_dispute: 12400,
      routes: [
        { name: "IRDAI Bima Bharosa", eligible: true, reason: "Insurer rejected the grievance", rule: "IRDAI Master Circular 2024" },
        { name: "Insurance Ombudsman", eligible: true, reason: "Insurer rejected the grievance", rule: "Insurance Ombudsman Rules 2017, Rule 14(3); Rule 17(3)", deadline: "2027-11-02" },
      ],
      filed: { bima_bharosa: null, ombudsman: null }, due: true, detail: "File with the Insurance Ombudsman by 2027-11-02 (and/or Bima Bharosa).",
    },
    {
      case_id: "sample-bad-reply", reference: "GRV-sample-bad-reply-20261201", filed_at: "2026-12-01", age_days: 12, reply: null, status: "invalid", days_left_in_window: null, follow_up_date: null, amount_in_dispute: null,
      routes: [], filed: { bima_bharosa: null, ombudsman: null }, due: false, detail: "insurer_reply.json: reply_date is not a date (YYYY-MM-DD)",
    }
  );
  if (state.grievanceRef) items.unshift({ ...items[0], case_id: "sample-settlement-pdf", reference: state.grievanceRef, filed_at: now().slice(0, 10), age_days: 0, days_left_in_window: 14, amount_in_dispute: 6750 });
  if (state.reply) items[items.length - 1] = { ...items[items.length - 1], reply: state.reply, status: state.reply.decision === "accepted" ? "resolved" : "bima_bharosa", due: state.reply.decision !== "accepted" };
  return { as_of: now().slice(0, 10), items };
}

// GET /api/portfolio (claimaudit/portfolio.py): counts and the headline come from the engine, never the UI
function portfolio() {
  return {
    claims: 6, audited: 4, underpaid_count: 2, owed_total: 10950, need_documents: 1, stopped: 1,
    headline: "6 claims · ₹10,950 underpaid in total · 1 needs documents · 1 stopped",
    rows: [
      { case_id: "sample-settlement-pdf", verdict: "underpaid", owed: 6750, next_step: state.grievanceRef ? "Track the insurer's reply" : "Send a grievance to the insurer" },
      { case_id: "sample-normal", verdict: "underpaid", owed: 4200, next_step: "Track the insurer's reply" },
      { case_id: "sample-missing-docs", verdict: "missing_documents", owed: 0, next_step: "Ask the hospital for the missing documents" },
      { case_id: "sample-trap-policy", verdict: "human_review", owed: 0, next_step: "Check the policy clause that breaks an IRDAI rule" },
      { case_id: "sample-pdf-bill", verdict: "stopped", owed: null, next_step: "Read the bill PDF first" },
      { case_id: "sample-policy-pdf", verdict: "paid_correctly", owed: 0, next_step: null },
    ],
  };
}

// docs/fanout.json as written by scripts/measure_fanout.py
const FANOUT = {
  measured_at: "2026-12-13T08:12:40Z", model: "azure-foundry/deepseek-v4-1-flash-2", cases: ["c18-letter-agrees", "c19-letter-overdeducts-pdf", "c25-letter-pharmacy-proportionate"], runs: 1,
  sequential: { seconds: 96.4, turns: 14, sub_agents: 0, tokens_in: 61234, tokens_out: 4120, all_done: true, runs: [] },
  fanout: { seconds: 38.2, turns: 9, sub_agents: 3, tokens_in: 70110, tokens_out: 4630, all_done: true, runs: [] },
  speedup: 2.52, valid: true,
};

function approvalsApi() {
  const KL = { submit_grievance: "Grievance to insurer", send_document_request: "Document request", file_bima_bharosa_complaint: "Bima Bharosa complaint", file_ombudsman_complaint: "Ombudsman complaint", save_extracted_bill: "Save the bill read from the PDF", set_row_category: "Set a bill row's category" };
  return mockTf.allApprovals().then((list) => list.map(({ session, ...a }) => ({ ...a, kind_label: a.kind === "question" ? "Question" : KL[a.tool_name] || a.tool_name }))); // the real endpoint has no nested session
}

const run = () => ({
  run_id: "a1b2c3d4e5", case_id: "sample-settlement-pdf", instruction: "Audit claim sample-settlement-pdf. They paid much less than I expected.",
  state: view(SID).pending.length ? "waiting_approval" : "done", step: view(SID).pending.length ? "waiting for your approval in TrueForge" : "finished",
  events: [{ t: 0.1, text: "starting Model 1 (DeepSeek V4.1 Flash)" }, { t: 0.4, text: "session started" }, { t: 2.1, text: "calling get_claim" }, { t: 4.0, text: "calling read_settlement_pdf" }, { t: 6.2, text: "calling audit_claim" }, { t: 9.8, text: "calling verify_text" }, { t: 10.2, text: "waiting for your approval in TrueForge" }],
  notices: [], attempts: [{ slot: 1, model: "azure-foundry/deepseek-v4-1-flash-2", session_id: SID, outcome: "running", detail: "", seconds: 10.2, session_url: `http://localhost:8790/sessions/${SID}` }],
  model: "azure-foundry/deepseek-v4-1-flash-2", model_label: "DeepSeek V4.1 Flash", slot: 1, attempt: 1, session_id: SID, session_url: `http://localhost:8790/sessions/${SID}`, tokens_in: 18234, tokens_out: 1420, result_line: "", error: "", elapsed: 10.2,
});

const IRDAI_ISSUER = { issued_by: "IRDAI", issuer: "Insurance Regulatory and Development Authority of India", about: "India's insurance regulator, set up by Parliament under the IRDA Act, 1999" };
const GAZETTE = { official_url: "https://egazette.gov.in/WriteReadData/2024/253325.pdf", official_source: "Gazette of India, Extraordinary, Part III Section 4, 22 March 2024 (F. No. IRDAI/Reg/8/202/2024)" };
const PRODUCTS_COPY = "https://taxguru.in/corporate-law/insurance-regulatory-development-authority-india-insurance-products-regulations-2024.html";
const RULES = [
  { rule: "REG-PED-36", title: "Pre-existing disease waiting period at most 36 months", summary: "For disclosed pre-existing diseases, the waiting period is capped at 36 months of continuous coverage.", circular: "IRDAI (Insurance Products) Regulations 2024, Schedule III, para 7", source_url: PRODUCTS_COPY, verified: true, status: "source_checked", type: "max_waiting", applies_from: "2024-04-01", ...IRDAI_ISSUER, ...GAZETTE, check: { result: "no_conflict" } },
  { rule: "REG-MORATORIUM-60", title: "Moratorium after 60 months of continuous cover", summary: "General and health insurers face limits on non-disclosure and misrepresentation challenges after 60 continuous months, except established fraud.", circular: "IRDAI (Insurance Products) Regulations 2024, Schedule III, para 8", source_url: PRODUCTS_COPY, verified: true, status: "source_checked", type: "process", applies_from: "2024-04-01", ...IRDAI_ISSUER, ...GAZETTE, check: { result: "information" } },
  { rule: "REG-NO-PROP-NON-AME", title: "Historical guidance - No proportionate deduction on pharmacy, consumables, implants, devices, diagnostics", summary: "Synthetic comparison only. The historical norms exclude pharmacy, consumables, implants, devices and diagnostics from the associated expenses subject to proportional room cuts.", circular: "Superseded IRDAI/HLT/REG/CIR/151/06/2020, para 4-5", source_url: "https://taxguru.in/corporate-law/health-insurance-revised-norms-proportionate-deductions.html", verified: false, status: "superseded", type: "no_proportionate", applies_from: "2020-10-01", ...IRDAI_ISSUER, check: { result: "per_claim" } },
  { rule: "REG-CRC", title: "Committee review of repudiation and reasons for deductions", summary: "Repudiation requires approval by the Product Management Committee or its three-member Claims Review Committee. Ask for specific policy terms supporting repudiation or partial disallowance.", circular: "IRDAI Health Insurance Master Circular, 29 May 2024, chapter I, para 17(a)-(b)", source_url: "https://stableinvestor.com/wp-content/uploads/2024/06/Master-Circular-Health-Insurance-29052024.pdf", verified: true, status: "source_checked", type: "process", applies_from: "2024-05-29", ...IRDAI_ISSUER, official_url: "https://irdai.gov.in/web/guest/document-detail?documentId=4942918", official_source: "IRDAI circular IRDAI/HLT/CIR/PRO/84/5/2024, 29 May 2024 (irdai.gov.in)", check: { result: "information" } },
];
const RULE_DOCUMENTS = [
  { id: "ppi-master-circular-2024", match: "Protection of Policyholders", title: "Master Circular on Protection of Policyholders' Interests, 2024", reference: "IRDAI/PP&GR/CIR/MISC/117/9/2024, 5 September 2024", ...IRDAI_ISSUER, status: "in_force", official_url: "https://irdai.gov.in/web/guest/document-detail?documentId=5625747" },
  { id: "ombudsman-rules-2017", match: "Insurance Ombudsman Rules", title: "Insurance Ombudsman Rules, 2017 (as amended up to 9 November 2023)", reference: "G.S.R. 413(E), 25 April 2017; last amended by G.S.R. 828(E), 9 November 2023", issued_by: "Government of India", issuer: "Central Government (Ministry of Finance)", about: "Rules made by the Central Government under section 24 of the IRDA Act, 1999", status: "in_force", official_url: "https://www.cioins.co.in/notification/Insurance%20Ombudsman%20Rules,%202017%28%20as%20amended%20till%2009.11.2023%29.pdf" },
];

const POLICY_BASIC = {
  id: "basic", name: "Synthetic Shield Basic", insurer: "DemoCare Insurance Co.", wording_pdf: null,
  clauses: [
    { section: "2", number: "2.1", title: "Hospitalisation", text: "In-patient hospitalisation of at least 24 hours is covered up to the Sum Insured." },
    { section: "3", number: "3.1", title: "Waiting periods", text: "Pre-existing diseases are covered after 36 months of continuous cover." },
    { section: "4", number: "4.1", title: "Room, boarding and ICU", text: "Room rent, boarding and nursing expenses are limited to 1% of the Sum Insured per day." },
    { section: "4", number: "4.2", title: "Room, boarding and ICU", text: "Intensive Care Unit charges are limited to 2% of the Sum Insured per day." },
    { section: "4", number: "4.3", title: "Room, boarding and ICU", text: "If room rent exceeds limit, associated medical expenses are paid in the same proportion (not applied to pharmacy, consumables, implants, diagnostics — IRDAI Master Circular 2020)." },
    { section: "5", number: "5.1", title: "Exclusions", text: "Items in IRDAI List I (non-medical and non-payable items) are excluded." },
    { section: "6", number: "6.1", title: "Co-payment", text: "A co-payment of 10% applies to every admissible claim." },
    { section: "7", number: "7.1", title: "Sub-limits", text: "Cataract surgery is limited to INR 40,000 per eye." },
  ],
  regulator_check: [],
  regulator_rules: RULES,
};

function verify(body) {
  const figs = (String(body.text || "").match(/₹\s?\d[\d,]*/g) || []).length;
  return { ok: true, bad_figures: [], bad_percentages: [], missing: [], promises: [], instructions: [], warnings: [], figures_checked: figs, figures_total: figs, figures_ok: figs };
}

export async function mockApi(method, path, body) {
  await new Promise((r) => setTimeout(r, 120));
  const p = path.split("?")[0];
  const fail = (status, error) => {
    const e = new Error(error);
    e.status = status;
    e.body = { error };
    throw e;
  };
  let m;
  if (method === "GET") {
    if (p === "/api/health") return { ok: true };
    if (p === "/api/config") return { models: [{ slot: 1, name: "azure-foundry/deepseek-v4-1-flash-2", label: "DeepSeek V4.1 Flash" }, { slot: 2, name: "anthropic/claude-sonnet-5-5", label: "Claude Sonnet" }], trueforge_url: "http://localhost:8790", watchdog_seconds: 12 };
    if (p === "/api/cases") return CASES;
    if (p === "/api/runs") return [run()];
    if ((m = p.match(/^\/api\/runs\/(\w+)$/))) return m[1] === "a1b2c3d4e5" ? run() : fail(404, "unknown run");
    if ((m = p.match(/^\/api\/result\/([\w-]+)$/))) {
      const id = m[1];
      const actions = id === "sample-settlement-pdf" && state.grievanceRef ? [{ kind: "insurer", reference: state.grievanceRef, at: secAgo(30), text: LETTER }] : id === "sample-normal" ? [{ kind: "insurer", reference: "GRV-sample-normal-20261208", at: secAgo(86400 * 5), text: "Dear Grievance Redressal Officer, …" }] : [];
      if (id === "sample-settlement-pdf") return { case_id: id, audit: AUDIT_SPDF, plain: PLAIN_SPDF, mtime: secAgo(120), audited: true, actions };
      if (id === "sample-normal") return { case_id: id, audit: AUDIT_NORMAL, plain: PLAIN_NORMAL, mtime: secAgo(86400 * 5), audited: true, actions };
      if (CASES.some((c) => c.case_id === id)) return { case_id: id, audit: null, plain: null, mtime: null, audited: false, actions: [] };
      return fail(404, "unknown case");
    }
    if (p === "/api/overview") {
      const c = claims();
      return { claims_total: c.length, audited: c.filter((x) => x.audited).length, underpaid_count: 2, owed_total: 10950, open_grievances: state.grievanceRef ? 2 : 1, next_deadline: { case_id: "sample-normal", date: "2026-12-22", days_left: 9, what: "Insurer reply due · 14-day rule" } };
    }
    if (p === "/api/claims") return claims();
    if (p === "/api/grievances") return grievances();
    if (p === "/api/portfolio") return portfolio();
    if (p === "/api/fanout") return FANOUT;
    if (p === "/api/policies")
      return [
        { id: "basic", name: "Synthetic Shield Basic", insurer: "DemoCare Insurance Co.", wording_pdf: true, room: "1% of SI/day", copay: "10% on every claim", sub_limits: 1, to_question: 0 },
        { id: "plus", name: "Synthetic Shield Plus", insurer: "DemoCare Insurance Co.", wording_pdf: true, room: "No limit", copay: "None", sub_limits: 2, to_question: 0 },
        { id: "senior", name: "Synthetic Senior Care", insurer: "DemoCare Insurance Co.", wording_pdf: true, room: "1% of SI/day", copay: "20% from age 60", sub_limits: 1, to_question: 0 },
        { id: "trap", name: "Synthetic Saver", insurer: "DemoCare Insurance Co.", wording_pdf: false, room: "1% of SI/day", copay: "10% on every claim", sub_limits: 1, to_question: 3 },
      ];
    if ((m = p.match(/^\/api\/policy\/([\w-]+)$/))) return m[1] === "basic" ? POLICY_BASIC : { ...POLICY_BASIC, id: m[1], name: "Synthetic Shield Plus" };
    if (p === "/api/rules") return { regulator: { name: "IRDAI" }, rules: RULES, documents: RULE_DOCUMENTS };
    if (p === "/api/approvals") return approvalsApi();
    if (p === "/api/sessions") return mockTf.listSessions();
    if ((m = p.match(/^\/api\/sessions\/([\w-]+)\/pending$/))) return [...view(m[1]).pending, ...view(m[1]).questions];
    if (p === "/api/schedules") return mockTf.listSchedules();
    if ((m = p.match(/^\/api\/schedules\/([\w-]+)\/runs$/))) return mockTf.listScheduleRuns(m[1]);
  }
  if (method === "POST") {
    if (p === "/api/cases") {
      if (CASES.some((c) => c.case_id.toLowerCase() === String(body.case_id).toLowerCase())) return fail(409, `A claim named '${body.case_id}' already exists. Choose another name.`);
      return { case_id: body.case_id, files: body.files.map((f) => f.name).sort() };
    }
    if (p === "/api/runs") return run();
    if ((m = p.match(/^\/api\/runs\/(\w+)\/retry$/))) return run();
    if (p === "/api/verify") return verify(body);
    if ((m = p.match(/^\/api\/cases\/([\w-]+)\/insurer-reply$/))) {
      if (m[1] !== "sample-normal" && !(m[1] === "sample-settlement-pdf" && state.grievanceRef)) return fail(409, "no grievance has been filed for this case yet, so there is no reply to record");
      state.reply = { decision: body.decision, reply_date: body.reply_date || null, paid: body.paid || 0 };
      return { ok: true, reply: state.reply, escalation: { status: "bima_bharosa" } };
    }
    if ((m = p.match(/^\/api\/sessions\/([\w-]+)\/approval$/))) {
      const a = view(m[1]).pending.find((x) => x.tool_call_id === body.tool_call_id);
      if (!a) return fail(409, "this approval is no longer open (already answered, or not found)");
      if (body.trust_minutes !== undefined && !body.allow) return fail(400, "trust_minutes only goes with allow: true");
      let t = {};
      try {
        t = body.allow ? trust(a, body.trust_minutes) : {};
      } catch (e) {
        return fail(400, e.message);
      }
      finishApproval(a, body.allow, body.reason);
      return { ok: true, allow: body.allow, tool_name: a.tool_name, ...t };
    }
    if ((m = p.match(/^\/api\/sessions\/([\w-]+)\/messages$/))) return mockTf.sendMessage(m[1], body.text);
    if ((m = p.match(/^\/api\/sessions\/([\w-]+)\/answer$/))) {
      const q = view(m[1]).questions.find((x) => x.tool_call_id === body.tool_call_id);
      if (!q) return fail(409, "this question is no longer open (already answered, or not found)");
      const content = String(body.content || "").trim();
      if (!content || content.length > 1000) return fail(400, "content must be 1-1000 characters");
      return mockTf.answer(q, content);
    }
    if ((m = p.match(/^\/api\/schedules\/([\w-]+)\/run$/))) return mockTf.runSchedule(m[1]);
  }
  return fail(404, "not found");
}

export { lastTurn };
