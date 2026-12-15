"""Local orchestration contracts, no provider or external action."""
import ast
import json
import time
from pathlib import Path

import pytest

from claimaudit import launcher, webapi
from scripts.setup_agent import CORE_TOOLS, GATED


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
