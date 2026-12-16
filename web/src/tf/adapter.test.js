import { describe, expect, it, vi } from "vitest";
import { createAdapter, shouldFallback } from "./adapter.js";
import { createSdkImpl } from "./sdk.js";
import { buildView, toolOf } from "./events.js";

const impl = (name, over = {}) => ({
  name,
  ping: vi.fn(async () => name),
  listSessions: vi.fn(async () => [{ id: `${name}-s` }]),
  sessionView: vi.fn(async () => ({ status: "done", turns: [], pending: [], updatedAt: 1 })),
  pendingApprovals: vi.fn(async () => []),
  allApprovals: vi.fn(async () => []),
  approve: vi.fn(async () => ({ ok: name })),
  deny: vi.fn(async () => ({ ok: name })),
  sendMessage: vi.fn(async () => ({ ok: name })),
  listSchedules: vi.fn(async () => []),
  runSchedule: vi.fn(async () => ({ run: null })),
  listScheduleRuns: vi.fn(async () => []),
  ...over,
});
const err = (statusCode, message = "boom") => Object.assign(new Error(message), { statusCode });

describe("adapter fallback", () => {
  it("uses the SDK by default", async () => {
    const sdk = impl("sdk"), launcher = impl("launcher");
    const a = createAdapter({ sdk, launcher });
    expect(a.mode).toBe("sdk");
    expect(await a.listSessions()).toEqual([{ id: "sdk-s" }]);
    expect(launcher.listSessions).not.toHaveBeenCalled();
  });

  it("switches to the launcher when the SDK fails, and stays there", async () => {
    const sdk = impl("sdk", { listSessions: vi.fn(async () => { throw new TypeError("Failed to fetch"); }) });
    const launcher = impl("launcher");
    const onSwitch = vi.fn();
    const a = createAdapter({ sdk, launcher, onSwitch });
    const seen = [];
    a.onModeChange((m) => seen.push(m));
    expect(await a.listSessions()).toEqual([{ id: "launcher-s" }]);
    expect(a.mode).toBe("launcher");
    expect(onSwitch).toHaveBeenCalledTimes(1);
    expect(seen).toEqual(["launcher"]);
    await a.approve({ session_id: "s" });
    expect(sdk.approve).not.toHaveBeenCalled();
    expect(launcher.approve).toHaveBeenCalledTimes(1);
  });

  it("falls back on 403 (only the creator may answer) and on 5xx", async () => {
    for (const code of [403, 404, 500, 502]) {
      const sdk = impl("sdk", { approve: vi.fn(async () => { throw err(code); }) });
      const launcher = impl("launcher");
      const a = createAdapter({ sdk, launcher });
      expect(await a.approve({})).toEqual({ ok: "launcher" });
    }
  });

  it("does not fall back on a conflict or bad input (it would fail the same way)", async () => {
    for (const code of [400, 409, 422]) {
      const sdk = impl("sdk", { deny: vi.fn(async () => { throw err(code, "already decided"); }) });
      const launcher = impl("launcher");
      const a = createAdapter({ sdk, launcher });
      await expect(a.deny({}, "x")).rejects.toThrow("already decided");
      expect(launcher.deny).not.toHaveBeenCalled();
      expect(a.mode).toBe("sdk");
    }
    expect(shouldFallback(err(409))).toBe(false);
    expect(shouldFallback(new TypeError("x"))).toBe(true);
  });

  it("?tf=launcher forces the fallback and never touches the SDK", async () => {
    const sdk = impl("sdk"), launcher = impl("launcher");
    const a = createAdapter({ sdk, launcher, force: "launcher" });
    expect(a.mode).toBe("launcher");
    await a.listSchedules();
    await a.runSchedule("claim-escalation-watcher");
    expect(sdk.listSchedules).not.toHaveBeenCalled();
    expect(launcher.runSchedule).toHaveBeenCalledWith("claim-escalation-watcher");
  });

  it("?tf=sdk never falls back", async () => {
    const sdk = impl("sdk", { ping: vi.fn(async () => { throw err(502); }) });
    const launcher = impl("launcher");
    const a = createAdapter({ sdk, launcher, force: "sdk" });
    await expect(a.ping()).rejects.toThrow();
    expect(launcher.ping).not.toHaveBeenCalled();
  });

  it("followSession polls through the adapter and stops", async () => {
    vi.useFakeTimers();
    const view = { status: "running", turns: [], pending: [], updatedAt: 1 };
    const sdk = impl("sdk", { sessionView: vi.fn(async () => view) });
    const a = createAdapter({ sdk, launcher: impl("launcher") });
    const onView = vi.fn();
    const stop = a.followSession("s1", onView, { fast: 100 });
    await vi.advanceTimersByTimeAsync(350);
    expect(sdk.sessionView.mock.calls.length).toBeGreaterThanOrEqual(3);
    expect(onView).toHaveBeenCalledTimes(1); // unchanged views are not re-sent
    stop();
    const n = sdk.sessionView.mock.calls.length;
    await vi.advanceTimersByTimeAsync(500);
    expect(sdk.sessionView.mock.calls.length).toBe(n);
    vi.useRealTimers();
  });
});

