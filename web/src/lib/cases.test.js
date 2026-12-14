import { describe, expect, it } from "vitest";
import { claimToAudit } from "./cases.js";
import { cardsToText, separateTables, tableRows, unescapeMarkdown } from "./format.js";

const rows = [{ case_id: "j01-hard", claim_id: "J01-HARD" }, { case_id: "j10-normal" }, { case_id: "normal" }];

describe("claimToAudit", () => {
  it("switches when the message asks to audit another claim", () => {
    expect(claimToAudit("Audit claim j10-normal.", rows, "j01-hard")).toBe("j10-normal");
    expect(claimToAudit("check claim normal", rows, "j01-hard")).toBe("normal");
  });
  it("stays on the current claim otherwise", () => {
    expect(claimToAudit("Audit claim J01-HARD", rows, "j01-hard")).toBe(null);
    expect(claimToAudit("how is this different from j10-normal?", rows, "j01-hard")).toBe(null);
    expect(claimToAudit("check the normal ward charges", rows, "j01-hard")).toBe(null);
    expect(claimToAudit("audit claim j10-normal-b", rows, "j01-hard")).toBe(null);
  });
});

describe("cardsToText", () => {
  const card = ['Here it is:', '', '```openui', 'root = Stack([card])', 'hdr = CardHeader("Escalation — j07", "as of 2026-12-14")',
    'call = Callout("warning", "Grievance \\"missing\\"", "Verify the filing.")', 'k1 = Card([TextContent("Billed", "small")], "sunk")',
    'card = Card([hdr, call])', '```'].join("\n");
  it("keeps the words and drops the code", () => {
    const out = cardsToText(card);
    expect(out).toContain("**Escalation — j07 · as of 2026-12-14**");
    expect(out).toContain('Grievance "missing": Verify the filing.');
    expect(out).not.toMatch(/openui|Stack|Billed/);
  });
  it("handles a cut-off block and leaves other text alone", () => {
    expect(cardsToText('A\n```openui\nroot = Stack([card])')).toBe("A");
    expect(cardsToText("Plain reply")).toBe("Plain reply");
  });
});

describe("markdown in replies", () => {
  it("reads pipe tables and drops escapes", () => {
    expect(tableRows(["| Item | Amount |", "|---|---|", "| Billed | 5 |"])).toEqual([["Item", "Amount"], ["Billed", "5"]]);
    expect(tableRows(["a | b", "c"])).toBe(null);
    expect(separateTables("Line by line\n| a |\n| b |\nafter").split(/\n{2,}/)).toEqual(["Line by line", "| a |\n| b |", "after"]);
    expect(unescapeMarkdown("insurer\\_amount \\(x\\)")).toBe("insurer_amount (x)");
  });
});
