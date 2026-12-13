// TrueForge through the launcher's Python SDK fallbacks (/api/sessions..., /api/schedules..., /api/approvals).
// It has no event feed, so sessionView() only knows the open approvals; the chat then shows the run's own steps.
import { api as defaultApi } from "../lib/api.js";
import { approvalBody } from "../lib/labels.js";

function normPending(sid, p) {
  const question = p.kind === "question";
  return {
    kind: question ? "question" : "approval",
    ...(question
      ? { question: String(p.question || ""), options: Array.isArray(p.options) ? p.options.map(String) : [], multi: p.multi === true, intro: "", answer: null }
      : {}),
    session_id: p.session_id || sid,
    turn_id: p.turn_id,
    thread_id: p.thread_id || "main",
    tool_call_id: p.tool_call_id,
    tool_name: p.tool_name || (question ? "ask_user_question" : ""),
    arguments: p.arguments && typeof p.arguments === "object" ? p.arguments : {},
    created_at: p.created_at || null,
    case_id: p.case_id || (p.arguments && p.arguments.case_id) || null,
    kind_label: p.kind_label || (question ? "Question" : null),
    decision: null,
  };
}

export function createLauncherImpl(api = defaultApi) {
  const impl = {
    name: "launcher",
    async ping() {
      await api.sessions(1);
      return true;
    },
    async listSessions({ limit = 20 } = {}) {
      const rows = await api.sessions(limit);
      return (Array.isArray(rows) ? rows : []).map((s) => ({ id: s.id, title: s.title || "", created_at: s.created_at || null, updated_at: s.updated_at || null, status: s.status || null, metadata: s.metadata || {}, source: s.source || null }));
    },
    async sessionView(sid) {
      const items = (await api.sessionPending(sid)).map((p) => normPending(sid, p));
      const pending = items.filter((p) => p.kind !== "question");
      const questions = items.filter((p) => p.kind === "question");
      return { source: "launcher", status: items.length ? "paused" : null, turns: null, pending, questions, updatedAt: null };
    },
    async pendingApprovals(sid) {
      return (await impl.sessionView(sid)).pending;
    },
    async allApprovals() {
      return (await api.approvals()).map((p) => normPending(p.session_id, p));
    },
    async approve(a, { trustMinutes } = {}) {
      return api.sessionApproval(a.session_id, approvalBody(a, { allow: true, trustMinutes }));
    },
    async deny(a, reason) {
      return api.sessionApproval(a.session_id, approvalBody(a, { allow: false, reason }));
    },
    async answer(q, content) {
      return api.sessionAnswer(q.session_id, { turn_id: q.turn_id, thread_id: q.thread_id || "main", tool_call_id: q.tool_call_id, content: String(content) });
    },
    async sendMessage(sid, text) {
      return api.sessionMessage(sid, text);
    },
    async listSchedules() {
      return api.schedules();
    },
    async runSchedule(name) {
      const r = await api.scheduleRun(name);
      const run = r && (r.run || r.data || r);
      return { run, session_id: (r && r.session_id) || (run && (run.session_id || run.sessionId)) || null };
    },
    async startAgentTask() {
      const e = new Error("Starting the watcher for chosen claims needs TrueForge on :8790; the launcher can only run the schedule as it is.");
      e.status = 501;
      throw e;
    },
    async listScheduleRuns(name) {
      const r = await api.scheduleRuns(name);
      return Array.isArray(r) ? r : (r && r.items) || [];
    },
  };
  return impl;
}
