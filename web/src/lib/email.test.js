// An email to the hospital or the insurer: how it shows on the approval card, and how one is started and changed.
import { describe, expect, it } from "vitest";
import { APPROVING_DOES, LETTER_TOOLS, VERIFY_KIND, emailParty, kindLabel, recipient, verifyExtra } from "./labels.js";
import { EMAIL, canEmail, claimStarters, followUps } from "./prompts.js";

describe("an email on the approval card", () => {
  const approval = (party) => ({ tool_name: "send_email", arguments: { case_id: "c1", party, subject: "Query on bill", text: "Dear…" } });

  it("is a letter that is checked as an email, with its party and subject", () => {
    expect(LETTER_TOOLS.has("send_email")).toBe(true);
    expect(VERIFY_KIND.send_email).toBe("email");
    expect(verifyExtra(approval("hospital"))).toEqual({ party: "hospital", subject: "Query on bill" });
    expect(verifyExtra({ tool_name: "submit_grievance", arguments: {} })).toBeNull();
  });

  it("is addressed to the party's role, never to an address", () => {
    expect(recipient(approval("hospital"), { insurer: "DemoCare" })).toEqual({ to: "the hospital", role: "Billing desk" });
    expect(recipient(approval("insurer"), { insurer: "DemoCare" })).toEqual({ to: "DemoCare", role: "Claims team" });
    expect(emailParty("someone@example.com")).toBe("insurer");
    expect(APPROVING_DOES.send_email).toMatch(/mock outbox/);
  });

  it("is named for the party it goes to", () => {
    expect(kindLabel(approval("hospital"))).toBe("Email to hospital");
    expect(kindLabel(approval("insurance company"))).toBe("Email to insurer");
    expect(kindLabel({ ...approval("hospital"), kind_label: "Email to hospital" })).toBe("Email to hospital");
  });
});

describe("starting and changing an email", () => {
  const underpaid = { verdict: "underpaid", cuts: [{ key: "pharmacy", label: "Medicines halved", verdict: "too_much", amount: 7500 }] };

  it("is offered only for a claim whose audit finished", () => {
    expect(canEmail(underpaid)).toBe(true);
    expect(canEmail({ verdict: "stopped" })).toBe(false);
    expect(canEmail({ verdict: "estimate" })).toBe(false);
    expect(canEmail(null)).toBe(false);
  });

  it("uses words the launcher sends to the email agent", () => {
    // claimaudit/routing.py EMAIL: the message must open with the verb and name the party
    for (const text of Object.values(EMAIL)) expect(text).toMatch(/^Email the (hospital|insurer)\b/);
    expect(claimStarters({ row: { case_id: "c1" }, plain: underpaid, res: {} }).map((s) => s.text)).toContain(EMAIL.insurer);
  });

  it("offers changes to the draft and the other party under an email chat", () => {
    expect(followUps({ email: "Email the hospital about this bill" })).toEqual(["Write it again, shorter", "Write it again in a firmer tone", "Email the insurer about this claim too"]);
    expect(followUps({ email: "Email the insurer to explain the deductions", asked: ["Write it again, shorter"] })).toEqual(["Write it again in a firmer tone", "Email the hospital about this claim too"]);
    expect(followUps({ email: "Email the hospital", pending: [{}] })).toEqual([]);
  });
});
