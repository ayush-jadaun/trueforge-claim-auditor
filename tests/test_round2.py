"""Round 2 (plan section 8): deny-with-reason, trust a record-keeping tool for N minutes, never send twice, the batch
row format, the portfolio headline and endpoint, the escalation picker and the fan-out measurement (fake client)."""
import json
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from claimaudit import portfolio, server, webapi
from claimaudit.card import check_openui, pick_message, render_escalation_picker
from tests.test_review_fixes import C02, C02_CLAIM
from tests.test_webapi import api  # noqa: F401  (fixture)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import measure_fanout  # noqa: E402
import setup_agent  # noqa: E402

IDS = {"turn_id": "t1", "thread_id": "main", "tool_call_id": "tc1"}


# ------------------------------------------------------------------ 3a / 3b approvals
def _add_bill_approval(api):
    ev = api.tf.sessions.events[("s1", "t1")]
    ev.append(NS(type="model.message", id="e3", tool_calls=[NS(id="tc2", function=NS(name="save_extracted_bill",
                                                                                     arguments=json.dumps({"case_id": "sample-normal"})),
                                                               tool_info=None)]))
    ev.append(NS(type="tool.approval_required", id="e4", thread_id="main", created_at="2026-12-13T10:02:00Z",
                 tool_calls=[NS(id="tc2", source_event_id="e3")]))
    return {**IDS, "tool_call_id": "tc2"}


def test_deny_reason_reaches_trueforge_unchanged(api):
    reason = "Use exactly this text: Dear insurer, please pay ₹6,750 for claim CLM-1. \"Thanks\""
    code, r = api.call("/api/sessions/s1/approval", {**IDS, "allow": False, "reason": reason})
    assert code == 200 and r["allow"] is False
    (ev,) = api.tf.sessions.sent[-1][2]
    assert ev.approval.status == "deny" and ev.approval.reason == reason and ev.tool_call_id == "tc1"


def test_trust_minutes_sends_policy_then_allow(api, monkeypatch):
    monkeypatch.setenv("MCP_CONNECTOR_NAME", "claim-auditor-tools")
    ids = _add_bill_approval(api)
    before = datetime.now(timezone.utc)
    code, r = api.call("/api/sessions/s1/approval", {**ids, "allow": True, "trust_minutes": 10})
    assert code == 200 and r["tool_name"] == "save_extracted_bill" and r["trusted_until"].endswith("Z")
    (pol,), (allow,) = api.tf.sessions.sent[-2][2], api.tf.sessions.sent[-1][2]
    assert pol.type == "user.tool_approval_policy" and len(pol.policies) == 1
    item = pol.policies[0]
    assert (item.server_name, item.name, item.policy.type) == ("claim-auditor-tools", "save_extracted_bill", "allow_session")
    until = datetime.fromisoformat(item.policy.expire_at.replace("Z", "+00:00"))
    assert timedelta(minutes=9) < until - before <= timedelta(minutes=10, seconds=5) and item.policy.expire_at == r["trusted_until"]
    assert allow.type == "user.tool_approval" and allow.approval.status == "allow" and allow.tool_call_id == "tc2"


def test_sending_tools_can_never_be_trusted(api):
    ids = _add_bill_approval(api)
    n = len(api.tf.sessions.sent)
    code, r = api.call("/api/sessions/s1/approval", {**IDS, "allow": True, "trust_minutes": 10})  # tc1 = submit_grievance
    assert code == 400 and "one by one" in r["error"]
    for bad in (0, 31, True, "10", 2.5, -1):
        assert api.call("/api/sessions/s1/approval", {**ids, "allow": True, "trust_minutes": bad})[0] == 400, bad
    assert api.call("/api/sessions/s1/approval", {**ids, "allow": False, "trust_minutes": 5})[0] == 400
    assert len(api.tf.sessions.sent) == n  # nothing reached TrueForge
    code, inbox = api.call("/api/approvals")
    trust = {a["tool_call_id"]: a["trustable"] for a in inbox}
    assert trust == {"tc1": False, "tc2": True, "tcA": False}


def test_policy_failure_still_approves_once(api):
    ids = _add_bill_approval(api)
    real = api.tf.sessions.create_turn_events

    def flaky(session_id, turn_id, events):
        if events[0].type == "user.tool_approval_policy":
            raise type("ApiError", (Exception,), {"status_code": 400})("unknown event type")
        return real(session_id, turn_id, events)
    api.tf.sessions.create_turn_events = flaky
    code, r = api.call("/api/sessions/s1/approval", {**ids, "allow": True, "trust_minutes": 5})
    assert code == 200 and r["trusted_until"] is None and "TrueForge" in r["trust_error"]
    assert api.tf.sessions.sent[-1][2][0].approval.status == "allow"


