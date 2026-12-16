import { beforeEach, describe, expect, it } from "vitest";
import { originOf, recallOrigin, rememberOrigin } from "./origin.js";

describe("originOf", () => {
  it("names the page to go back to", () => {
    expect(originOf("/chat/run-12")).toEqual({ to: "/chat/run-12", label: "Back to chat" });
    expect(originOf("/session/abc")).toEqual({ to: "/session/abc", label: "Back to chat" });
    expect(originOf("/claims/sample-normal")).toEqual({ to: "/claims/sample-normal", label: "Back to claim" });
    expect(originOf("/claims")).toEqual({ to: "/claims", label: "Back to claims" });
    expect(originOf("/board")).toEqual({ to: "/board", label: "Back to claims" });
    expect(originOf("/approvals/ap-1").label).toBe("Back to approvals");
  });

  it("keeps the chosen claim or policy of the new-chat screen", () => {
    expect(originOf("/", "?policy=basic")).toEqual({ to: "/?policy=basic", label: "Back to new chat" });
    expect(originOf("/", "?case=sample-normal").to).toBe("/?case=sample-normal");
    expect(originOf("/")).toEqual({ to: "/", label: "Back to new chat" });
  });

  it("never treats a reference page or an unknown address as somewhere to go back to", () => {
    expect(originOf("/policy/basic")).toBeNull();
    expect(originOf("/policy")).toBeNull();
    expect(originOf("/welcome")).toBeNull();
    expect(originOf("/nowhere")).toBeNull();
    expect(originOf("https://example.com/chat/1")).toBeNull();
    expect(originOf("")).toBeNull();
  });
});

describe("rememberOrigin and recallOrigin", () => {
  const store = new Map();
  beforeEach(() => {
    store.clear();
    globalThis.sessionStorage = {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, String(v)),
    };
  });

  it("has nothing to offer in a tab that opened on the policy", () => {
    rememberOrigin("/policy/basic");
    expect(recallOrigin()).toBeNull();
  });

  it("returns the last page that was not the policy", () => {
    rememberOrigin("/chat/run-12");
    rememberOrigin("/policy/basic", "?case=sample-normal");
    expect(recallOrigin()).toEqual({ to: "/chat/run-12", label: "Back to chat" });
    rememberOrigin("/", "?policy=basic");
    rememberOrigin("/policy/basic");
    expect(recallOrigin()).toEqual({ to: "/?policy=basic", label: "Back to new chat" });
  });

  it("ignores a stored value that does not point into the app", () => {
    store.set("bimaaudit.origin", JSON.stringify({ to: "//evil.example/chat/1", label: "Back to chat" }));
    expect(recallOrigin()).toBeNull();
    store.set("bimaaudit.origin", "not json");
    expect(recallOrigin()).toBeNull();
  });
});
