import { describe, expect, it } from "vitest";
import { costText, usageLine } from "./Assistant.jsx";

describe("run cost", () => {
  it("adds the rupee cost next to the tokens", () => {
    const run = { model_label: "M", tokens_in: 1000, tokens_out: 100, tokens_cached: 500, cost_inr: 1.2345 };
    expect(usageLine(run)).toBe("M · 1,000 tokens in · 50% read from the provider's cache · 100 out · about ₹1.23");
  });
  it("shows nothing for an unpriced run, never ₹0", () => {
    expect(usageLine({ tokens_in: 10, tokens_out: 1, cost_inr: null })).toBe("10 tokens in · 1 out");
    expect(costText(undefined)).toBe("");
    expect(costText(0.004)).toBe("under ₹0.01");
  });
});
