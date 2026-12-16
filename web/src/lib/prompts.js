// Suggested questions, worked out from what is on screen instead of a fixed list: the claim's verdict and cuts, what
// has been sent, the policy's own limits, and what was already asked in this chat. Pure functions, no model call.
//
// Each suggestion is worded so the agent answers it with one tool it already has (what_if, room_limits,
// compare_policies, check_escalation, explain, search_policy, get_policy, scan_policy).
import { isEstimate } from "./runs.js";

const norm = (s) => String(s || "").toLowerCase().replace(/[\s?.!]+/g, " ").trim();

/** Drop suggestions already asked in this chat, keep the order, cap the count. */
export function fresh(list, asked = [], max = 3) {
  const seen = new Set(asked.map(norm));
  const out = [];
  for (const item of list) {
    const text = typeof item === "string" ? item : item.text;
    if (!text || seen.has(norm(text))) continue;
    seen.add(norm(text));
    out.push(item);
    if (out.length === max) break;
  }
  return out;
}

const hasLimit = (v) => !!v && !/^no(ne| limit)?$/i.test(String(v).trim());

/** Starter questions for a policy, from its own facts (GET /api/policies). */
export function policyStarters(policy) {
  const p = policy || {};
  const out = [{ icon: "doc", text: "Give me a short summary of this policy" }];
  out.push(hasLimit(p.room) ? { icon: "room", text: "Which hospital room can I pick without a deduction?" } : { icon: "room", text: "Is there any limit on room rent?" });
  out.push(hasLimit(p.copay) ? { icon: "pct", text: "How does the co-pay work on this policy?" } : { icon: "pct", text: "Is there a co-pay on this policy?" });
  if (p.sub_limits) out.push({ icon: "pie", text: "Which treatments have a sub-limit?" });
  out.push({ icon: "clock", text: "Which waiting periods apply?" });
  out.push(p.to_question ? { icon: "warn", text: `Which ${p.to_question} clause${p.to_question === 1 ? "" : "s"} can I question under IRDAI rules?` } : { icon: "shield", text: "Are any clauses unfair or against IRDAI rules?" });
  out.push({ icon: "mail", text: "Which documents do I need to file a claim?" });
  return out.slice(0, 6);
}

/** The words that start an email chat (claimaudit/routing.py EMAIL): one to each party a claim has. */
export const EMAIL = { hospital: "Email the hospital about this bill", insurer: "Email the insurer to explain the deductions" };
const AUDITED = ["underpaid", "paid_correctly", "overpaid", "missing_documents"];
/** Whether an email can be written for this claim: only from an audit that finished. */
export const canEmail = (plain) => !!plain && AUDITED.includes(plain.verdict);

/** Chips under an email chat: change the draft, or write to the other party. */
function emailFollowUps(instruction) {
  const other = /hospital|billing/i.test(String(instruction || "")) ? "insurer" : "hospital";
  return ["Write it again, shorter", "Write it again in a firmer tone", `Email the ${other} about this claim too`];
}

const cutQuestion = (c) => `Explain this cut: ${c.label}`;
const byPriority = (cuts) => [...(cuts || [])].sort((a, b) => (b.verdict === "too_much") - (a.verdict === "too_much") || Number(b.amount || 0) - Number(a.amount || 0));
const sentTo = (res, kind) => !!(res && (res.actions || []).some((a) => a.kind === kind));

/** What a claim's state suggests asking next. Shared by the start page and the chips under a chat. */
function claimQuestions({ row, plain, res }) {
  if (row && isEstimate(row) && !(plain && plain.verdict === "estimate")) {
    return [{ icon: "pie", text: "Estimate what I will pay before admission" }, { icon: "room", text: "Which room saves me the most?" }, { icon: "q", text: "What will the insurer not cover?" }];
  }
  if (!plain) {
    return [
      { icon: "pie", text: "They paid less than I expected" },
      { icon: "room", text: "Check the room rent deduction" },
      { icon: "mail", text: "Are any documents missing?" },
      { icon: "doc", text: "Is the bill added up correctly?" },
    ];
  }
  const cuts = byPriority(plain.cuts);
  const roomCut = cuts.some((c) => /room/i.test(`${c.key} ${c.rule || ""}`));
  const out = [];
  switch (plain.verdict) {
    case "estimate":
      out.push({ icon: "room", text: "Which room saves me the most?" }, { icon: "q", text: "What will the insurer not cover?" }, { icon: "shield", text: "Would another policy cover more of this?" });
      break;
    case "stopped":
    case "human_review":
      out.push({ icon: "warn", text: "What exactly do I need to fix?" }, { icon: "doc", text: "Which bill rows are the problem?" });
      break;
    case "missing_documents":
      out.push({ icon: "mail", text: "Which documents are missing?" }, { icon: "q", text: "Can I ask for the shortfall before sending them?" });
      break;
    case "underpaid":
      if (sentTo(res, "insurer")) out.push({ icon: "clock", text: "When must the insurer reply?" });
      if (cuts[0]) out.push({ icon: "pie", text: cutQuestion(cuts[0]) });
      out.push({ icon: "mail", text: EMAIL.insurer });
      out.push({ icon: "esc", text: "What if they refuse?" });
      break;
    case "overpaid":
      out.push({ icon: "q", text: "Why did the insurer pay more than the policy allows?" });
      break;
    default:
      out.push({ icon: "q", text: "Why is nothing more owed?" });
  }
  if (plain.verdict !== "underpaid" && cuts[0] && !["stopped", "human_review"].includes(plain.verdict)) out.push({ icon: "pie", text: cutQuestion(cuts[0]) });
  if (cuts[1] && plain.verdict === "underpaid") out.push({ icon: "pie", text: cutQuestion(cuts[1]) });
  if (roomCut) out.push({ icon: "room", text: "Which room should I pick next time?" });
  if (cuts.some((c) => /co.?pay/i.test(c.key))) out.push({ icon: "pct", text: "Why do I pay a co-pay?" });
  if (["underpaid", "paid_correctly", "overpaid"].includes(plain.verdict)) out.push({ icon: "shield", text: "Would another policy have paid more?" });
  // writing to the other parties: the insurer first where it paid too little (above), the hospital last
  if (["paid_correctly", "overpaid", "missing_documents"].includes(plain.verdict)) out.push({ icon: "mail", text: EMAIL.insurer });
  if (AUDITED.includes(plain.verdict)) out.push({ icon: "mail", text: EMAIL.hospital });
  return out;
}

/** Starter questions on the start page, once a claim is chosen. */
export function claimStarters({ row, plain, res }) {
  return fresh(claimQuestions({ row, plain, res }), [], 4);
}

/**
 * The chips under a chat. Nothing while a letter or a question is waiting (the next move is the person's decision),
 * otherwise up to three questions that fit this claim or policy and have not been asked here yet.
 */
export function followUps({ policyId, policy, row, plain, res, pending = [], asking = false, asked = [], email = "" }) {
  if (pending.length || asking) return [];
  if (email) return fresh(emailFollowUps(email), asked, 3);
  const list = policyId ? policyStarters(policy) : claimQuestions({ row, plain, res });
  return fresh(list, asked, 3).map((x) => x.text);
}