# ------------------------------------------------------------------ 3b: even a blanket approval can't double-send
@pytest.fixture
def one_case(make_case, tmp_path, monkeypatch):
    def _mk(**over):
        d = make_case(C02, **{**C02_CLAIM, **over})
        monkeypatch.setenv("CASES_DIR", str(d.parent))
        monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
        return d.name, tmp_path / "outbox"
    return _mk


def test_grievance_twice_sends_once(one_case):
    cid, box = one_case()
    text = "Claim T-1: payable ₹44,100, paid ₹40,000, shortfall ₹4,100."
    first, again = server.submit_grievance(cid, text), server.submit_grievance(cid, text)
    assert first["submitted"] and again["already_sent"] and again["reference"] == first["reference"]
    assert len(list((box / "insurer").glob("*.json"))) == 1


def test_document_request_twice_sends_once(one_case):
    cid, box = one_case(documents_submitted=["claim_form", "final_bill", "payment_receipt", "investigation_reports",
                                             "pharmacy_bills", "id_proof"])
    text = "Please send the discharge summary."
    first = server.send_document_request(cid, "Hospital billing desk", text)
    again = server.send_document_request(cid, "Hospital billing desk", text + " Thank you.")
    assert first["sent"] and again["already_sent"] and again["reference"] == first["reference"]
    assert len(list((box / "email").glob("*.json"))) == 1


def test_escalation_filing_twice_files_once(one_case):
    cid, box = one_case()
    ref = f"GRV-{cid}-{(date.today() - timedelta(days=20)).strftime('%Y%m%d')}120000000000"
    (box / "insurer").mkdir(parents=True)
    (box / "insurer" / f"{ref}.json").write_text(json.dumps({"reference": ref, "case_id": cid, "text": "g"}), encoding="utf-8")
    text = "Complaint: the insurer has not replied; ₹4,100 is in dispute."
    first, again = server.file_bima_bharosa_complaint(cid, text), server.file_bima_bharosa_complaint(cid, text)
    assert first["filed"] and again["already_sent"] and again["reference"] == first["reference"]
    assert len(list((box / "bima_bharosa").glob("*.json"))) == 1


# ------------------------------------------------------------------ 4a / 4b batch row, headline, portfolio
@pytest.fixture
def inbox(make_case, tmp_path, monkeypatch):
    root = tmp_path / "inbox"
    root.mkdir()
    for name, over in (("a-under", {}), ("b-ok", {"insurer_settled_amount": 44100}), ("c-stop", {"bill_total_stated": 1}),
                       ("d-docs", {"documents_submitted": ["claim_form"]}), ("e-under", {})):
        d = make_case(C02, **{**C02_CLAIM, **over})
        shutil.move(str(d), str(root / name))
    monkeypatch.setenv("CASES_DIR", str(root))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    return root


def test_audit_row_matches_the_fixed_schema(inbox):
    out = server.audit_row("a-under")
    assert portfolio.schema_errors(out["row"]) == [] and (inbox / "a-under" / "audit.json").exists()
    assert out["row"] == {**out["row"], "case_id": "a-under", "status": "ok", "recommended_action": "grievance", "payable": 44100.0,
                          "insurer_paid": 40000.0, "shortfall": 4100.0}
    stop = server.audit_row("c-stop")["row"]
    assert portfolio.schema_errors(stop) == [] and stop["payable"] is None and stop["shortfall"] is None and stop["flags"]
    assert "error" in server.audit_row("../x")
    assert portfolio.schema_errors({**stop, "payable": "44100"}) == ["payable: wrong type"]
    assert portfolio.schema_errors({**stop, "extra": 1}) == ["unexpected extra"]
    tools = {t.name: t for t in server.mcp._tool_manager.list_tools()}
    assert tools["audit_row"].annotations.read_only_hint is True


def test_batch_summary_headline_from_the_engine(inbox):
    # underpaid follows the plain.py verdict (the missing-documents claim is counted under "needs documents"); the
    # card's "Recoverable shortfall" KPI keeps its old meaning (every shortfall, documents or not)
    out = server.batch_summary(["a-under", "b-ok", "c-stop", "d-docs", "e-under"])
    c = out["counts"]
    assert c == {"claims": 5, "underpaid_count": 2, "owed_total": 8200.0, "need_documents": 1, "stopped": 1}
    assert out["headline"] == "5 claims · ₹8,200 underpaid in total · 1 needs documents · 1 stopped"
    assert out["total_recoverable"] == 12300.0 and out["headline"] in out["card"] and check_openui(out["card"]) == []


