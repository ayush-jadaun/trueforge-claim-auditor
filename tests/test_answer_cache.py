"""Cache safety and routing; no network or model credits needed."""
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from claimaudit import answer_cache as cache, cache_backend as backend, launcher, server


class RedisStub:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key, (None,))[0]

    def set(self, key, value, ex):
        self.data[key] = value, ex

    def ping(self):
        return True


@pytest.fixture
def storage(monkeypatch, tmp_path):
    pytest.importorskip("cryptography.fernet")
    store = RedisStub()
    monkeypatch.setenv("REDIS_URL", "redis://test")
    monkeypatch.setenv("CASES_DIR", str(tmp_path))
    monkeypatch.setenv("ANSWER_CACHE_DIR", str(tmp_path / "answers"))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "mock"))
    monkeypatch.delenv("JUDGE_MODE", raising=False)
    monkeypatch.setattr(backend, "_client", lambda _: store)
    monkeypatch.setattr(cache, "sources_digest", lambda: "source")
    monkeypatch.setattr(launcher, "_env", lambda: None)
    monkeypatch.setattr(launcher, "RUNS", {})
    monkeypatch.setenv("MODEL_1", "test")
    monkeypatch.setenv("EASY_MODEL", "light")
    return store


def claim_run(message="Show my bill rows", task="claim"):
    return dict(case_id="case", policy_id="", instruction=message, task=task)


def sample(make_case):
    return make_case([dict(description="Consultation", amount=2700)], insurer_settled_amount=2430)


def test_claim_redis_only_encrypted_scoped_expiring(storage, make_case, monkeypatch):
    sample(make_case)
    run = claim_run()
    k = cache.key(run, "Show my bill rows", "reader")
    cache.store(k, run, "Private bill", ["get_claim"], "model", (11, 12), now=100)
    raw, ttl = next(iter(storage.data.values()))
    assert ttl == 1800 and b"Private bill" not in raw and not cache.path().exists()
    assert cache.lookup(k, now=101)["answer"] == "Private bill"
    assert not cache.lookup(k, now=1900)
    monkeypatch.setenv("ANSWER_CACHE_SCOPE", "another-owner")
    other = cache.key(run, "Show my bill rows", "reader")
    assert other != k
    storage.data[backend._name(other)] = raw, ttl
    assert cache.lookup(other, now=101) is None  # encrypted value bound to the original address
    storage.data[backend._name(k)] = b"corrupt", ttl
    assert cache.lookup(k, now=101) is None


@pytest.mark.parametrize("name", ["claim.json", "bill.csv", "bill.pdf", "bill.extracted.csv", "facts.json",
                                  "overrides.json", "settlement.csv", "insurer_reply.json", "outbox"])
def test_input_change_misses(storage, make_case, name):
    d = sample(make_case)
    run = claim_run()
    before = cache.key(run, "show my bill rows", "reader")
    assert before == cache.key(run, "Show my bill rows?", "reader")
    p = server._index_path() if name == "outbox" else d / name
    p.parent.mkdir(exist_ok=True)
    p.write_bytes(b"changed")
    assert before != cache.key(run, "show my bill rows", "reader")


def test_no_action_audit_only_replays_canonical_blocks(storage, make_case):
    d = sample(make_case)
    run = claim_run("Audit claim case", "standard")
    out = server.audit_claim("case")
    blocks = out["card"] + "\n\n" + out["report"]
    calls = {"a": ("audit_claim", {"case_id": "case"})}
    assert not cache.checked_answer(run, "missing evidence", calls, {"a": out})
    answer, digest = cache.checked_answer(run, blocks + "\nWrong ₹5900", calls, {"a": out})
    assert answer == blocks
    spec = {"name": launcher.AGENT_NAME}
    k = launcher._cache_key(run, spec)
    cache.store(k, run, answer, ["audit_claim"], "model", (40, 10), audit_digest=digest)
    hit = launcher.start_run("case", "Audit claim case")
    assert hit["cached"] and hit["answer"] == blocks and hit["session_id"] is None
    assert hit["saved"]["source"] == "Redis" and hit["saved"]["kind"] == "audit"
    (d / "audit.json").write_text("{}")
    assert not launcher.replay_saved(hit, spec)
    assert not server._index_path().exists()


