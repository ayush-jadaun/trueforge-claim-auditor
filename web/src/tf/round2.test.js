import { describe, expect, it, vi } from "vitest";
import { createAdapter } from "./adapter.js";
import { createLauncherImpl } from "./launcher.js";
import { approvalBody, escalateTask, redraftLine, TRUST_MINUTES } from "../lib/labels.js";
import { editReason, MAX_REASON } from "../components/LetterCard.jsx";
import { startEscalation } from "../pages/Escalations.jsx";

const A = (tool_name) => ({ session_id: "ses_1", turn_id: "turn_1", thread_id: "main", tool_call_id: "call_1", tool_name, arguments: {} });

function fakeApi() {
  const calls = [];
  return {
    calls,
    sessionApproval: vi.fn(async (sid, body) => {
      calls.push({ sid, body });
      return { ok: true, trusted_until: body.trust_minutes ? "2026-12-13T09:10:00Z" : undefined };
    }),
  };
}

describe("trust checkbox payload (3b)", () => {
  it("sends trust_minutes: 10 with allow for a trustable tool", async () => {
    const api = fakeApi();
    const r = await createLauncherImpl(api).approve(A("save_extracted_bill"), { trustMinutes: TRUST_MINUTES });
    expect(api.calls[0]).toEqual({ sid: "ses_1", body: { turn_id: "turn_1", thread_id: "main", tool_call_id: "call_1", allow: true, trust_minutes: 10 } });
    expect(r.trusted_until).toBe("2026-12-13T09:10:00Z");
  });

  it("never sends trust_minutes for a sending tool, or without the box ticked", async () => {
    const api = fakeApi();
    const impl = createLauncherImpl(api);
    await impl.approve(A("submit_grievance"), { trustMinutes: 10 });
    await impl.approve(A("set_row_category"));
    expect(api.calls.map((c) => c.body.trust_minutes)).toEqual([undefined, undefined]);
  });

  it("never sends trust_minutes with a deny; the reason goes through unchanged", () => {
    expect(approvalBody(A("set_row_category"), { allow: false, reason: "wrong row", trustMinutes: 10 })).toEqual({ turn_id: "turn_1", thread_id: "main", tool_call_id: "call_1", allow: false, reason: "wrong row" });
  });

  it("the adapter routes a trusted approval through the launcher even in SDK mode", async () => {
    const sdk = { approve: vi.fn(async () => ({ ok: true })) };
    const launcher = { approve: vi.fn(async () => ({ ok: true, trusted_until: "x" })) };
    const tf = createAdapter({ sdk, launcher });
    await tf.approve(A("save_extracted_bill"), { trustMinutes: 10 });
    expect(launcher.approve).toHaveBeenCalledTimes(1);
    expect(sdk.approve).not.toHaveBeenCalled();
    await tf.approve(A("save_extracted_bill"));
    expect(sdk.approve).toHaveBeenCalledTimes(1);
    expect(tf.mode).toBe("sdk");
  });
});

describe("escalate selected (4d)", () => {
  it("uses the same words as the picker buttons", () => {
    expect(escalateTask(["sample-late-reply", "sample-rejected"])).toBe("Escalate only: sample-late-reply, sample-rejected");
    expect(escalateTask([" a ", "a", ""])).toBe("Escalate only: a");
    expect(escalateTask([])).toBe("Escalate none");
  });

  it("starts the watcher agent with that task", async () => {
    const tf = { startAgentTask: vi.fn(async () => ({ session_id: "ses_w" })) };
    const r = await startEscalation(tf, ["c1", "c2"]);
    expect(tf.startAgentTask).toHaveBeenCalledWith("claim-escalation-watcher", "Escalate only: c1, c2", { kind: "escalate", cases: "c1,c2" });
    expect(r.session_id).toBe("ses_w");
  });
});

describe("deny with reason (3a)", () => {
  it("shows what the agent was asked", () => {
    expect(redraftLine("make it shorter")).toBe("Asked the agent to redraft: make it shorter");
    expect(redraftLine("Use exactly this text: Dear Sir")).toBe("Asked the agent to send your edited version instead.");
    expect(redraftLine("")).toBe("");
  });

  it("Edit sends the edited text itself as the reason, within the launcher's limit", () => {
    expect(editReason("Dear Sir,\n\nPlease pay ₹6,750.")).toBe("Use exactly this text: Dear Sir,\n\nPlease pay ₹6,750.");
    const long = editReason("x".repeat(5000), "shorter");
    expect(long).toBe("Please redraft the letter. shorter");
    expect(editReason("x".repeat(1900)).length).toBeLessThanOrEqual(MAX_REASON);
  });
});
