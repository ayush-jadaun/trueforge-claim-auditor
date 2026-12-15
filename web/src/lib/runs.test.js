import { describe, expect, it } from "vitest";
import { billLabel, claimSub } from "./runs.js";

describe("billLabel", () => {
  it("names a file type as a bill", () => {
    expect(billLabel("csv")).toBe("CSV bill");
    expect(billLabel("pdf")).toBe("PDF bill");
  });
  it("keeps the launcher's own text for anything else, without shouting it", () => {
    expect(billLabel("estimate (quote.csv)")).toBe("Estimate (quote.csv)");
    expect(billLabel("")).toBe("");
    expect(billLabel(null)).toBe("");
  });
});

describe("claimSub", () => {
  it("shows the folder and policy once audited, the bill before that", () => {
    expect(claimSub({ case_id: "sample-normal", audited: true, policy_name: "Synthetic Shield Plus", bill: "csv" })).toBe("sample-normal · Shield Plus");
    expect(claimSub({ case_id: "sample-pdf-bill", audited: false, policy_name: "", bill: "pdf" })).toBe("PDF bill · new");
    expect(claimSub({ case_id: "sample-estimate", audited: false, policy_name: "Synthetic Shield Basic", bill: "estimate (quote.csv)" })).toBe("Estimate (quote.csv) · Shield Basic");
  });
});