def test_portfolio_endpoint(api):
    code, p = api.call("/api/portfolio")
    assert code == 200 and set(p) >= {"claims", "audited", "underpaid_count", "owed_total", "need_documents", "stopped", "rows", "headline"}
    rows = {r["case_id"]: r for r in p["rows"]}
    assert set(rows) == {"sample-normal", "sample-settlement-pdf"}  # the estimate is not a claim
    assert rows["sample-settlement-pdf"] == {"case_id": "sample-settlement-pdf", "verdict": "underpaid", "owed": 6750.0,
                                             "next_step": "Ask the insurer for the ₹6,750"}
    assert p["owed_total"] == round(sum(r["owed"] or 0 for r in p["rows"] if r["verdict"] == "underpaid"), 2)
    assert p["claims"] == 2 and p["audited"] == 1 and p["headline"].startswith("2 claims · ")
    assert not (api.cases / "sample-normal" / "audit.json").exists()  # a GET never writes


def test_fanout_endpoint(api, monkeypatch, tmp_path):
    monkeypatch.setattr(webapi, "FANOUT", tmp_path / "fanout.json")
    assert api.call("/api/fanout")[0] == 404
    (tmp_path / "fanout.json").write_text(json.dumps({"speedup": 2.5}), encoding="utf-8")
    assert api.call("/api/fanout") == (200, {"speedup": 2.5})


def test_batch_specs_and_no_response_format():
    seq = setup_agent.manifest("x/y", "c", batch=True, sub_agents=False)
    fan = setup_agent.manifest("x/y", "c", batch=True)
    assert seq.config.dynamic_sub_agents.enabled is False and fan.config.dynamic_sub_agents is None
    assert seq.mcp_servers[0].disable_tools == fan.mcp_servers[0].disable_tools == setup_agent.GATED
    for spec in (seq, fan, setup_agent.manifest("x/y", "c"), setup_agent.watcher_manifest("x/y", "c")):
        assert spec.response_format is None  # never on the main agent; sub-agents can't take one on 0.188
    assert "audit_row" in fan.instructions and "create_sub_agent" in fan.instructions


# ------------------------------------------------------------------ 4d escalation picker
def test_picker_card_and_messages():
    due = [{"case_id": "a", "reference": "GRV-a-1", "amount_in_dispute": 4100.0, "route": "Insurance Ombudsman", "deadline": "2027-06-01"},
           {"case_id": "b", "reference": "GRV-b-1", "amount_in_dispute": None, "route": "IRDAI Bima Bharosa", "deadline": None}]
    card = render_escalation_picker(due, "2026-12-13")
    assert check_openui(card) == [] and "₹4,100.00" in card
    for msg in ("Escalate only: a, b", "Escalate only: a", "Escalate only: b", "Escalate none"):
        assert f'@ToAssistant("{msg}")' in card
    assert pick_message([]) == "Escalate none"
    for d in ([], due[:1]):
        assert check_openui(render_escalation_picker(d, "2026-12-13")) == []
    assert "Escalate all" not in render_escalation_picker(due[:1], "2026-12-13")


def test_escalation_picker_tool_lists_due_cases(inbox):
    box = inbox.parent / "outbox" / "insurer"
    box.mkdir(parents=True)
    for cid, days in (("a-under", 20), ("e-under", 40), ("b-ok", 3)):
        ref = f"GRV-{cid}-{(date.today() - timedelta(days=days)).strftime('%Y%m%d')}120000000000"
        (box / f"{ref}.json").write_text(json.dumps({"reference": ref, "case_id": cid, "text": "g"}), encoding="utf-8")
    out = server.escalation_picker()
    assert [d["case_id"] for d in out["due"]] == ["a-under", "e-under"]
    assert out["due"][0]["route"] == "IRDAI Bima Bharosa" and out["due"][1]["route"] == "Insurance Ombudsman"
    assert all(d["amount_in_dispute"] == 4100.0 for d in out["due"])
    assert check_openui(out["card"]) == [] and '@ToAssistant("Escalate only: a-under, e-under")' in out["card"]
    tools = {t.name: t for t in server.mcp._tool_manager.list_tools()}
    assert tools["escalation_picker"].annotations.read_only_hint is True
    assert "escalation_picker" in setup_agent.WATCHER_TOOLS
    text = setup_agent.watcher_manifest("x/y", "c").instructions
    assert "escalation_picker" in text and "Escalate only:" in text


