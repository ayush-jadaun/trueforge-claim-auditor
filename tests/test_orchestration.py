"""Local orchestration contracts, no provider or external action."""
import ast
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from claimaudit import launcher, webapi
from scripts.setup_agent import CORE_TOOLS, GATED


@pytest.mark.parametrize("message,policy,kind", [
    ("Hello!", "", "chat"),
    ("Calculate 12.5% of 8,000", "", "arithmetic"),
    ("Show my bill rows", "", "claim"),
    ("Give me a short summary of this policy", "basic", "policy"),
    ("Explain co-pay", "basic", "definition"),
    ("Audit claim sample-normal", "", "standard"),
    ("Read my bill and file a grievance", "", "standard"),
    ("How much should the insurer pay?", "", "standard"),
    ("Is cataract covered?", "basic", "standard"),
    ("send it", "", "standard"),
    ("What is 10% of my claim?", "", "standard"),
    ("Tell me about this", "", "standard"),
])
def test_routing_scope(monkeypatch, message, policy, kind):
    monkeypatch.setenv("EASY_MODEL", "haiku")
    monkeypatch.setenv("MODEL_1", "grok")
    monkeypatch.setenv("MODEL_2", "azure")
    monkeypatch.delenv("MODEL_3", raising=False)
    assert launcher.task_for(message, policy) == kind
    normal = [(1, "grok"), (2, "azure")]
    assert launcher.model_chain(kind) == (normal if kind == "standard" else [(0, "haiku"), *normal])
    if kind != "standard":
        run = dict(instruction=message, case_id="" if policy else "sample", policy_id=policy)
        spec = launcher.routing.simple_spec("haiku", "connector", kind, run)
        tools = [tool for server in spec.mcp_servers for tool in server.enable_tools]
        assert tools == {"claim": ["get_claim"], "policy": ["get_policy"], "definition": ["explain"]}.get(kind, [])
    monkeypatch.delenv("EASY_MODEL")
    assert launcher.task_for(message, policy) == "standard"


def test_arithmetic_is_local_and_bounded():
    calc = launcher.routing.calculation
    assert calc("12.5% of 8,000").endswith("= 1000")
    assert calc("0.1 + 0.2").endswith("= 0.3")
    assert calc("1/0") == "Division by zero is undefined."
    assert calc("100 - 20 and send it") is None
    assert calc("1,23,4 + 3") is None


def test_read_without_required_tool_falls_back(monkeypatch):
    run = launcher.new_run("sample", "Show my bill")
    run["task"] = "claim"
    monkeypatch.setattr(launcher.Attempt, "run", lambda self: ("done", ""))
    monkeypatch.setattr(launcher, "_final_line", lambda *_: "")
    calls = iter([False, True])
    monkeypatch.setattr(launcher, "_called_reader", lambda *_: next(calls))
    try:
        launcher.run_with_fallback(run, None, [(0, "haiku"), (1, "grok")], str)
        assert run["state"] == "done" and run["model"] == "grok"
        assert run["attempts"][0]["detail"] == "missing required get_claim call"
    finally:
        launcher.RUNS.pop(run["run_id"])


def test_every_write_declares_approval():
    tree = ast.parse(Path("claimaudit/server.py").read_text(encoding="utf8"))
    writes = {fn.name for fn in tree.body if isinstance(fn, ast.FunctionDef)
              for dec in fn.decorator_list if isinstance(dec, ast.Call)
              and any(k.arg == "annotations" and ast.unparse(k.value) == "GATED" for k in dec.keywords)}
    assert writes == set(GATED)
    assert {"check_escalation", "mark_accident", "set_row_category", "save_policy_pack"} <= set(CORE_TOOLS + GATED)
    assert set(CORE_TOOLS).isdisjoint(GATED)


@pytest.mark.parametrize("key", ["tool_name", "toolName", "name"])
@pytest.mark.parametrize("nested", [True, False])
def test_deferred_tools_keep_name_and_arguments(key, nested):
    args = {"row": 7, "category": "diagnostics"}
    wrapper = {key: "set_row_category", "arguments": json.dumps(args) if nested else args}
    call = {"function": {"name": "call_tool", "arguments": json.dumps(wrapper)}}
    assert webapi._tool(call) == ("set_row_category", args)