describe("SDK wire format (spike, against a fake fetch)", () => {
  function fakeFetch(responses) {
    const calls = [];
    const f = vi.fn(async (url, init) => {
      calls.push({ url: String(url), method: init.method, body: init.body ? JSON.parse(init.body) : null });
      const body = responses.shift() ?? {};
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    });
    return { f, calls };
  }

  it("sends user.tool_approval (allow) to /tf/api/v1/sessions/{sid}/turns/{tid}/events in snake_case", async () => {
    const { f, calls } = fakeFetch([{ data: [] }]);
    const sdk = createSdkImpl({ baseUrl: "http://localhost:3000/tf", fetch: f });
    await sdk.approve({ session_id: "ses_1", turn_id: "turn_1", thread_id: "main", tool_call_id: "call_9" });
    expect(calls[0].method).toBe("POST");
    expect(calls[0].url).toBe("http://localhost:3000/tf/api/v1/sessions/ses_1/turns/turn_1/events");
    expect(calls[0].body).toEqual({ events: [{ type: "user.tool_approval", thread_id: "main", tool_call_id: "call_9", approval: { status: "allow" } }] });
  });

  it("sends a deny with the reason", async () => {
    const { f, calls } = fakeFetch([{ data: [] }]);
    const sdk = createSdkImpl({ baseUrl: "http://x/tf", fetch: f });
    await sdk.deny({ session_id: "s", turn_id: "t", thread_id: "main", tool_call_id: "c" }, "Use exactly this text: hi");
    expect(calls[0].body.events[0].approval).toEqual({ status: "deny", reason: "Use exactly this text: hi" });
  });

  it("lists sessions and maps them to rows", async () => {
    const { f, calls } = fakeFetch([{ data: [{ id: "ses_1", title: "Audit c18 · Claude Sonnet · try 1", created_at: "2026-12-13T10:00:00Z", updated_at: "2026-12-13T10:01:00Z", metadata: { case_id: "c18", run_id: "abc" }, last_turn_details: { id: "t1", state: { status: "paused" } }, agent: { type: "inline" }, created_by_subject: { subject_id: "u", subject_type: "user", subject_display_name: "u" }, metrics: {}, source: null }], pagination: {} }]);
    const sdk = createSdkImpl({ baseUrl: "http://x/tf", fetch: f });
    const rows = await sdk.listSessions({ limit: 5 });
    expect(calls[0].url).toMatch(/\/tf\/api\/v1\/sessions\?limit=5/);
    expect(rows[0]).toMatchObject({ id: "ses_1", status: "paused", metadata: { case_id: "c18", run_id: "abc" } });
  });

  it("sends a follow-up message as a new turn", async () => {
    const { f, calls } = fakeFetch([{ data: { id: "turn_2", session_id: "s", created_at: "2026-12-13T10:00:00Z", previous_turn_id: null, state: { status: "running" } } }]);
    const sdk = createSdkImpl({ baseUrl: "http://x/tf", fetch: f });
    await sdk.sendMessage("s", "What if they refuse?");
    expect(calls[0].url).toBe("http://x/tf/api/v1/sessions/s/turns");
    expect(calls[0].body).toMatchObject({ input: [{ type: "user.message", content: "What if they refuse?" }], stream: false });
  });
});