# ------------------------------------------------------------------ 4c measure_fanout (fake client, no model calls)
class FakeTF:
    def __init__(self):
        self.created, self.cancelled, self.sessions = [], [], self
        self.n = 0

    def create(self, agent, metadata):
        self.n += 1
        self.created.append((agent["spec"], metadata))
        return NS(data=NS(id=f"s{self.n}"))

    def update(self, session_id, title):
        pass

    def cancel(self, session_id):
        self.cancelled.append(session_id)

    def create_turn_stream(self, session_id, input):
        fan = self.created[-1][0].config.dynamic_sub_agents is None
        self.text = input[0]["content"][0]["text"]
        metrics = NS(total_input_tokens=9000 if fan else 7000, total_output_tokens=800)
        events = [NS(type="turn.created", turn_id="t1"), NS(type="turn.update", state=NS(status="running", metrics=None)),
                  NS(type="turn.done", state=NS(status=NS(value="done"), metrics=metrics))]

        class Ctx:
            def __enter__(s):
                return iter(events)

            def __exit__(s, *a):
                return False
        return Ctx()

    def list_turn_events(self, session_id, turn_id, order="asc"):
        fan = self.created[-1][0].config.dynamic_sub_agents is None
        threads = ["main", "sub1", "sub2", "main"] if fan else ["main"] * 5
        return iter(NS(type="model.message", thread_id=t) for t in threads)


def test_measure_fanout_with_fake_client(tmp_path):
    tf = FakeTF()
    ticks = iter([0, 60, 100, 120])  # sequential 60 s, fan-out 20 s
    r = measure_fanout.measure(tf, ["a", "b"], "x/y", "c", runs=1, clock=lambda: next(ticks), log=lambda *_: None)
    assert r["sequential"]["seconds"] == 60 and r["fanout"]["seconds"] == 20 and r["speedup"] == 3.0 and r["valid"]
    assert (r["sequential"]["turns"], r["sequential"]["sub_agents"], r["fanout"]["turns"], r["fanout"]["sub_agents"]) == (5, 0, 4, 2)
    assert r["fanout"]["tokens_in"] == 9000 and not tf.cancelled
    seq_spec, fan_spec = tf.created[0][0], tf.created[1][0]
    assert seq_spec.config.dynamic_sub_agents.enabled is False and fan_spec.config.dynamic_sub_agents is None
    assert set(seq_spec.mcp_servers[0].disable_tools) == set(setup_agent.GATED)  # the batch agent can never send
    out, md = tmp_path / "fanout.json", tmp_path / "results.md"
    md.write_text(f"# R\n\nbefore\n\n{measure_fanout.START}\nold\n{measure_fanout.END}\n\nafter\n", encoding="utf-8")
    measure_fanout.write(r, out, md)
    text = md.read_text(encoding="utf-8")
    assert json.loads(out.read_text(encoding="utf-8"))["speedup"] == 3.0
    assert "old" not in text and "before" in text and "after" in text and "Speed-up: **3.0x**" in text
    assert "| Sequential (sub-agents off) | 60 | 5 | 0 | 7000 | 800 |" in text
    measure_fanout.write(r, out, md)
    assert md.read_text(encoding="utf-8").count(measure_fanout.START) == 1


def test_measure_fanout_cancels_a_paused_turn():
    tf = FakeTF()
    tf.create_turn_stream = lambda session_id, input: _ctx([NS(type="turn.created", turn_id="t1"),
                                                            NS(type="tool.response_required", tool_calls=[])])
    r = measure_fanout.measure_once(tf, setup_agent.manifest("x/y", "c", batch=True), "Audit only these claims: a, b", "fanout",
                                    clock=iter([0, 5]).__next__)
    assert r["status"] == "paused" and tf.cancelled == ["s1"]


def _ctx(events):
    class Ctx:
        def __enter__(self):
            return iter(events)

        def __exit__(self, *a):
            return False
    return Ctx()


def test_measure_fanout_validates_cases(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert measure_fanout.parse_cases("a, b", tmp_path) == ["a", "b"]
    for bad in ("a", "a,zz", "a,../b", "a,a"):
        with pytest.raises(SystemExit):
            measure_fanout.parse_cases(bad, tmp_path)
    assert "one by one" in measure_fanout.instruction("sequential", ["a", "b"])
