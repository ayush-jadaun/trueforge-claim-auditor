import { describe, expect, it } from "vitest";
import { ago, clauseNumber, count, cronText, dropEmptyResultLine, inr, moneyParts, sessionLabel } from "./format.js";

describe("inr", () => {
  it("uses Indian grouping", () => {
    expect(inr(123456)).toBe("₹1,23,456");
    expect(inr(6750)).toBe("₹6,750");
    expect(inr(5000000)).toBe("₹50,00,000");
    expect(inr(0)).toBe("₹0");
  });
  it("shows paise only when present or asked", () => {
    expect(inr(44100.5)).toBe("₹44,100.50");
    expect(inr(44100, { paise: true })).toBe("₹44,100.00");
  });
  it("formats negatives with a real minus sign", () => {
    expect(inr(-10000)).toBe("−₹10,000");
  });
  it("accepts numeric strings and rejects junk", () => {
    expect(inr("78000")).toBe("₹78,000");
    expect(inr("1,23,456")).toBe("₹1,23,456");
    expect(inr(null)).toBe("—");
    expect(inr(undefined)).toBe("—");
    expect(inr("abc")).toBe("—");
  });
});

describe("count / ago / clause / cron", () => {
  it("counts with grouping", () => expect(count(1018)).toBe("1,018"));
  it("ago handles seconds, ISO strings and ms", () => {
    const now = Date.parse("2026-12-13T12:00:00Z");
    expect(ago(now / 1000 - 10, now)).toBe("just now");
    expect(ago(now / 1000 - 120, now)).toBe("2 min ago");
    expect(ago("2026-12-13T09:00:00Z", now)).toBe("3 h ago");
    expect(ago(now - 5 * 86400000, now)).toBe("5 days ago");
    expect(ago(null, now)).toBe("");
  });
  it("finds the clause number", () => {
    expect(clauseNumber("BASIC §4.3 If room rent exceeds limit")).toBe("4.3");
    expect(clauseNumber("PLUS § 5.1 Items")).toBe("5.1");
    expect(clauseNumber("Clause 4.3 proportionate deduction")).toBe(null);
  });
  it("reads simple crons", () => {
    expect(cronText("0 9 * * *", "Asia/Kolkata")).toBe("Every day at 09:00 IST");
    expect(cronText("0 * * * *")).toBe("Every hour");
    expect(cronText("*/5 1 * * 2")).toBe("*/5 1 * * 2");
  });
  it("shortens session titles", () => {
    expect(sessionLabel("Audit sample-normal · DeepSeek V4.1 Flash · try 1")).toBe("Audit sample-normal");
    expect(sessionLabel("", "c18")).toBe("Audit c18");
  });
});

describe("moneyParts", () => {
  it("marks every money figure and keeps the text intact", () => {
    const parts = moneyParts("You settled ₹37,350 against Rs. 78,000 and 6,750/- on 14 days");
    expect(parts.map((p) => p.text).join("")).toBe("You settled ₹37,350 against Rs. 78,000 and 6,750/- on 14 days");
    expect(parts.filter((p) => p.money).map((p) => p.value)).toEqual([37350, 78000, 6750]);
  });
  it("leaves plain numbers alone", () => {
    expect(moneyParts("row 5 of claim 2026, §4.3").some((p) => p.money)).toBe(false);
  });
});

describe("dropEmptyResultLine", () => {
  it("removes the closing line only when it reports nothing", () => {
    expect(dropEmptyResultLine("Covered after 24 months (clause 3.5).\n\nResult: information only | Action: none")).toBe("Covered after 24 months (clause 3.5).");
    expect(dropEmptyResultLine("Answer.\n`Result: information only | Action: none`")).toBe("Answer.");
  });
  it("keeps a result that says something", () => {
    const text = "Letter drafted.\nResult: underpaid by ₹4,200 | Action: grievance GRV-1 written to the mock outbox";
    expect(dropEmptyResultLine(text)).toBe(text);
    expect(dropEmptyResultLine("Result: information only | Action: none\nand then more")).toBe("Result: information only | Action: none\nand then more");
  });
});
