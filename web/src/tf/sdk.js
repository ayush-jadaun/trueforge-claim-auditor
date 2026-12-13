// TrueForge through the JS SDK (@truefoundry/trueforge-sdk), same-origin via the Vite proxy: /tf -> :8790.
import { TrueForge } from "@truefoundry/trueforge-sdk";
import { buildView, g } from "./events.js";

const iso = (d) => (d instanceof Date ? d.toISOString() : d || null);

export function sessionRow(s) {
  return {
    id: g(s, "id"),
    title: g(s, "title") || "",
    created_at: iso(g(s, "createdAt", "created_at")),
    updated_at: iso(g(s, "updatedAt", "updated_at")),
    status: g(g(g(s, "lastTurnDetails", "last_turn_details"), "state"), "status") || null,
    metadata: g(s, "metadata") || {},
    source: g(s, "source") || null,
  };
}

function runRow(r) {
  if (!r) return null;
  return {
    id: g(r, "id"),
    status: g(r, "status"),
    session_id: g(r, "sessionId", "session_id") || null,
    scheduled_for: iso(g(r, "scheduledFor", "scheduled_for")),
    triggered_at: iso(g(r, "triggeredAt", "triggered_at")),
    created_at: iso(g(r, "createdAt", "created_at")),
    reason: g(r, "reason") || null,
  };
}

const TF_PAGE = 25; // TrueForge 0.188 rejects a page size above 25

async function all(pagePromise, max = 1000) {
  const page = await pagePromise;
  const out = [];
  for await (const x of page) {
    out.push(x);
    if (out.length >= max) break;
  }
  return out;
}

export function createSdkImpl({ baseUrl, fetch: fetchImpl, token } = {}) {
  const origin = typeof window !== "undefined" ? window.location.origin : "http://localhost:3000";
  const client = new TrueForge({
    baseUrl: baseUrl || `${origin}/tf`,
    token: token || undefined,
    maxRetries: 0,
    timeoutInSeconds: 20,
    ...(fetchImpl ? { fetch: fetchImpl } : {}),
  });

  const impl = {
    name: "sdk",
    client,
    async ping() {
      await client.sessions.list({ limit: 1 });
      return true;
    },
    async listSessions({ limit = 20 } = {}) {
      const page = await client.sessions.list({ limit });
      return page.data.map(sessionRow);
    },
    async sessionView(sid) {
      const items = await all(client.sessions.listEvents(sid, { limit: 200 }));
      return { source: "sdk", ...buildView(items, sid) };
    },
    async pendingApprovals(sid) {
      return (await impl.sessionView(sid)).pending;
    },
    /** Open approvals and open questions (kind: "question", kind_label "Question") across recent paused sessions. */
    async allApprovals({ limit = 20 } = {}) {
      const sessions = await impl.listSessions({ limit });
      const open = sessions.filter((s) => s.status === "paused");
      const lists = await Promise.all(
        open.map(async (s) => {
          const v = await impl.sessionView(s.id);
          const qs = (v.questions || []).map((q) => ({ ...q, arguments: {}, kind_label: "Question", trustable: false }));
          return [...v.pending, ...qs].map((a) => ({ ...a, session: s, case_id: s.metadata.case_id || a.arguments.case_id || null }));
        })
      );
      return lists.flat();
    },
    async approve(a) {
      await client.sessions.createTurnEvents(a.session_id, a.turn_id, {
        events: [{ type: "user.tool_approval", threadId: a.thread_id, toolCallId: a.tool_call_id, approval: { status: "allow" } }],
      });
      return { ok: true };
    },
    async deny(a, reason) {
      const approval = reason ? { status: "deny", reason } : { status: "deny" };
      await client.sessions.createTurnEvents(a.session_id, a.turn_id, {
        events: [{ type: "user.tool_approval", threadId: a.thread_id, toolCallId: a.tool_call_id, approval }],
      });
      return { ok: true };
    },
    /** Answer the agent's open question (ask_user_question) with a user.tool_response. */
    async answer(q, content) {
      await client.sessions.createTurnEvents(q.session_id, q.turn_id, {
        events: [{ type: "user.tool_response", threadId: q.thread_id, toolCallId: q.tool_call_id, content: String(content) }],
      });
      return { ok: true, content: String(content) };
    },
    async sendMessage(sid, text) {
      const r = await client.sessions.createTurn(sid, { input: [{ type: "user.message", content: text }] });
      return { ok: true, turn_id: g(g(r, "data"), "id") || null };
    },
    async listSchedules() {
      const schedules = await all(client.schedules.list({ limit: TF_PAGE }), 200);
      return Promise.all(
        schedules.map(async (s) => {
          let last = null;
          try {
            const runs = await client.schedules.listRuns(g(s, "id"), { limit: 1 });
            last = runRow(runs.data[0]);
          } catch {
            last = null;
          }
          const m = g(s, "manifest") || {};
          return { id: g(s, "id"), name: g(s, "name"), agent: g(s, "agentName", "agent_name"), cron: g(m, "cron"), timezone: g(m, "timezone") || null, status: g(m, "status") || "active", task: g(m, "task") || "", last_run: last };
        })
      );
    },
    async scheduleId(name) {
      const schedules = await all(client.schedules.list({ limit: TF_PAGE }), 200);
      const s = schedules.find((x) => g(x, "name") === name);
      if (!s) {
        const e = new Error(`No schedule named ${name}`);
        e.statusCode = 404;
        throw e;
      }
      return g(s, "id");
    },
    async runSchedule(name) {
      const id = await impl.scheduleId(name);
      const r = await client.schedules.createRun({ scheduleId: id });
      const run = runRow(g(r, "data"));
      return { run, session_id: run ? run.session_id : null };
    },
    /** A new session on a saved agent (e.g. the escalation watcher) whose first message is `text`. */
    async startAgentTask(agent, text, metadata = {}) {
      const created = await client.sessions.create({ agent: { name: agent }, metadata: { launcher: "bimaaudit-ui", ...metadata } });
      const sid = g(g(created, "data"), "id") || g(created, "id");
      await client.sessions.createTurn(sid, { input: [{ type: "user.message", content: text }] });
      return { session_id: sid };
    },
    async listScheduleRuns(name, { limit = 5 } = {}) {
      const id = await impl.scheduleId(name);
      const page = await client.schedules.listRuns(id, { limit });
      return page.data.map(runRow);
    },
  };
  return impl;
}