describe("buildView", () => {
  const callTool = (id, tool, args) => ({ id, type: "function", function: { name: "call_tool", arguments: JSON.stringify({ tool_name: tool, arguments: args }) } });
  it("uses the tool report instead of a corrected but unsupported amount in audit prose", () => {
    const card = "```openui\nCard()\n```";
    const report = "## Claim audit — x\n\n**Insurer underpaid by ₹2,900.00**\nRoom limit ₹5,000.00";
    const blocks = `${card}\n\n${report}`;
    const reply = (text, request = "Audit claim x") => buildView([
      { type: "turn.created", turn_id: "t", input: [{ type: "user.message", content: request }] },
      { type: "model.message", tool_calls: [callTool("a", "audit_claim", { case_id: "x" })] },
      { type: "tool.response", tool_call_id: "a", content: JSON.stringify({ card, report }) },
      { type: "model.message", content: text },
    ]).turns[0].text;
    const wrong = `${blocks}\nRoom limit ₹5,900.00 — correction ₹5,000.00`;
    expect(reply(wrong)).toContain(blocks);
    expect(reply(wrong)).not.toContain("5,900");
    expect(reply(wrong.replace("₹5,900", "INR 5,900"))).not.toContain("5,900");
    const clean = `${blocks}\nRoom rent was capped.\nResult: Insurer underpaid by ₹2,900.00 | Action: none`;
    expect(reply(clean)).toBe(clean);
    expect(reply("What-if ₹6,000", "What if the room cost less?")).toBe("What-if ₹6,000");
  });

  it("unwraps call_tool", () => {
    expect(toolOf(callTool("c", "submit_grievance", { case_id: "x", text: "Dear" }))).toEqual({ name: "submit_grievance", args: { case_id: "x", text: "Dear" } });
    expect(toolOf({ id: "c", function: { name: "audit_claim", arguments: '{"case_id":"x"}' }, toolInfo: { type: "mcp", name: "audit_claim" } })).toEqual({ name: "audit_claim", args: { case_id: "x" } });
  });

  it("finds a pending approval with its letter, and clears it once decided (raw snake_case events)", () => {
    const items = [
      { turn_id: "t1", event: { type: "turn.created", turn_id: "t1", created_at: "2026-12-13T10:00:00Z", input: [{ type: "user.message", content: [{ type: "text", text: "Audit claim x" }] }] } },
      { turn_id: "t1", event: { type: "model.message", thread_id: "main", created_at: "2026-12-13T10:00:01Z", tool_calls: [callTool("c1", "audit_claim", { case_id: "x" })] } },
      { turn_id: "t1", event: { type: "tool.response", thread_id: "main", tool_call_id: "c1", content: "{}", created_at: "2026-12-13T10:00:02Z" } },
      { turn_id: "t1", event: { type: "model.message", thread_id: "main", created_at: "2026-12-13T10:00:03Z", tool_calls: [callTool("c2", "submit_grievance", { case_id: "x", text: "Dear Officer" })] } },
      { turn_id: "t1", event: { type: "tool.approval_required", thread_id: "main", tool_calls: [{ id: "c2", source_event_id: "e4" }], created_at: "2026-12-13T10:00:04Z" } },
      { turn_id: "t1", event: { type: "turn.update", state: { status: "paused" }, created_at: "2026-12-13T10:00:04Z" } },
    ];
    const v = buildView(items, "ses");
    expect(v.status).toBe("paused");
    expect(v.turns[0].userText).toBe("Audit claim x");
    expect(v.turns[0].steps.map((s) => s.tool)).toEqual(["audit_claim", "submit_grievance"]);
    expect(v.pending).toHaveLength(1);
    expect(v.pending[0]).toMatchObject({ session_id: "ses", turn_id: "t1", thread_id: "main", tool_call_id: "c2", tool_name: "submit_grievance", arguments: { text: "Dear Officer" } });

    items.push({ turn_id: "t1", event: { type: "user.tool_approval", tool_call_id: "c2", approval: { status: "allow" }, created_at: "2026-12-13T10:00:09Z" } });
    items.push({ turn_id: "t1", event: { type: "tool.response", tool_call_id: "c2", content: '{"submitted":true,"reference":"GRV-x-1"}', created_at: "2026-12-13T10:00:10Z" } });
    items.push({ turn_id: "t1", event: { type: "model.message", thread_id: "main", content: "Done.", created_at: "2026-12-13T10:00:11Z" } });
    items.push({ turn_id: "t1", event: { type: "turn.done", state: { status: "done" }, created_at: "2026-12-13T10:00:11Z" } });
    const v2 = buildView(items, "ses");
    expect(v2.pending).toHaveLength(0);
    expect(v2.turns[0].approvals[0].decision).toEqual({ status: "allow", reason: "" });
    expect(v2.turns[0].approvals[0].response).toMatchObject({ reference: "GRV-x-1" });
    expect(v2.turns[0].text).toBe("Done.");
  });
});
