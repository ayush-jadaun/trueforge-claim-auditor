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
        return Stream([], hang=step[1]) if step[0] == "hang" else Stream(step)

    def list_turns(self, session_id):
        return []


def _run(script, chain, monkeypatch, watchdog="5"):
    monkeypatch.setenv("WATCHDOG_SECONDS", watchdog)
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
