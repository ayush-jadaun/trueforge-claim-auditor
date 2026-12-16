import { describe, expect, it } from "vitest";
import { billLabel, claimSub, sessionLink } from "./runs.js";

describe("sessionLink", () => {
  const config = { trueforge_url: "http://localhost:18790/" };
  it("uses the address the launcher put on the run", () => {
    expect(sessionLink({ session_id: "s1", session_url: "http://localhost:18790/sessions/s1" }, "s1", config)).toBe("http://localhost:18790/sessions/s1");
  });
  it("builds the address for a chat opened by session id", () => {
    expect(sessionLink(null, "s2", config)).toBe("http://localhost:18790/sessions/s2");
  });
  it("is null for a saved answer, which has no session, and before the console address is known", () => {
    expect(sessionLink({ cached: true, session_id: null, session_url: null }, null, config)).toBeNull();
    expect(sessionLink(null, "s2", null)).toBeNull();
  });
});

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