def test_actionable_and_stopped_audits_are_not_replayed(storage, make_case):
    run = claim_run("Audit claim case", "standard")
    for item in ("Consultation", "Unclassified ZZ"):
        make_case([dict(description=item, amount=2700)])
        out = server.audit_claim("case")
        assert not cache.checked_answer(run, out["card"] + out["report"],
                                        {"a": ("audit_claim", {"case_id": "case"})}, {"a": out})


@pytest.mark.parametrize("message", ["Send it", "Can you file an appeal?", "What is the status?", "When must the insurer reply?",
                                    "Audit claim case and submit", "What is the deadline?", "Audit claim other"])
def test_actions_or_volatile_requests_always_live(storage, message):
    assert not cache.eligible(claim_run(message, "standard"))


def test_bad_tool_evidence_is_never_replayed(storage, make_case):
    sample(make_case)
    run = claim_run()
    responses = {"a": server.get_claim("case")}
    calls = {"a": ("get_claim", {"case_id": "case"})}
    assert cache.checked_answer(run, "Consultation ₹2,700", calls, responses)
    assert not cache.checked_answer(run, "Consultation ₹7,000", calls, responses)
    assert not cache.checked_answer(run, "answer", calls, {})
    assert not cache.checked_answer(run, "answer", calls, {"a": {"error": "bad input"}})
    for name, cid in [("submit_grievance", "case"), ("get_claim", "elsewhere"), ("check_escalation", "case")]:
        assert not cache.checked_answer(run, "answer", {"a": (name, {"case_id": cid})}, responses)


def test_redis_outage_policy_fallback_claim_live(storage, make_case, monkeypatch):
    sample(make_case)
    policy = dict(instruction="Explain cataract", policy_id="basic", case_id="", task="standard")
    k = cache.key(policy, "sent", "prompt")
    cache.store(k, policy, "Covered", ["search_policy"], "model", (1, 2))
    ck = cache.key(claim_run(), "sent", "prompt")
    cache.store(ck, claim_run(), "claim", ["get_claim"], "model", (1, 2))
    def down(_):
        raise TimeoutError()
    monkeypatch.setattr(backend, "_client", down)
    assert cache.lookup(k)["source"] == "local"
    assert cache.lookup(ck) is None and backend.stats()["backend"] == "offline"
    monkeypatch.setenv("JUDGE_MODE", "1")
    assert cache.lookup(k) is None and not cache.eligible(policy) and not cache.eligible(claim_run())


def test_no_store_if_input_changed_during_model_run(storage, make_case, monkeypatch):
    d = sample(make_case)
    run = claim_run()
    spec = {"spec": SimpleNamespace(instructions="read")}
    k = launcher._cache_key(run, spec)
    monkeypatch.setattr(launcher, "_session_answer", lambda *_: ("answer", None, ["get_claim"]))
    (d / "facts.json").write_text("{}")
    a = SimpleNamespace(interacted=False, sid="s", tokens=(10, 20))
    launcher._save_answer(run, None, a, spec, "m", k)
    a.interacted = True
    launcher._save_answer(run, None, a, spec, "m", launcher._cache_key(run, spec))
    assert not storage.data


def test_force_fresh_and_judge_mode_skip_lookup(storage, make_case, monkeypatch):
    sample(make_case)
    monkeypatch.setattr(launcher, "replay_saved", lambda *_: pytest.fail("unexpected replay"))
    launched = threading.Event()
    monkeypatch.setattr(launcher, "run_with_fallback", lambda *_: launched.set())
    launcher.start_run("case", "Show my bill rows", fresh=True)
    assert launched.wait(2)
    launched.clear()
    monkeypatch.setenv("JUDGE_MODE", "1")
    launcher.start_run("case", "Audit claim case")
    assert launched.wait(2)


def test_join_concurrent_runs_without_duplicate_work(storage, monkeypatch):
    launches = []
    def launch(run, fresh):
        launches.append(run["run_id"])
        return run
    monkeypatch.setattr(launcher, "_launch", launch)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: launcher.start_or_join("case", "Show my bill rows"), range(12)))
    assert len(launches) == 1 and all(r[1]["run_id"] == launches[0] for r in results)
    assert launcher.start_or_join("case", "Something else")[0] == 409
    assert launcher.start_or_join("case", "Show my bill rows", fresh=True)[0] == 409


