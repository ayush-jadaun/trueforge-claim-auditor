import { afterEach, expect, it, vi } from "vitest";
import { api } from "./api.js";

afterEach(() => vi.unstubAllGlobals());

it("keeps refreshes tied to the selected claim or policy", async () => {
  const calls = [];
  vi.stubGlobal("fetch", async (path, options) => {
    calls.push([path, options.body && JSON.parse(options.body)]);
    return { ok: true, text: async () => "{}" };
  });
  await api.startRun("C1", "Audit claim C1");
  await api.startRun("C1", "Audit claim C1", { fresh: true });
  await api.startPolicyRun("basic", "Show policy", { fresh: true });
  await api.routeTask("Show my bill", "", "C1");
  await api.cache();
  expect(calls).toEqual([
    ["/api/runs", { case_id: "C1", instruction: "Audit claim C1" }],
    ["/api/runs", { case_id: "C1", instruction: "Audit claim C1", fresh: true }],
    ["/api/runs", { policy_id: "basic", instruction: "Show policy", fresh: true }],
    ["/api/runs/route", { instruction: "Show my bill", policy_id: "", case_id: "C1" }],
    ["/api/cache", undefined],
  ]);
});
