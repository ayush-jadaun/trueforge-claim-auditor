import { describe, expect, it } from "vitest";
import { claimStarters, followUps, fresh, policyStarters } from "./prompts.js";

const texts = (list) => list.map((x) => (typeof x === "string" ? x : x.text));
const underpaid = {
  verdict: "underpaid",
  cuts: [
    { key: "room_rent_cap", label: "Room cost twice your limit", verdict: "correct", amount: 12000 },
    { key: "pharmacy", label: "Medicines halved", verdict: "too_much", amount: 7500 },
    { key: "copay", label: "10% co-pay", verdict: "correct", amount: 4900 },
  ],
};

describe("policy starters", () => {
  it("follow the policy's own limits", () => {
    const capped = texts(policyStarters({ room: "1% of SI/day", copay: "10% on every claim", sub_limits: 1, to_question: 0 }));
    expect(capped).toContain("Which hospital room can I pick without a deduction?");
    expect(capped).toContain("How does the co-pay work on this policy?");
    expect(capped).toContain("Which treatments have a sub-limit?");
    const open = texts(policyStarters({ room: "No limit", copay: "None", sub_limits: 0, to_question: 3 }));
    expect(open).toContain("Is there any limit on room rent?");
    expect(open).toContain("Is there a co-pay on this policy?");
    expect(open).not.toContain("Which treatments have a sub-limit?");
    expect(open).toContain("Which 3 clauses can I question under IRDAI rules?");
  });
  it("never offers more than six", () => {
    expect(policyStarters({ room: "1%", copay: "10%", sub_limits: 2, to_question: 1 }).length).toBeLessThanOrEqual(6);
  });
});

describe("claim starters", () => {
  it("ask about the audit before there is one", () => {
    expect(texts(claimStarters({ row: { case_id: "sample-normal" }, plain: null }))[0]).toBe("They paid less than I expected");
  });
  it("offer an estimate for a quote", () => {
    expect(texts(claimStarters({ row: { case_id: "sample-estimate" }, plain: null }))[0]).toBe("Estimate what I will pay before admission");
  });
  it("lead with the cut the insurer got wrong", () => {
    const list = texts(claimStarters({ row: { case_id: "x" }, plain: underpaid, res: { actions: [] } }));
    expect(list[0]).toBe("Explain this cut: Medicines halved");
    expect(list).toContain("What if they refuse?");
  });
});

describe("chips under a chat", () => {
  const base = { row: { case_id: "x" }, plain: underpaid, res: { actions: [] } };
  it("depend on the claim: a room cut suggests the room question, a co-pay the co-pay one", () => {
    const asked = ["Explain this cut: Medicines halved", "Email the insurer to explain the deductions", "What if they refuse?", "Explain this cut: Room cost twice your limit"];
    const all = followUps({ ...base, asked });
    expect(all).toEqual(["Which room should I pick next time?", "Why do I pay a co-pay?", "Would another policy have paid more?"]);
    // nothing asked yet: the cut the insurer got wrong, then writing to the insurer about it
    expect(followUps(base)).toEqual(["Explain this cut: Medicines halved", "Email the insurer to explain the deductions", "What if they refuse?"]);
    const noRoom = followUps({ row: base.row, res: base.res, plain: { verdict: "underpaid", cuts: [underpaid.cuts[1]] } });
    expect(noRoom).not.toContain("Which room should I pick next time?");
  });
  it("change once the grievance is sent", () => {
    expect(followUps({ ...base, res: { actions: [{ kind: "insurer" }] } })[0]).toBe("When must the insurer reply?");
  });
  it("drop what was already asked in this chat, whatever the punctuation", () => {
    expect(followUps({ ...base, asked: ["what if they refuse"] })).not.toContain("What if they refuse?");
  });
  it("show nothing while a decision is waiting", () => {
    expect(followUps({ ...base, pending: [{}] })).toEqual([]);
    expect(followUps({ ...base, asking: true })).toEqual([]);
  });
  it("use the policy's questions in a policy chat", () => {
    const chips = followUps({ policyId: "basic", policy: { room: "1% of SI/day", copay: "10%", sub_limits: 1 }, asked: ["Give me a short summary of this policy"] });
    expect(chips).toHaveLength(3);
    expect(chips[0]).toBe("Which hospital room can I pick without a deduction?");
  });
  it("fit a claim with missing documents or a stop", () => {
    expect(followUps({ row: base.row, plain: { verdict: "missing_documents", cuts: [] } })[0]).toBe("Which documents are missing?");
    expect(followUps({ row: base.row, plain: { verdict: "stopped", cuts: [] } })[0]).toBe("What exactly do I need to fix?");
  });
});

describe("fresh", () => {
  it("keeps order, removes repeats and caps the count", () => {
    expect(fresh(["a", "b", "A?", "c", "d"], ["b"], 2)).toEqual(["a", "c"]);
  });
});
