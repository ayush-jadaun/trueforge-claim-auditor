import { describe, expect, it } from "vitest";
import { hostOf, ruleLinks, ruleOutcome, ruleStatus, rulesFromSteps } from "./rules.js";

const PED = {
  rule: "REG-PED-36",
  title: "Pre-existing disease waiting period at most 36 months",
  summary: "Capped at 36 months.",
  circular: "IRDAI (Insurance Products) Regulations 2024, Schedule III, para 7",
  source_url: "https://taxguru.in/copy.html",
  official_url: "https://egazette.gov.in/WriteReadData/2024/253325.pdf",
  status: "source_checked",
  applies_from: "2024-04-01",
  issued_by: "IRDAI",
};
const OLD = { rule: "REG-NO-PROP-ICU", title: "Historical guidance", circular: "Superseded IRDAI/HLT/REG/CIR/151/06/2020, para 7", source_url: "https://taxguru.in/old.html", supersession_url: "https://actuariesindia.org/annexure.pdf", status: "superseded", issued_by: "IRDAI" };
const CATALOGUE = {
  rules: [PED, OLD],
  documents: [
    { id: "ombudsman-rules-2017", match: "Insurance Ombudsman Rules", title: "Insurance Ombudsman Rules, 2017", issued_by: "Government of India", official_url: "https://www.cioins.co.in/rules.pdf" },
    { id: "ppi-master-circular-2024", match: "Protection of Policyholders", title: "Master Circular", issued_by: "IRDAI", official_url: "https://irdai.gov.in/x" },
  ],
};

describe("a government rule on screen", () => {
  it("links to the issuing body first and names every host", () => {
    expect(ruleLinks(PED)).toEqual([
      { href: PED.official_url, label: "Official text", host: "egazette.gov.in", official: true },
      { href: PED.source_url, label: "Copy that was checked", host: "taxguru.in", official: false },
    ]);
    expect(ruleLinks(OLD).map((l) => l.label)).toEqual(["Text that was checked", "What replaced it"]);
    expect(hostOf("https://www.cioins.co.in/a b.pdf")).toBe("cioins.co.in");
  });

  it("never links to anything that is not https", () => {
    expect(ruleLinks({ official_url: "javascript:alert(1)", source_url: "http://plain.example/x" })).toEqual([]);
  });

  it("says whether a rule is in force or only history", () => {
    expect(ruleStatus(PED)).toEqual({ label: "In force since 1 Apr 2024", tone: "ok" });
    expect(ruleStatus(OLD)).toEqual({ label: "Superseded · shown as history", tone: "neutral" });
  });

  it("shows an outcome only when there is one, broken or not", () => {
    expect(ruleOutcome(PED)).toBeNull();
    expect(ruleOutcome({ ...PED, check: { result: "no_conflict" } })).toEqual({ label: "This policy follows it", tone: "ok" });
    expect(ruleOutcome({ ...PED, check: { result: "conflict" } }).tone).toBe("cut");
    expect(ruleOutcome({ ...PED, why: "row 5 may not be cut" })).toEqual({ label: "Raised on this claim", tone: "cut" });
    expect(ruleOutcome({ ...PED, check: { result: "information" } }).label).toBe("For your information");
  });
});

describe("rulesFromSteps", () => {
  it("finds the rules a turn's tools returned, each once, with the catalogue's links", () => {
    const steps = [
      { tool: "explain", response: { found: true, sources: [{ rule: "REG-PED-36", title: PED.title, circular: PED.circular, source_url: PED.source_url, status: "source_checked" }, { citation: "Insurance Ombudsman Rules 2017, Rule 14(3)" }] } },
      { tool: "scan_policy", response: { conflicts: [{ rule: "REG-PED-36", clause: "TRAP §3", detail: "48 months; the regulator allows at most 36" }] } },
      { tool: "check_escalation", response: { routes: [{ name: "IRDAI Bima Bharosa", rule: "IRDAI Master Circular on Protection of Policyholders' Interests 2024: 14-day grievance resolution" }, { name: "Insurance Ombudsman", rule: "Insurance Ombudsman Rules 2017, Rule 14(3)" }] } },
    ];
    const found = rulesFromSteps(steps, CATALOGUE);
    expect(found.map((r) => r.id)).toEqual(["REG-PED-36", "ombudsman-rules-2017", "ppi-master-circular-2024"]);
    expect(found[0].official_url).toBe(PED.official_url);
    expect(found[1]).toMatchObject({ issued_by: "Government of India", citation: "Insurance Ombudsman Rules 2017, Rule 14(3)" });
  });

  it("lists a rule that nobody broke", () => {
    const found = rulesFromSteps([{ tool: "explain", response: { sources: [{ rule: "REG-PED-36", title: PED.title }] } }], CATALOGUE);
    expect(found).toHaveLength(1);
    expect(ruleOutcome(found[0])).toBeNull();
  });

  it("uses the tool's own text before the catalogue has loaded, and drops what it cannot show", () => {
    const steps = [{ tool: "audit_claim", response: { rules_you_can_question: ["REG-PED-36"] } }, { tool: "explain", response: { sources: [{ rule: "REG-NO-PROP-ICU", title: "Historical guidance" }] } }];
    expect(rulesFromSteps(steps, null).map((r) => r.id)).toEqual(["REG-NO-PROP-ICU"]);
    expect(rulesFromSteps(steps, CATALOGUE).map((r) => r.id)).toEqual(["REG-PED-36", "REG-NO-PROP-ICU"]);
  });

  it("ignores failed calls, other tools and odd shapes", () => {
    expect(rulesFromSteps([{ tool: "explain", response: { error: "x", sources: [PED] } }, { tool: "get_claim", response: "text" }, { tool: "x", response: { sources: [{ rule: "not a rule id" }, null] } }, null], CATALOGUE)).toEqual([]);
    expect(rulesFromSteps(undefined, undefined)).toEqual([]);
  });
});