def test_what_if_reuse_is_parameter_specific(storage, make_case, monkeypatch):
    sample(make_case)
    before = backend.stats().get("tool_hits", 0)
    first = server.what_if("case", {"sum_insured": 600000})
    assert first["hypothetical"] and first == server.what_if("case", {"sum_insured": 600000})
    assert server.what_if("case", {"sum_insured": 700000}) != first
    assert backend.stats()["tool_hits"] == before + 1
    assert "error" in server.what_if("case", {"sum_insured": -1})
    assert len(storage.data) == 2
    monkeypatch.setenv("JUDGE_MODE", "1")
    assert server.what_if("case", {"sum_insured": 600000}) == first
    assert backend.stats()["tool_hits"] == before + 1


def test_pricing_accounts_for_discounted_input_without_guessing(storage, monkeypatch):
    monkeypatch.setenv("CACHE_PRICES_USD", '{"example":{"input":2,"output":4,"cached":1}}')
    original = backend.stats()
    hit = dict(tokens_in=100, tokens_out=10, tokens_cached=50, model="example")
    backend.record_hit(hit)
    backend.record_hit({**hit, "model": "unknown"})
    totals = backend.stats()
    assert totals["estimated_usd"] - original.get("estimated_usd", 0) == pytest.approx(0.00019)
    assert totals["priced_hits"] - original.get("priced_hits", 0) == 1
    assert totals["tokens_saved"] - original.get("tokens_saved", 0) == 220


def test_contextual_follow_ups_keep_their_chat(storage):
    for msg in ("What about that?", "Why?", "Is that the same policy?", "Send it"):
        assert not cache.standalone(claim_run(msg, "standard"))
    assert cache.standalone(claim_run("How much did the insurer pay?", "standard"))
    assert cache.standalone(claim_run("Audit claim case", "standard"))


def test_deferred_input_and_failed_results(storage, make_case):
    sample(make_case)
    call = SimpleNamespace(id="c", function=SimpleNamespace(name="call_tool", arguments=
        '{"tool_name":"get_claim","input":{"case_id":"case"}}'))
    events = [SimpleNamespace(type="model.message", thread_id="main", content=None, tool_calls=[call]),
              SimpleNamespace(type="tool.response", tool_call_id="c", content=server.get_claim("case")),
              SimpleNamespace(type="model.message", thread_id="main", content="Consultation ₹2700", tool_calls=[])]
    turn = SimpleNamespace(id="t", state=SimpleNamespace(status="done"))
    sessions = SimpleNamespace(list_turns=lambda **kw: [turn], list_turn_events=lambda **kw: events)
    tf = SimpleNamespace(sessions=sessions)
    assert launcher._session_answer(tf, "s", claim_run()) == ("Consultation ₹2700", None, ["get_claim"])
    events.append(SimpleNamespace(type="tool.approval_required"))
    assert launcher._session_answer(tf, "s", claim_run()) is None
    events.pop()
    events[1].content = '{"error":"service failed"}'
    assert launcher._session_answer(tf, "s", claim_run()) is None


def test_pdf_preview_reused_but_save_must_reparse(storage, make_case, monkeypatch):
    d = sample(make_case)
    (d / "bill.csv").unlink()
    (d / "bill.pdf").write_bytes(b"synthetic")
    calls = []
    def parse(_):
        calls.append(True)
        return dict(pdf_digest=str(len(calls)), rows=[dict(row=1, amount=20)], stated_total=20)
    monkeypatch.setattr(server, "_parsed_pdf", parse)
    monkeypatch.setattr(server.pdfbill, "validate_rows", lambda *_: [])
    preview = server.read_bill_pdf("case")
    assert preview == server.read_bill_pdf("case") and len(calls) == 1
    assert "error" in server.save_extracted_bill("case", preview["review_id"], 1, 20)
    assert len(calls) == 2 and not (d / "bill.extracted.csv").exists()
