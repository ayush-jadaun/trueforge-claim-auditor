import { describe, expect, it } from "vitest";
import { MAX_UPLOAD_BYTES, assignNames, caseIdFrom, guessName, slug, toBase64, uploadProblem, uploadWarning } from "./upload.js";

describe("guessName", () => {
  it("keeps a file that already has an input name, whatever its case or folder", () => {
    expect(guessName("claim.json")).toBe("claim.json");
    expect(guessName("Bill.CSV")).toBe("bill.csv");
    expect(guessName("judge-1/settlement.pdf")).toBe("settlement.pdf");
  });
  it("places a renamed file by its type and its words", () => {
    expect(guessName("judge1_claim.json")).toBe("claim.json");
    expect(guessName("normal-case.csv")).toBe("bill.csv");
    expect(guessName("hospital final.pdf")).toBe("bill.pdf");
    expect(guessName("insurer_letter.pdf")).toBe("settlement.pdf");
    expect(guessName("settlement-lines.csv")).toBe("settlement.csv");
    expect(guessName("quote.CSV")).toBe("quote.csv");
    expect(guessName("pre-admission-estimate.json")).toBe("estimate.json");
  });
  it("leaves out results of an earlier audit and files that are not inputs", () => {
    for (const n of ["expected.json", "audit.json", "overrides.json", "facts.json", "bill.extracted.csv", "insurer_reply.json", "notes.txt", "README", ""]) expect(guessName(n)).toBe("");
  });
});

describe("assignNames", () => {
  it("gives each name once and leaves a second candidate for the person to place", () => {
    expect(assignNames(["claim.json", "bill.csv", "extra.csv", "expected.json"])).toEqual(["claim.json", "bill.csv", "", ""]);
    expect(assignNames(["more.csv"], ["bill.csv"])).toEqual([""]);
  });
});

describe("caseIdFrom", () => {
  const at = new Date(2026, 11, 16, 9, 5, 7);
  it("names the claim after its claim_id", () => {
    expect(caseIdFrom('{"claim_id": "JUDGE-1"}', at)).toBe("JUDGE-1");
    expect(caseIdFrom('\uFEFF{"claim_id": "Judge 1 / normal"}', at)).toBe("Judge-1-normal");
    expect(caseIdFrom('{"claim_id": 42}', at)).toBe("42");
  });
  it("falls back to a dated name when there is no usable claim_id", () => {
    for (const t of ["", "not json", "[]", '{"claim_id": ""}', '{"claim_id": "///"}', '{"claim_id": {"a": 1}}']) expect(caseIdFrom(t, at)).toBe("claim-090507");
  });
});

describe("slug", () => {
  it("keeps to the launcher's folder rule", () => {
    expect(slug("  a b/c  ")).toBe("a-b-c");
    expect(slug("x".repeat(80))).toHaveLength(64);
    expect(slug("../..")).toBe("");
  });
});

describe("uploadProblem", () => {
  const files = [{ name: "claim.json", size: 600 }, { name: "bill.csv", size: 300 }];
  it("passes a named claim with its files", () => {
    expect(uploadProblem("JUDGE-1", files, ["sample-normal"])).toBe("");
    expect(uploadProblem("JUDGE-1", [...files, { name: "", size: 9e9 }], [])).toBe(""); // a left-out file is not sent
  });
  it("says what is wrong", () => {
    expect(uploadProblem("JUDGE-1", [], [])).toMatch(/Choose the claim's files/);
    expect(uploadProblem("JUDGE-1", [{ name: "", size: 1 }], [])).toMatch(/Choose the claim's files/);
    expect(uploadProblem("JUDGE-1", [...files, { name: "bill.csv", size: 1 }], [])).toMatch(/saved as bill\.csv/);
    expect(uploadProblem("", files, [])).toMatch(/name/);
    expect(uploadProblem("judge 1", files, [])).toMatch(/letters, digits/);
    expect(uploadProblem("Sample-Normal", files, ["sample-normal"])).toMatch(/already exists/);
    expect(uploadProblem("big", [{ name: "bill.pdf", size: MAX_UPLOAD_BYTES + 1 }], [])).toMatch(/at most 16 MB/);
  });
});

describe("uploadWarning", () => {
  it("is quiet for a complete claim or estimate", () => {
    expect(uploadWarning([{ name: "claim.json" }, { name: "bill.pdf" }])).toBe("");
    expect(uploadWarning([{ name: "estimate.json" }, { name: "quote.csv" }])).toBe("");
    expect(uploadWarning([])).toBe("");
  });
  it("mentions a missing part without blocking", () => {
    expect(uploadWarning([{ name: "bill.csv" }])).toMatch(/no claim\.json/);
    expect(uploadWarning([{ name: "claim.json" }])).toMatch(/no bill/);
    expect(uploadWarning([{ name: "quote.csv" }])).toMatch(/both/);
  });
});

describe("toBase64", () => {
  it("encodes bytes exactly, including a file larger than one chunk", async () => {
    expect(await toBase64(new Blob(["row,amount\n1,₹40"]))).toBe(Buffer.from("row,amount\n1,₹40").toString("base64"));
    const big = new Uint8Array(100_000).map((_, i) => i % 256);
    expect(await toBase64(new Blob([big]))).toBe(Buffer.from(big).toString("base64"));
    expect(await toBase64(new Blob([]))).toBe("");
  });
});
