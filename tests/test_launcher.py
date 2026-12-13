"""Model fallback: classifier, switch order, 429 retry, watchdog. A fake TrueForge stands in for the real one."""
import time
from types import SimpleNamespace as NS

from claimaudit import launcher


def test_classify():
    assert launcher.classify("Provider error (429): rate limit") == "retry"
    for e in ("Provider error (401): bad key", "403 Forbidden", "(404) model not found", "(503) overloaded",
              "Cannot connect to API", "something odd"):
        assert launcher.classify(e) == "switch"


def ev(type_, **kw):
    return NS(type=type_, id=str(time.time()), **kw)


def done(status="done", message=""):
    return ev("turn.done", state=NS(status=status, message=message, metrics=NS(total_input_tokens=100, total_output_tokens=10)))


class Stream:
    def __init__(self, events, hang=0):
        self.events, self.hang = events, hang

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        if self.hang:
            time.sleep(self.hang)
        yield ev("turn.created", turn_id="t1")
        yield from self.events


class FakeTF:
    """script: model -> list of events for its turn (or ('hang', seconds))."""

    def __init__(self, script):
        self.script, self.created, self.cancelled = script, [], []
        self.sessions = self

    def create(self, agent, metadata):
        self.created.append(metadata)
        return NS(data=NS(id=f"s{len(self.created)}"))

    def update(self, **kw):
        pass

    def cancel(self, session_id):
        self.cancelled.append(session_id)

    def create_turn_stream(self, session_id, input):
        model = self.created[-1]["model"]
        step = self.script[model].pop(0)
        if step[0] == "slow":  # silent for a while, then answers and finishes
            return Stream([ev("model.message"), done()], hang=step[1])
        return Stream([], hang=step[1]) if step[0] == "hang" else Stream(step)

    def list_turns(self, session_id):
        return []


def _run(script, chain, monkeypatch, watchdog="5", first=None, last=None):
    monkeypatch.setenv("WATCHDOG_SECONDS", watchdog)
    monkeypatch.setenv("FIRST_RESPONSE_SECONDS", first or watchdog)
    monkeypatch.setenv("LAST_MODEL_SECONDS", last or watchdog)
    tf = FakeTF(script)
    run = launcher.new_run("c01", "Audit claim c01")
    launcher.run_with_fallback(run, tf, chain, lambda m: {"model": m}, sleep=lambda s: None)
    return run, tf


def test_first_model_ok(monkeypatch):
    run, tf = _run({"m1": [[done()]]}, [(1, "m1"), (3, "m3")], monkeypatch)
    assert run["state"] == "done" and [m["model"] for m in tf.created] == ["m1"] and run["tokens_in"] == 100


def test_auth_error_switches_to_next_model_in_a_fresh_session(monkeypatch):
    run, tf = _run({"m1": [[done("error", "Provider error (401): invalid key")]], "m3": [[done()]]},
                   [(1, "m1"), (3, "m3")], monkeypatch)
    assert run["state"] == "done" and run["slot"] == 3 and [m["model"] for m in tf.created] == ["m1", "m3"]
    assert "switched to Model 3" in run["notices"][0] and [m["attempt"] for m in tf.created] == ["1", "2"]
    assert all(m["run_id"] == run["run_id"] and m["case_id"] == "c01" for m in tf.created)


def test_429_retries_once_on_same_model_then_switches(monkeypatch):
    err = [done("error", "Provider error (429): slow down")]
    run, tf = _run({"m1": [err, list(err)], "m2": [[done()]]}, [(1, "m1"), (2, "m2")], monkeypatch)
    assert [m["model"] for m in tf.created] == ["m1", "m1", "m2"] and run["state"] == "done"


def test_watchdog_cancels_a_silent_model(monkeypatch):
    run, tf = _run({"m1": [("hang", 2)], "m2": [[done()]]}, [(1, "m1"), (2, "m2")], monkeypatch, watchdog="0.5")
    assert tf.cancelled == ["s1"] and run["attempts"][0]["outcome"] == "stalled" and run["state"] == "done"


def test_all_models_failed(monkeypatch):
    bad = [done("error", "(500) boom")]
    run, _ = _run({"m1": [bad], "m2": [list(bad)]}, [(1, "m1"), (2, "m2")], monkeypatch)
    assert run["state"] == "failed" and "All 2 models failed" in run["error"]


def test_no_models_configured(monkeypatch):
    run, _ = _run({}, [], monkeypatch)
    assert run["state"] == "failed" and "MODEL_1" in run["error"]


def test_waiting_for_approval_is_not_a_stall(monkeypatch):
    evs = [ev("tool.approval_required"), done()]
    run, tf = _run({"m1": [evs]}, [(1, "m1")], monkeypatch, watchdog="0.5")
    assert run["state"] == "done" and tf.cancelled == []


