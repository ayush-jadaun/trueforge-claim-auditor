import { describe, expect, it } from "vitest";
import { nextEnabled, placement, typeahead } from "./Select.jsx";

const viewport = { width: 1200, height: 800 };
const rect = (left, top, width = 200, height = 36) => ({ left, top, width, height, right: left + width, bottom: top + height });
const options = [{ label: "Rejected the grievance" }, { label: "Paid part of it", disabled: true }, { label: "Paid it in full" }, { label: "No reply yet" }];

describe("placement", () => {
  it("opens below the button, left edges aligned, at least as wide as the button", () => {
    expect(placement(rect(100, 100), 160, 240, viewport)).toEqual({ minWidth: 200, maxHeight: 360, top: 142, left: 100 });
  });
  it("opens above when only the space above fits the list", () => {
    const p = placement(rect(100, 740), 160, 240, viewport);
    expect(p.bottom).toBe(800 - 740 + 6);
    expect(p.top).toBeUndefined();
  });
  it("aligns to the button's right edge when the list would leave the window", () => {
    const p = placement(rect(1050, 100, 120), 160, 300, viewport);
    expect(p.right).toBe(1200 - 1170);
    expect(p.left).toBeUndefined();
  });
  it("never lets a long list run past the window: it gets shorter and scrolls", () => {
    // a short window where neither side fits the whole list: it stays below and is capped to the room there
    const p = placement(rect(100, 180), 900, 240, { width: 1200, height: 400 });
    expect(p.top).toBe(222);
    expect(p.maxHeight).toBe(400 - 216 - 18);
  });
});

describe("keyboard", () => {
  it("skips disabled options and stops at the ends", () => {
    expect(nextEnabled(options, 0, 1)).toBe(2);
    expect(nextEnabled(options, 2, -1)).toBe(0);
    expect(nextEnabled(options, 3, 1)).toBe(3);
    expect(nextEnabled(options, -1, 1)).toBe(0);
    expect(nextEnabled(options, options.length, -1)).toBe(3);
  });
  it("jumps to the option that starts with what was typed", () => {
    expect(typeahead(options, "n", 0)).toBe(3);
    expect(typeahead(options, "paid", 0)).toBe(2); // "Paid part of it" is disabled
    expect(typeahead(options, "x", 0)).toBe(-1);
  });
});
