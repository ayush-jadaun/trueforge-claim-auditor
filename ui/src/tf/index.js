import { createAdapter } from "./adapter.js";
import { createSdkImpl } from "./sdk.js";
import { createLauncherImpl } from "./launcher.js";
import { forcedTf, isMock } from "../lib/api.js";
import { createMockTf } from "../dev/fixtures.js";

function make() {
  if (isMock()) {
    const m = createMockTf();
    return createAdapter({ sdk: m, launcher: m, force: forcedTf() });
  }
  return createAdapter({
    sdk: createSdkImpl(),
    launcher: createLauncherImpl(),
    force: forcedTf(),
    onSwitch: (e, method) => console.warn(`[tf] SDK call ${method} failed (${e && e.message}); using the launcher fallback from now on`),
  });
}

export const tf = make();