def test_tool_names_from_streamed_deltas():
    buf = {}
    chunks = [{"tool_calls": [{"index": 0, "function": {"name": "call_tool", "arguments": ""}}]},
              {"tool_calls": [{"index": 0, "function": {"arguments": '{"tool_name": "audit_'}}]},
              {"tool_calls": [{"index": 0, "function": {"arguments": 'claim"}'}}]},
              {"finish_reason": "tool_calls"}]
    outs = [launcher.delta_tool_names(buf, NS(id="m1", tool_calls=c.get("tool_calls"), finish_reason=c.get("finish_reason")))
            for c in chunks]
    assert outs == [None, None, None, ["audit_claim"]] and buf == {}
    sys_only = [{"tool_calls": [{"index": 0, "function": {"name": "list_tools", "arguments": "{}"}}]}, {"finish_reason": "tool_calls"}]
    assert [launcher.delta_tool_names(buf, NS(id="m2", tool_calls=c.get("tool_calls"), finish_reason=c.get("finish_reason")))
            for c in sys_only][-1] == []


def test_session_titles_fit_trueforge_limit():
    m = "azure-foundry/deepseek-v4-1-flash-2"
    assert launcher.session_title("c01", m, 1) == "Audit c01 · DeepSeek V4.1 Flash · try 1"
    assert launcher.session_title("sample-missing-docs", m, 2) == "sample-missing-docs · DeepSeek · try 2"
    assert all(len(launcher.session_title("x" * n, m, 3)) <= 50 for n in (1, 30, 45, 64))


def test_selected_claim_is_sent_to_the_model():
    """"Tell me about this" with a claim picked in the app must reach the model with the case id; the page keeps the typed text."""
    from claimaudit.launcher import with_case_context
    assert with_case_context("sample-normal", "Tell me about this").startswith("Tell me about this\n\n[Selected claim in the app: sample-normal.")
    assert with_case_context("sample-normal", "Audit claim sample-normal") == "Audit claim sample-normal"  # already named
    assert with_case_context("sample-normal", "audit claim SAMPLE-NORMAL") == "audit claim SAMPLE-NORMAL"


def test_run_sends_context_but_keeps_typed_instruction():
    from claimaudit import launcher
    seen = []

    class Fake(launcher.Attempt):
        def run(self):
            seen.append(self.instruction)
            return "done", ""

    run = launcher.new_run("sample-normal", "Tell me about this")
    orig, launcher.Attempt = launcher.Attempt, Fake
    try:
        launcher.run_with_fallback(run, tf=type("T", (), {"sessions": None})(), chain=[(1, "m")], spec_for=lambda m: None)
    finally:
        launcher.Attempt = orig
    assert len(seen) == 1 and seen[0].startswith("Tell me about this\n\n[Selected claim in the app: sample-normal.") and "Audit claim sample-normal" in seen[0]
    assert run["instruction"] == "Tell me about this" and run["state"] == "done"


def test_slow_first_response_gets_a_grace_period(monkeypatch):
    """The real failure: the model's first output took >12 s, the watchdog cancelled, and with one model the run died."""
    run, tf = _run({"m1": [("slow", 1)], "m2": [[done()]]}, [(1, "m1"), (2, "m2")], monkeypatch, watchdog="0.3", first="3")
    assert tf.cancelled == [] and run["state"] == "done" and run["slot"] == 1


def test_last_model_is_not_cancelled_by_the_short_watchdog(monkeypatch):
    run, tf = _run({"m1": [("slow", 1)]}, [(1, "m1")], monkeypatch, watchdog="0.3", first="0.3", last="3")
    assert tf.cancelled == [] and run["state"] == "done"


def test_last_model_still_stalls_after_its_long_limit(monkeypatch):
    run, tf = _run({"m1": [("hang", 2)]}, [(1, "m1")], monkeypatch, watchdog="0.2", first="0.2", last="0.5")
    assert tf.cancelled == ["s1"] and run["state"] == "failed" and "no response for 0.5 s" in run["error"]


def test_model_1_runs_as_the_registered_agent_only_when_it_matches(monkeypatch):
    """Sessions point at the registered claim-auditor agent (so TrueForge lists them under it) only if its model,
    prompt, tools and gates equal the code's; a stale registration or a fallback model uses the inline spec."""
    from types import SimpleNamespace as NS
    from scripts.setup_agent import manifest
    m1 = "provider/model-1"
    current = manifest(m1, "conn")

    class Agents:
        def __init__(self, man):
            self.man = man

        def list(self, agent_name=None):
            return [NS(name="claim-auditor", manifest=self.man)] if self.man is not None else []

    def chooser(man):
        return launcher.agent_chooser(NS(agents=Agents(man)), "conn", manifest)

    assert chooser(current)(m1) == {"name": "claim-auditor"}
    stale = current.model_copy(update={"instructions": current.instructions + "\nold rule"})
    assert "spec" in chooser(stale)(m1)
    assert "spec" in chooser(None)(m1)                              # not registered
    assert "spec" in chooser(current)("provider/model-2")           # fallback model differs from the registered one
    gate_less = manifest(m1, "conn")
    gate_less.mcp_servers[0].require_approval_for_tools = []
    assert "spec" in chooser(gate_less)(m1)                         # a registration without the gates is never used
