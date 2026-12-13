import { describe, expect, it, vi } from "vitest";
import { buildView, questionOf } from "./events.js";
import { createAdapter } from "./adapter.js";
import { createSdkImpl } from "./sdk.js";
import { createLauncherImpl } from "./launcher.js";
import { stripCaseContext } from "../lib/format.js";
import { answerText } from "../components/QuestionCard.jsx";

// The shape seen on a live TrueForge 0.188 session (raw snake_case events).
const ask = { id: "call_q", type: "function", function: { name: "ask_user_question", arguments: JSON.stringify({ question: "Which claim case would you like me to audit?", options: ["c18-letter-agrees", "c26-letter-pdf"] }) }, tool_info: { name: "ask_user_question", type: "truefoundry-system" } };
const base = () => [
  { turn_id: "t1", event: { type: "turn.created", turn_id: "t1", created_at: "2026-12-13T05:36:00Z", input: [{ type: "user.message", content: [{ type: "text", text: "Check my claim\n\n[Selected claim in the app: c18. The message is about this claim; never ask for a case id.]" }] }] } },
  { turn_id: "t1", event: { type: "model.message", thread_id: "main", created_at: "2026-12-13T05:36:18Z", content: "I see several cases. Which one is yours?", tool_calls: [ask] } },
  { turn_id: "t1", event: { type: "tool.response_required", thread_id: "main", created_at: "2026-12-13T05:36:19Z", tool_calls: [{ id: "call_q", source_event_id: "e1" }] } },
  { turn_id: "t1", event: { type: "turn.update", created_at: "2026-12-13T05:36:19Z", state: { status: "paused" } } },
];

describe("questions in buildView", () => {
  it("parses an open ask_user_question into view.questions (not a step, not an approval)", () => {
    const v = buildView(base(), "ses");
    expect(v.status).toBe("paused");
    expect(v.pending).toEqual([]);
    expect(v.turns[0].steps).toEqual([]);
    expect(v.turns[0].userText).toBe("Check my claim");
    expect(v.questions).toHaveLength(1);
    expect(v.questions[0]).toMatchObject({
      kind: "question", session_id: "ses", turn_id: "t1", thread_id: "main", tool_call_id: "call_q",
      question: "Which claim case would you like me to audit?", options: ["c18-letter-agrees", "c26-letter-pdf"], multi: false,
      intro: "I see several cases. Which one is yours?", created_at: "2026-12-13T05:36:19.000Z", answer: null,
    });
    expect(v.turns[0].questions).toHaveLength(1);
  });

  it("is answered once a matching user.tool_response appears", () => {
    const items = base();
    items.push({ turn_id: "t1", event: { type: "user.tool_response", thread_id: "main", tool_call_id: "other", content: "x", created_at: "2026-12-13T05:37:00Z" } });
    expect(buildView(items, "ses").questions).toHaveLength(1);
    items.push({ turn_id: "t1", event: { type: "user.tool_response", thread_id: "main", tool_call_id: "call_q", content: "c26-letter-pdf", created_at: "2026-12-13T05:37:01Z" } });
    const v = buildView(items, "ses");
    expect(v.questions).toEqual([]);
    expect(v.turns[0].questions[0].answer).toBe("c26-letter-pdf");
  });

  it("is no longer open once the turn ended", () => {
    const items = base();
    items.push({ turn_id: "t1", event: { type: "turn.done", created_at: "2026-12-13T05:40:00Z", state: { status: "cancelled" } } });
    const v = buildView(items, "ses");
    expect(v.questions).toEqual([]);
    expect(v.turns[0].questions[0].answer).toBeNull();
  });

  it("reads other argument shapes", () => {
    expect(questionOf({ questions: [{ question: "Q?", options: [{ label: "A" }, { value: "B" }, ""], multiSelect: true }] })).toEqual({ question: "Q?", options: ["A", "B"], multi: true });
    expect(questionOf(null)).toEqual({ question: "", options: [], multi: false });
    expect(answerText(["a", "b"])).toBe("a, b");
    expect(answerText(["a"], "  typed ")).toBe("typed");
  });
});

