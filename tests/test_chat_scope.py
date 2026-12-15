"""A chat stays inside its own claim or policy, and a saved policy answer is replayed only while nothing changed."""
import time

import pytest

from claimaudit import answer_cache, launcher, routing
from scripts.setup_agent import GATED, manifest, watcher_manifest


def _tools(spec):
    return [tool for server in spec.mcp_servers for tool in server.enable_tools]


def test_policy_chat_can_only_read_the_policy():
    spec = routing.policy_spec("grok", "connector")
    assert _tools(spec) == ["explain", "search_policy", "room_limits", "get_policy", "scan_policy"]
    assert not set(_tools(spec)) & set(GATED)
    assert not any(tool.startswith(("get_claim", "audit", "submit", "send", "file_", "save_", "set_", "mark_")) for tool in _tools(spec))
    assert "needs its own chat" in spec.instructions


def test_claim_chat_is_told_to_stay_on_its_claim():
    text = launcher.with_case_context("sample-normal", "Tell me about this")
    assert "only about claim sample-normal" in text and "different case_id" in text
    # the page hides everything from this marker on, so the scope text must come after it
    assert text.index("[Selected claim in the app:") < text.index("only about claim")


@pytest.mark.parametrize("spec", [manifest("m", "c"), manifest("m", "c", batch=True), watcher_manifest("m", "c"),
                                  routing.policy_spec("m", "c"),
                                  routing.simple_spec("m", "c", "chat", {"instruction": "hello"})])
def test_no_agent_keeps_memory_between_chats(spec):
    assert spec.config.memory.enabled is False


def test_policy_runs_use_the_policy_agent(monkeypatch):
    monkeypatch.setenv("MODEL_1", "grok")
    monkeypatch.delenv("EASY_MODEL", raising=False)
    seen = {}

    def fake(run, tf, chain, choose):
        seen["spec"] = choose(chain[0][1])

    monkeypatch.setattr(launcher, "run_with_fallback", fake)
    monkeypatch.setattr(launcher, "replay_saved", lambda *_: False)
    run = launcher.start_run("", "Is cataract covered?", "basic")
    try:
        for _ in range(50):
            if seen:
                break
            time.sleep(0.02)
        assert _tools(seen["spec"]["spec"]) == routing.POLICY_TOOLS
    finally:
        launcher.RUNS.pop(run["run_id"])


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("ANSWER_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(answer_cache, "sources_digest", lambda: "v1")
    return answer_cache


RUN = {"instruction": "Is cataract covered?", "policy_id": "basic", "case_id": "", "task": "standard"}


def test_saved_answer_is_reused_for_the_same_question_only(cache):
    key = cache.key(RUN, "sent", "instructions")
    cache.store(key, RUN, "Yes, up to the sub-limit (BASIC §7.1).", ["search_policy"], "grok", (30000, 200))
    assert cache.lookup(key)["answer"].startswith("Yes")
    # the same question in other words-case-punctuation is the same question
    assert cache.key({**RUN, "instruction": "  is CATARACT covered  "}, "sent", "instructions") == key
    assert cache.key({**RUN, "instruction": "Is hernia covered?"}, "sent", "instructions") != key
    assert cache.key({**RUN, "policy_id": "plus"}, "sent", "instructions") != key
    assert cache.key(RUN, "sent", "new instructions") != key


def test_a_changed_policy_file_misses(cache, monkeypatch):
    key = cache.key(RUN, "sent", "instructions")
    cache.store(key, RUN, "answer", ["get_policy"], "grok", (1, 1))
    monkeypatch.setattr(answer_cache, "sources_digest", lambda: "v2")
    assert cache.lookup(cache.key(RUN, "sent", "instructions")) is None


def test_sources_digest_follows_the_policy_files(tmp_path, monkeypatch):
    (tmp_path / "policies").mkdir()
    (tmp_path / "claimaudit").mkdir()
    (tmp_path / "policies" / "basic.yaml").write_text("copay: 10", encoding="utf-8")
    monkeypatch.setattr(answer_cache, "ROOT", tmp_path)
    before = answer_cache.sources_digest()
    assert answer_cache.sources_digest() == before
    (tmp_path / "policies" / "basic.yaml").write_text("copay: 20", encoding="utf-8")
    assert answer_cache.sources_digest() != before


def test_only_grounded_uninterrupted_policy_answers_are_saved(cache):
    assert cache.storable("answer", ["search_policy"], False)
    assert not cache.storable("answer", [], False)  # the model answered without looking at the policy
    assert not cache.storable("answer", ["search_policy"], True)  # the run stopped for a person
    assert not cache.storable("  ", ["search_policy"], False)
    assert cache.eligible(RUN)
    assert not cache.eligible({**RUN, "case_id": "sample-normal"})  # a claim chat is never replayed
    assert not cache.eligible({**RUN, "policy_id": ""})
    assert not cache.eligible({**RUN, "task": "arithmetic"})


def test_old_answers_expire(cache):
    key = cache.key(RUN, "sent", "instructions")
    cache.store(key, RUN, "answer", ["get_policy"], "grok", (1, 1), now=1000.0)
    assert cache.lookup(key, now=1000.0 + answer_cache.MAX_AGE_SECONDS - 1)
    assert cache.lookup(key, now=1000.0 + answer_cache.MAX_AGE_SECONDS + 1) is None


def test_replay_finishes_the_run_without_a_session(cache, monkeypatch):
    monkeypatch.setenv("MODEL_1", "grok")
    monkeypatch.delenv("EASY_MODEL", raising=False)
    spec = {"spec": routing.policy_spec("grok", "connector")}
    run = launcher.new_run("", "Is cataract covered?", "basic")
    run["task"] = "standard"
    try:
        assert launcher.replay_saved(run, spec) is False
        key = cache.key(run, launcher.sent_text(run), routing.POLICY_INSTRUCTIONS)
        cache.store(key, run, "Covered after 24 months (BASIC §3).\nResult: information only | Action: none", ["search_policy"], "grok", (30370, 210))
        assert launcher.replay_saved(run, spec) is True
        assert run["state"] == "done" and run["cached"] is True and run["session_id"] is None
        assert run["answer"].startswith("Covered") and run["result_line"].startswith("Result:")
        assert run["tokens_in"] == 0 and run["saved"]["tokens_in"] == 30370
    finally:
        launcher.RUNS.pop(run["run_id"])
