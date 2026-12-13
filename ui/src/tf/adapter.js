// One interface over two implementations: the JS SDK (default) and the launcher's /api/sessions fallbacks.
// If an SDK call fails for a reason the fallback could fix (network, 5xx, 404, 403, a parse error), the adapter
// switches to the launcher for the rest of the page's life. ?tf=launcher forces the fallback, ?tf=sdk forbids it.

export const METHODS = ["ping", "listSessions", "sessionView", "pendingApprovals", "allApprovals", "approve", "deny", "answer", "sendMessage", "listSchedules", "runSchedule", "listScheduleRuns", "startAgentTask"];

export function statusOf(e) {
  return e?.statusCode ?? e?.status ?? e?.rawResponse?.status ?? null;
}

/** Errors that the other path would hit the same way are not worth a switch (bad input, already decided). */
export function shouldFallback(e) {
  const s = statusOf(e);
  if (s === 400 || s === 409 || s === 413 || s === 422) return false;
  return true;
}

export function createAdapter({ sdk, launcher, force = null, onSwitch = null } = {}) {
  let mode = force === "launcher" || !sdk ? "launcher" : "sdk";
  let lastError = null;
  const listeners = new Set();
  const notify = () => listeners.forEach((f) => f(mode, lastError));

  const adapter = {
    get mode() {
      return mode;
    },
    get lastError() {
      return lastError;
    },
    onModeChange(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };

  for (const name of METHODS) {
    adapter[name] = async (...args) => {
      // A time-limited trust rule needs the MCP connector's name, which only the launcher knows: always go through it.
      if (name === "approve" && args[1] && args[1].trustMinutes && launcher) return launcher.approve(...args);
      if (mode === "sdk") {
        try {
          return await sdk[name](...args);
        } catch (e) {
          if (force === "sdk" || !launcher || !shouldFallback(e)) throw e;
          lastError = e;
          mode = "launcher";
          if (onSwitch) onSwitch(e, name);
          notify();
        }
      }
      return launcher[name](...args);
    };
  }

  /** Poll a session and call onView(view) on every change. Returns stop(). */
  adapter.followSession = (sid, onView, { fast = 1500, slow = 5000, onError = null } = {}) => {
    let stopped = false;
    let timer = null;
    let lastKey = "";
    const tick = async () => {
      if (stopped) return;
      let delay = slow;
      try {
        const view = await adapter.sessionView(sid);
        if (stopped) return;
        const key = JSON.stringify([view.status, view.updatedAt, view.pending.length, (view.questions || []).length, view.turns && view.turns.length, view.turns && view.turns.map((t) => [t.steps.length, t.text.length, t.status, t.approvals.map((a) => a.decision && a.decision.status), (t.questions || []).map((q) => q.answer)])]);
        if (key !== lastKey) {
          lastKey = key;
          onView(view);
        }
        delay = view.status === "running" || view.status === null ? fast : view.status === "paused" ? fast * 2 : slow;
      } catch (e) {
        if (onError) onError(e);
      }
      if (!stopped) timer = setTimeout(tick, delay);
    };
    tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  };

  return adapter;
}