describe("answer payload", () => {
  it("SDK: sends user.tool_response to the turn's events in snake_case", async () => {
    const calls = [];
    const f = vi.fn(async (url, init) => {
      calls.push({ url: String(url), method: init.method, body: init.body ? JSON.parse(init.body) : null });
      return new Response(JSON.stringify({ data: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
    });
    const sdk = createSdkImpl({ baseUrl: "http://x/tf", fetch: f });
    await sdk.answer({ session_id: "ses_1", turn_id: "turn_1", thread_id: "main", tool_call_id: "call_q" }, "c26-letter-pdf");
    expect(calls[0].method).toBe("POST");
    expect(calls[0].url).toBe("http://x/tf/api/v1/sessions/ses_1/turns/turn_1/events");
    expect(calls[0].body).toEqual({ events: [{ type: "user.tool_response", thread_id: "main", tool_call_id: "call_q", content: "c26-letter-pdf" }] });
  });

  it("launcher: posts to /api/sessions/{sid}/answer and splits questions out of pending", async () => {
    const api = {
      sessionAnswer: vi.fn(async () => ({ ok: true })),
      sessionPending: vi.fn(async () => [
        { kind: "approval", turn_id: "t1", thread_id: "main", tool_call_id: "c1", tool_name: "submit_grievance", arguments: { case_id: "x" } },
        { kind: "question", turn_id: "t1", thread_id: "main", tool_call_id: "q1", tool_name: "ask_user_question", arguments: {}, question: "Which?", options: ["a"], multi: false },
      ]),
    };
    const impl = createLauncherImpl(api);
    await impl.answer({ session_id: "ses_1", turn_id: "t1", thread_id: "main", tool_call_id: "q1" }, "a");
    expect(api.sessionAnswer).toHaveBeenCalledWith("ses_1", { turn_id: "t1", thread_id: "main", tool_call_id: "q1", content: "a" });
    const v = await impl.sessionView("ses_1");
    expect(v.status).toBe("paused");
    expect(v.pending.map((p) => p.tool_call_id)).toEqual(["c1"]);
    expect(v.questions[0]).toMatchObject({ kind: "question", tool_call_id: "q1", question: "Which?", options: ["a"], kind_label: "Question" });
  });

  it("the adapter falls back to the launcher for answer like for approve, but not on a 409", async () => {
    const err = (statusCode) => Object.assign(new Error("x"), { statusCode });
    const launcher = { answer: vi.fn(async () => ({ ok: "launcher" })) };
    const a = createAdapter({ sdk: { answer: vi.fn(async () => { throw err(403); }) }, launcher });
    expect(await a.answer({}, "a")).toEqual({ ok: "launcher" });
    const b = createAdapter({ sdk: { answer: vi.fn(async () => { throw err(409); }) }, launcher });
    await expect(b.answer({}, "a")).rejects.toThrow();
    expect(launcher.answer).toHaveBeenCalledTimes(1);
  });
});

describe("stripCaseContext", () => {
  it("drops the launcher's trailing context block", () => {
    expect(stripCaseContext('Tell me about this\n\n[Selected claim in the app: c18. The message is about this claim; never ask for a case id. A general request ("check this") means "Audit claim c18".]')).toBe("Tell me about this");
  });
  it("leaves text without the block alone", () => {
    expect(stripCaseContext("Audit claim c18")).toBe("Audit claim c18");
    expect(stripCaseContext("Row [3] looks wrong [see bill]")).toBe("Row [3] looks wrong [see bill]");
    expect(stripCaseContext("Hi\n\n[Selected claim in the app: c18 but no closing")).toBe("Hi\n\n[Selected claim in the app: c18 but no closing");
    expect(stripCaseContext(null)).toBe("");
  });
});