@pytest.mark.parametrize("errors,expected", [
    (["HTTP 429", "HTTP 429", ""], ["first", "first", "backup"]),
    (["connection unavailable", ""], ["first", "backup"]),
    (["timeout", "offline"], ["first", "backup"]),
])
def test_retry_budget_and_outage_reporting(monkeypatch, errors, expected):
    attempts = []
    class Stub:
        def __init__(self, tf, spec, *args):
            self.sid = f"test-{len(attempts)}"
            self.tokens = [10, 2]
            self.started = True
            attempts.append(spec)

        def run(self):
            error = errors[len(attempts)-1]
            return ("error", error) if error else ("done", "")

    monkeypatch.setattr(launcher, "Attempt", Stub)
    monkeypatch.setattr(launcher, "_final_line", lambda *args: "ok")
    run = dict(started=time.time(), case_id="unit", run_id="id", instruction="Audit claim",
               attempts=[], notices=[], events=[], tokens_in=0, tokens_out=0)
    launcher.run_with_fallback(run, None, [(1, "first"), (2, "backup")], str, sleep=lambda _: None)
    assert attempts == expected
    assert run["state"] == ("failed" if errors[-1] else "done")
    assert run["tokens_in"] == 10 * len(expected)
    assert run["tokens_out"] == 2 * len(expected)


def test_first_output_timeout_is_independent_of_final_stream_timeout():
    attempt = launcher.Attempt(None, {}, "", {}, "", lambda **kw: None, 180, 60)
    assert attempt.first_wait == 60


@pytest.mark.parametrize("decision", ["deny", "allow", None])
def test_no_retry_or_fallback_once_approval_requested(monkeypatch, decision):
    session = SimpleNamespace(id="original")
    tf = SimpleNamespace(sessions=SimpleNamespace(create=lambda **kw: SimpleNamespace(data=session)))

    def interrupted(self):
        self.q.put(("ev", SimpleNamespace(type="tool.approval_required")))
        if decision:
            self.q.put(("ev", SimpleNamespace(type="user.tool_approval", approval=SimpleNamespace(status=decision))))
            self.q.put(("ev", SimpleNamespace(type="turn.update", state=SimpleNamespace(status="running"))))
        self.q.put(("exc", "HTTP 429"))

    monkeypatch.setattr(launcher.Attempt, "_reader", interrupted)
    run = launcher.new_run("case", "Audit claim case")
    try:
        launcher.run_with_fallback(run, tf, [(1, "primary"), (2, "backup")], str, sleep=pytest.fail)
        assert run["state"] == "failed" and run["session_id"] == "original"
        assert len(run["attempts"]) == 1
        assert "No automatic retry" in run["error"]
        assert not any("approved," in e["text"] for e in run["events"])
    finally:
        launcher.RUNS.pop(run["run_id"])


def test_runtime_only_adds_the_configured_azure_resource():
    from scripts.start_trueforge import allowed_hosts

    local = ["localhost", "127.0.0.1"]
    host = "demo-1.services.ai.azure.com"
    assert allowed_hosts(f"https://{host}/openai/v1") == local + [host]
    for endpoint in ("", f"http://{host}", f"https://{host}.example.org", "https://example.org"):
        assert allowed_hosts(endpoint) == local


def test_mcp_initialization_precedes_the_first_provider_connection():
    assert not any(map(launcher.starts_work, ["turn.created", "mcp.initialize", "turn.done"]))
    assert all(map(launcher.starts_work, ["tool.approval_required", "model.message.delta", "mcp.call"]))


@pytest.mark.parametrize("started,tokens,expected", [(False, 0, 2), (True, 0, 1), (False, 1, 1)])
def test_only_retry_initial_provider_timeout_once(monkeypatch, started, tokens, expected):
    def timeout(self):
        self.started = started
        self.tokens = [tokens, 0]
        return "error", "[Model Error] Cannot connect to API: Connect Timeout Error"

    monkeypatch.setattr(launcher.Attempt, "run", timeout)
    run = dict(started=time.time(), case_id="unit", run_id="id", instruction="Audit claim",
               attempts=[], notices=[], events=[], tokens_in=0, tokens_out=0)
    waits = []
    launcher.run_with_fallback(run, None, [(1, "first")], str, sleep=waits.append)
    assert run["state"] == "failed"
    assert len(run["attempts"]) == expected
    assert waits == [3] * (expected - 1)
