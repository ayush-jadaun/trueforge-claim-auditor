// Turn a session's TrueForge events into a view the chat can render: turns, tool steps, final text, approvals.
// Works on SDK objects (camelCase) and on raw JSON (snake_case) alike.
import { stripCaseContext } from "../lib/format.js";

export const g = (o, ...keys) => {
  if (!o || typeof o !== "object") return undefined;
  for (const k of keys) if (o[k] !== undefined && o[k] !== null) return o[k];
  return undefined;
};

const HIDDEN = new Set(["list_tools", "get_tool_info", "call_tool"]);
export const QUESTION_TOOL = "ask_user_question";
const ENDED = new Set(["done", "cancelled", "error"]);

export function parseJson(s) {
  if (s && typeof s === "object") return s;
  if (typeof s !== "string" || !s.trim()) return null;
  try {
    return JSON.parse(s);
  } catch {
    return null;
  }
}

function cleanName(n) {
  return String(n || "").split(/__|\//).pop();
}

/** {name, args} for one tool call; unwraps the harness's call_tool(tool_name, arguments) indirection. */
export function toolOf(tc) {
  const fn = g(tc, "function") || {};
  const info = g(tc, "toolInfo", "tool_info") || {};
  let name = cleanName(g(info, "name") || g(fn, "name"));
  let args = parseJson(g(fn, "arguments")) || {};
  if (name === "call_tool" || cleanName(g(fn, "name")) === "call_tool") {
    const inner = g(args, "arguments", "args", "input", "parameters");
    name = cleanName(g(args, "tool_name", "toolName", "name")) || name;
    args = parseJson(inner) || (inner && typeof inner === "object" ? inner : {});
  }
  return { name, args: args && typeof args === "object" ? args : {} };
}

function optionLabels(v) {
  const out = [];
  for (const o of Array.isArray(v) ? v : []) {
    const label = typeof o === "string" || typeof o === "number" ? o : g(o, "label", "value", "text");
    if (label !== undefined && String(label).trim()) out.push(String(label).trim());
  }
  return out.slice(0, 20);
}

/**
 * {question, options[], multi} from ask_user_question's arguments. The real shape (TrueForge 0.188, seen live) is
 * {"question": "...", "options": ["...", ...]}; a nested questions[0] and a multi-select flag are read if present.
 */
export function questionOf(args) {
  let a = args && typeof args === "object" ? args : {};
  const qs = g(a, "questions");
  if (Array.isArray(qs) && qs[0] && typeof qs[0] === "object") a = { ...a, ...qs[0] };
  const multi = g(a, "multi_select", "multiSelect", "multiple", "allow_multiple");
  return { question: String(g(a, "question", "text", "prompt") || ""), options: optionLabels(g(a, "options", "choices")), multi: multi === true };
}

function textOf(content) {
  if (content === null || content === undefined) return "";
  if (typeof content === "string") return content;
  if (Array.isArray(content)) return content.map((p) => (typeof p === "string" ? p : g(p, "text") || "")).join("");
  return String(g(content, "text") || "");
}

function userTextOf(input) {
  const items = Array.isArray(input) ? input : [];
  return items
    .filter((i) => g(i, "type") === "user.message")
    .map((i) => textOf(g(i, "content")))
    .map(stripCaseContext)
    .join("\n")
    .trim();
}

function ts(ev) {
  const c = g(ev, "createdAt", "created_at");
  if (!c) return null;
  const d = c instanceof Date ? c : new Date(c);
  return Number.isNaN(d.getTime()) ? null : d.getTime();
}

// For a direct audit, the tool owns the financial figures. Never display a
// rewritten table or extra monetary commentary alongside the verified report.
function auditReply(turn) {
  const request = /^audit claim ([\w-]+)$/i.exec(turn.userText);
  if (!request || !turn.text) return turn.text;
  const step = turn.steps.findLast((s) => s.thread === "main" && s.tool === "audit_claim");
  if (step?.args.case_id !== request[1]) return turn.text;
  const { card, report } = step.response || {};
  if (typeof card !== "string" || typeof report !== "string" || !card || !report) return turn.text;
  const blocks = `${card.trim()}\n\n${report.trim()}`;
  const tail = turn.text.slice(card.trim().length).trimStart();
  const verdict = report.split("\n")[2]?.replaceAll("**", "");
  const actions = turn.approvals.map((a) => a.response?.action_summary).filter(Boolean);
  if (turn.text.startsWith(card.trim()) && tail.startsWith(report.trim())) {
    let prose = tail.slice(report.trim().length);
    if (verdict) prose = prose.replace(`Result: ${verdict}`, "");
    for (const action of actions) prose = prose.replaceAll(action, "");
    if (!/₹|\b(?:INR|Rs\.?|rupees?)\s*\d|\d\s*(?:%|rupees?\b)/i.test(prose)) return turn.text;
  }
  const decision = turn.approvals.at(-1)?.decision;
  if (decision?.status === "deny") actions.push("The last request was declined.");
  return [blocks, ...actions, "Showing the audit tool’s report without unverified commentary."].join("\n\n");
}

/**
 * items: [{turnId|turn_id, event}] or bare events (then turn ids come from turn.created order).
 * Returns {status, turns:[...], pending:[...] (open approvals), questions:[...] (open ask_user_question calls), updatedAt}.
 */
export function buildView(items, sessionId = null) {
  const list = (items || []).map((it) => (g(it, "event") ? { turnId: g(it, "turnId", "turn_id"), ev: it.event } : { turnId: null, ev: it }));
  if (list.length > 1) {
    const a = ts(list[0].ev), b = ts(list[list.length - 1].ev);
    if (a !== null && b !== null && a > b) list.reverse(); // newest-first page: put it in order
  }
  const turns = [];
  const byId = new Map();
  const calls = new Map(); // tool_call_id -> step
  const asks = new Map(); // tool_call_id -> {question, options, multi, intro} (ask_user_question calls)
  let current = null;
  const turnFor = (tid) => {
    const id = tid || (current && current.id) || "t0";
    let t = byId.get(id);
    if (!t) {
      t = { id, status: "running", userText: "", startedAt: null, endedAt: null, steps: [], text: "", error: "", approvals: [], questions: [] };
      byId.set(id, t);
      turns.push(t);
    }
    current = t;
    return t;
  };
  let updatedAt = null;
  for (const { turnId, ev } of list) {
    const type = g(ev, "type");
    const at = ts(ev);
    if (at) updatedAt = Math.max(updatedAt || 0, at);
    if (type === "turn.created") {
      const t = turnFor(g(ev, "turnId", "turn_id") || turnId);
      t.userText = userTextOf(g(ev, "input")) || t.userText;
      t.startedAt = at;
      continue;
    }
    const t = turnFor(turnId);
    if (t.startedAt === null) t.startedAt = at;
    const thread = g(ev, "threadId", "thread_id") || "main";
    if (type === "model.message") {
      for (const tc of g(ev, "toolCalls", "tool_calls") || []) {
        const { name, args } = toolOf(tc);
        const id = g(tc, "id");
        if (id && name === QUESTION_TOOL) {
          asks.set(id, { ...questionOf(args), intro: textOf(g(ev, "content")).trim() });
          continue;
        }
        if (!id || HIDDEN.has(name)) continue;
        const step = { id, tool: name, args, thread, done: false, response: null, at };
        calls.set(id, step);
        t.steps.push(step);
      }
      const text = textOf(g(ev, "content")).trim();
      if (text && thread === "main" && !(g(ev, "toolCalls", "tool_calls") || []).length) t.text = text;
    } else if (type === "tool.response" || type === "user.tool_response") {
      const id = g(ev, "toolCallId", "tool_call_id");
      for (const tt of turns) for (const q of tt.questions) if (q.tool_call_id === id && q.answer === null) q.answer = textOf(g(ev, "content"));
      const s = type === "tool.response" ? calls.get(id) : null;
      if (s) {
        s.done = true;
        s.response = parseJson(g(ev, "content")) ?? g(ev, "content");
      }
    } else if (type === "tool.approval_required") {
      for (const ref of g(ev, "toolCalls", "tool_calls") || []) {
        const id = g(ref, "id");
        const s = calls.get(id);
        t.approvals.push({
          kind: "approval",
          session_id: sessionId,
          turn_id: t.id,
          thread_id: thread,
          tool_call_id: id,
          tool_name: s ? s.tool : "",
          arguments: s ? s.args : {},
          created_at: at ? new Date(at).toISOString() : null,
          decision: null,
        });
      }
    } else if (type === "tool.response_required") {
      for (const ref of g(ev, "toolCalls", "tool_calls") || []) {
        const id = g(ref, "id");
        const q = asks.get(id) || { question: "", options: [], multi: false, intro: "" };
        t.questions.push({
          kind: "question",
          session_id: sessionId,
          turn_id: t.id,
          thread_id: thread,
          tool_call_id: id,
          tool_name: QUESTION_TOOL,
          question: q.question,
          options: q.options,
          multi: q.multi,
          intro: q.intro,
          created_at: at ? new Date(at).toISOString() : null,
          answer: null,
        });
      }
    } else if (type === "user.tool_approval") {
      const id = g(ev, "toolCallId", "tool_call_id");
      const ap = g(ev, "approval") || {};
      for (const tt of turns) for (const a of tt.approvals) if (a.tool_call_id === id) a.decision = { status: g(ap, "status"), reason: g(ap, "reason") || "" };
    } else if (type === "turn.update" || type === "turn.done") {
      const st = g(ev, "state") || {};
      t.status = g(st, "status") || t.status;
      if (t.status === "error") t.error = g(st, "message") || "The model stopped with an error";
      if (type === "turn.done" || ENDED.has(t.status)) t.endedAt = at;
    }
  }
  // attach tool responses to approvals (the reference of a sent letter comes back here)
  for (const t of turns) for (const a of t.approvals) a.response = calls.get(a.tool_call_id)?.response ?? null;
  for (const t of turns) t.text = auditReply(t);
  const pending = [];
  for (const t of turns) for (const a of t.approvals) if (!a.decision && !ENDED.has(t.status)) pending.push(a);
  // a question is open until a user.tool_response (or the tool's response) for it appears, or its turn ends
  const questions = [];
  for (const t of turns) for (const q of t.questions) if (q.answer === null && !ENDED.has(t.status)) questions.push(q);
  const last = turns[turns.length - 1];
  return { status: last ? last.status : null, turns, pending, questions, updatedAt };
}
