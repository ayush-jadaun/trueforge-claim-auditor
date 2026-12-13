"""Launcher endpoints for the web/ app (claimaudit/webapi.py) through the real Handler, with a fake TrueForge client."""
import json
import shutil
import threading
import urllib.error
import urllib.request
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from claimaudit import launcher, webapi
from claimaudit.pipeline import run_case
from claimaudit.report import write_audit_json

ROOT = Path(__file__).resolve().parent.parent


class FakeSessions:
    def __init__(self):
        args = json.dumps({"tool_name": "submit_grievance", "arguments": {"case_id": "sample-normal", "text": "Dear insurer, ₹4,200"}})
        direct = json.dumps({"case_id": "sample-normal", "text": "complaint"})
        self.sessions = [
            NS(id="s1", title="Audit sample-normal · try 1", created_at="2026-12-13T10:00:00Z", metadata={"case_id": "sample-normal"},
               last_turn_details=NS(id="t1", state=NS(status="paused")), source=None, agent=NS(name="claim-auditor")),
            NS(id="s2", title="Watcher", created_at="2026-12-13T09:00:00Z", metadata={},
               last_turn_details=NS(id="t9", state=NS(status="paused")), source=NS(type="schedule", id="sc2", run_id="r1"), agent=None),
            NS(id="s3", title="Done", created_at="2026-12-12T09:00:00Z", metadata={},
               last_turn_details=NS(id="t5", state=NS(status="done")), source=None, agent=None),
        ]
        self.turns = {"s1": [NS(id="t0", state=NS(status="done")), NS(id="t1", state=NS(status="paused"))],
                      "s2": [NS(id="t9", state=NS(status="paused"))], "s3": [NS(id="t5", state=NS(status="done"))]}
        tc = lambda i, name, a, info=None: NS(id=i, function=NS(name=name, arguments=a), tool_info=info)  # noqa: E731
        self.events = {
            ("s1", "t1"): [NS(type="model.message", id="e1", tool_calls=[tc("tc1", "call_tool", args)]),
                           NS(type="tool.approval_required", id="e2", thread_id="main", created_at="2026-12-13T10:01:00Z",
                              tool_calls=[NS(id="tc1", source_event_id="e1")])],
            ("s2", "t9"): [NS(type="model.message", id="e5", tool_calls=[tc("tcA", "x", direct, NS(name="file_ombudsman_complaint")),
                                                                          tc("tcB", "file_bima_bharosa_complaint", direct)]),
                           NS(type="tool.approval_required", id="e6", thread_id="main", created_at="2026-12-13T09:05:00Z",
                              tool_calls=[NS(id="tcA", source_event_id="e5"), NS(id="tcB", source_event_id="e5")]),
                           NS(type="user.tool_approval", id="e7", thread_id="main", tool_call_id="tcB")],
        }
        self.sent, self.turns_created = [], []

    def list(self, limit=25):
        return iter(self.sessions)

    def list_turns(self, session_id, limit=25):
        if session_id not in self.turns:
            raise type("ApiError", (Exception,), {"status_code": 404})("session not found")
        return iter(self.turns[session_id])

    def list_turn_events(self, session_id, turn_id, order="asc"):
        return iter(self.events.get((session_id, turn_id), []))

    def create_turn_events(self, session_id, turn_id, events):
        self.sent.append((session_id, turn_id, events))
        return NS(data=[])

    def create_turn(self, session_id, input):
        self.turns_created.append((session_id, input))
        return NS(data=NS(id="t2", state=NS(status="running")))


class FakeSchedules:
    def __init__(self):
        self.items = [NS(id="sc1", name="claim-inbox-watcher", agent_name="claim-auditor-batch",
                         manifest=NS(cron="0 * * * *", timezone="Asia/Kolkata", task="Audit all new claims", status=NS(value="paused"))),
                      NS(id="sc2", name="claim-escalation-watcher", agent_name="claim-escalation-watcher",
                         manifest=NS(cron="0 9 * * *", timezone="Asia/Kolkata", task="Check open grievances", status=NS(value="active")))]
        self.runs = {"sc2": [NS(id="r0", status=NS(value="triggered"), scheduled_for="2026-12-12T03:30:00Z", triggered_at=None,
                                session_id="s0", reason=None, created_at="2026-12-12T03:30:00Z"),
                             NS(id="r1", status=NS(value="triggered"), scheduled_for="2026-12-13T03:30:00Z", triggered_at=None,
                                session_id="s2", reason=None, created_at="2026-12-13T03:30:00Z")]}
        self.created = []

    def list(self, limit=25):
        return iter(self.items)

    def list_runs(self, schedule_id, limit=25):
        return iter(self.runs.get(schedule_id, []))

    def create_run(self, schedule_id):
        self.created.append(schedule_id)
        return NS(data=NS(id="r2", status=NS(value="scheduled"), scheduled_for="now", triggered_at=None, session_id=None,
                          reason=None, created_at="2026-12-13T11:00:00Z"))


@pytest.fixture
def api(tmp_path, monkeypatch):
    cases, outbox = tmp_path / "cases", tmp_path / "outbox"
    for name in ("sample-settlement-pdf", "sample-normal", "sample-estimate"):
        shutil.copytree(ROOT / "cases" / name, cases / name, ignore=shutil.ignore_patterns("audit.json", "insurer_reply.json"))
    write_audit_json(cases / "sample-settlement-pdf", run_case(cases / "sample-settlement-pdf"))
    monkeypatch.setenv("CASES_DIR", str(cases))
    monkeypatch.setenv("OUTBOX_DIR", str(outbox))
    tf = NS(sessions=FakeSessions(), schedules=FakeSchedules())
    monkeypatch.setattr(webapi, "tf_client", lambda: tf)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), launcher.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(path, body=None, origin="http://localhost:3000", ctype="application/json", raw=None, host=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        headers = {"Content-Type": ctype, **({"Origin": origin} if origin else {})} if data is not None else {}
        if host:
            headers["Host"] = host
        req = urllib.request.Request(base + path, data=data, headers=headers, method="POST" if data is not None else "GET")
        try:
            r = urllib.request.urlopen(req, timeout=10)
            code, ct, payload = r.status, r.headers.get("Content-Type"), r.read()
        except urllib.error.HTTPError as e:
            code, ct, payload = e.code, e.headers.get("Content-Type"), e.read()
        return code, (json.loads(payload) if ct and "json" in ct else payload)

    yield NS(call=call, tf=tf, cases=cases, outbox=outbox)
    httpd.shutdown()


def _grievance(outbox: Path, case_id: str, days_ago: int) -> str:
    ref = f"GRV-{case_id}-{(date.today() - timedelta(days=days_ago)).strftime('%Y%m%d')}120000000000"
    (outbox / "insurer").mkdir(parents=True, exist_ok=True)
    (outbox / "insurer" / f"{ref}.json").write_text(json.dumps({"reference": ref, "case_id": case_id, "text": "g"}), encoding="utf-8")
    return ref


def test_result_has_plain(api):
    code, r = api.call("/api/result/sample-settlement-pdf")
    assert code == 200 and r["plain"]["headline"] == "The insurer underpaid you by ₹6,750." and r["audit"]["status"] == "ok"
    code, r = api.call("/api/result/sample-normal")
    assert code == 200 and r["audit"] is None and r["plain"] is None
    code, r = api.call("/api/result/sample-estimate")
    assert r["plain"]["verdict"] == "estimate"


def test_claims_and_overview(api):
    _grievance(api.outbox, "sample-settlement-pdf", 20)
    code, rows = api.call("/api/claims")
    assert code == 200 and [r["case_id"] for r in rows] == ["sample-estimate", "sample-normal", "sample-settlement-pdf"]
    s = rows[2]
    assert s["verdict"] == "underpaid" and s["owed"] == 6750.0 and s["stage"] == "with_insurer" and s["status_label"] == "Escalation due"
    assert s["grievance"]["reference"].startswith("GRV-sample-settlement-pdf-") and s["policy_name"] == "Synthetic Shield Basic"
    assert rows[1]["stage"] == "new" and rows[1]["verdict"] is None and rows[1]["owed"] is None
    run = launcher.new_run("sample-normal", "Audit claim sample-normal")
    run["state"] = "waiting_approval"
    try:
        rows = api.call("/api/claims")[1]
        assert rows[1]["stage"] == "waiting_for_you" and rows[1]["status_label"] == "Waiting for your approval"
    finally:
        launcher.RUNS.pop(run["run_id"], None)
    code, o = api.call("/api/overview")
    assert code == 200 and o["claims_total"] == 3 and o["underpaid_count"] == 1 and o["owed_total"] == 6750.0
    assert o["open_grievances"] == 1 and o["next_deadline"]["case_id"] == "sample-settlement-pdf" and o["next_deadline"]["days_left"] >= 0


def test_grievances_endpoint_matches_tool(api):
    _grievance(api.outbox, "sample-settlement-pdf", 40)
    code, g = api.call("/api/grievances")
    from claimaudit import server
    tool = server.list_open_grievances()
    assert code == 200 and g["items"] == tool["items"] and g["items"][0]["status"] == "ombudsman" and g["items"][0]["due"]


def test_insurer_reply(api):
    code, r = api.call("/api/cases/sample-settlement-pdf/insurer-reply", {"decision": "rejected"})
    assert code == 409  # no grievance yet
    ref = _grievance(api.outbox, "sample-settlement-pdf", 20)
    code, r = api.call("/api/cases/sample-settlement-pdf/insurer-reply", {"decision": "rejected", "days_ago": 20})
    assert code == 200 and r["ok"] and r["reply"]["grievance_reference"] == ref and r["escalation"]["status"] == "ombudsman"
    saved = json.loads((api.cases / "sample-settlement-pdf" / "insurer_reply.json").read_text(encoding="utf-8"))
    assert saved == r["reply"]
    code, r = api.call("/api/cases/sample-settlement-pdf/insurer-reply", {"decision": "partial", "paid": 6750,
                                                                           "reply_date": date.today().isoformat()})
    assert code == 200 and r["escalation"]["status"] == "resolved"
    for body in ({"decision": "maybe"}, {"decision": "none", "reply_date": "2026-01-01"}, {"decision": "rejected", "reply_date": "13/12/2026"},
                 {"decision": "rejected", "reply_date": "2026-02-30"}, {"decision": "partial", "paid": -1}, {"decision": "partial", "paid": "5"},
                 {"decision": "none", "days_ago": "3"}, {"decision": "none", "days_ago": 99999}, {"decision": "none", "path": "../x"}):
        assert api.call("/api/cases/sample-settlement-pdf/insurer-reply", body)[0] == 400, body
    assert api.call("/api/cases/nope/insurer-reply", {"decision": "none"})[0] == 404
    assert api.call("/api/cases/..%2F..%2Fx/insurer-reply", {"decision": "none"})[0] == 404
    assert not (api.cases.parent / "insurer_reply.json").exists()


def test_verify(api):
    code, r = api.call("/api/verify", {"case_id": "sample-settlement-pdf", "kind": "grievance",
                                       "text": "Claim SAMPLE-SETTLEMENT-PDF: payable ₹44,100, paid ₹37,350, shortfall ₹6,750."})
    assert code == 200 and r["ok"] and r["figures_total"] == 3 and r["figures_ok"] == 3
    code, r = api.call("/api/verify", {"case_id": "sample-settlement-pdf", "kind": "grievance", "text": "Pay me ₹99,999 and ₹6,750."})
    assert code == 200 and not r["ok"] and r["figures_total"] == 2 and r["figures_ok"] == 1
    assert api.call("/api/verify", {"case_id": "x", "kind": "grievance", "text": "a"})[0] == 404
    assert api.call("/api/verify", {"case_id": "sample-normal", "kind": "poem", "text": "a"})[0] == 400
    assert api.call("/api/verify", {"case_id": "sample-normal", "kind": "grievance", "text": ""})[0] == 400


def test_policy_and_pdf_are_traversal_safe(api):
    code, p = api.call("/api/policy/basic")
    assert code == 200 and p["name"] == "Synthetic Shield Basic" and p["wording_pdf"] == "/api/policy/basic/pdf"
    assert any(c["section"] == "BASIC" and c["number"] == "4.1" for c in p["clauses"]) and p["regulator_check"] == []
    code, p = api.call("/api/policy/trap")
    assert code == 200 and p["wording_pdf"] is None and len(p["regulator_check"]) == 3
    code, pdf = api.call("/api/policy/basic/pdf")
    assert code == 200 and pdf[:4] == b"%PDF"
    for bad in ("/api/policy/..%2Fbasic", "/api/policy/../basic/pdf", "/api/policy/BASIC", "/api/policy/categories",
                "/api/policy/trap/pdf", "/api/policy/..%5C..%5Csecret/pdf", "/api/policy/basic.pdf/pdf"):
        assert api.call(bad)[0] == 404, bad


def test_origin_body_and_content_type_checks(api):
    for o in ("http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:4173", "http://127.0.0.1:4173"):
        assert api.call("/api/verify", {"case_id": "x", "kind": "grievance", "text": "a"}, origin=o)[0] == 404
    assert api.call("/api/verify", {"case_id": "x"}, origin="http://evil.example")[0] == 403
    assert api.call("/api/verify", {"case_id": "x"}, origin="http://localhost:5173")[0] == 403  # the app now runs on 3000
    assert api.call("/api/sessions/s1/approval", {"allow": True}, origin="http://localhost:5174")[0] == 403
    assert api.call("/api/verify", {"case_id": "x"}, ctype="text/plain")[0] == 415
    assert api.call("/api/verify", raw=b"{not json")[0] == 400
    assert api.call("/api/verify", raw=b"[1, 2]")[0] == 400
    assert api.call("/api/verify", raw=json.dumps({"text": "x" * 40_000}).encode())[0] == 413


def test_sessions_pending_and_approvals_inbox(api):
    code, ss = api.call("/api/sessions?limit=20")
    assert code == 200 and [s["id"] for s in ss] == ["s1", "s2", "s3"] and ss[0]["status"] == "paused"
    assert ss[0]["metadata"] == {"case_id": "sample-normal"} and ss[1]["source"]["run_id"] == "r1"
    code, p = api.call("/api/sessions/s1/pending")
    assert code == 200 and p == [{"kind": "approval", "turn_id": "t1", "thread_id": "main", "tool_call_id": "tc1", "tool_name": "submit_grievance",
                                  "arguments": {"case_id": "sample-normal", "text": "Dear insurer, ₹4,200"},
                                  "created_at": "2026-12-13T10:01:00Z"}]
    code, p = api.call("/api/sessions/s2/pending")
    assert [(x["tool_call_id"], x["tool_name"]) for x in p] == [("tcA", "file_ombudsman_complaint")]  # tcB already answered
    assert api.call("/api/sessions/bad.id/pending")[0] == 400
    assert api.call("/api/sessions/missing/pending")[0] == 404
    code, inbox = api.call("/api/approvals")
    assert code == 200 and [(a["session_id"], a["kind_label"], a["case_id"]) for a in inbox] == [
        ("s1", "Grievance to insurer", "sample-normal"), ("s2", "Ombudsman complaint", "sample-normal")]
    assert inbox[1]["from_schedule"] and inbox[1]["schedule_run_id"] == "r1"


def test_approval_allow_and_deny_with_reason(api):
    ids = {"turn_id": "t1", "thread_id": "main", "tool_call_id": "tc1"}
    code, r = api.call("/api/sessions/s1/approval", {**ids, "allow": True})
    assert code == 200 and r["ok"] and r["tool_name"] == "submit_grievance"
    sid, tid, events = api.tf.sessions.sent[-1]
    assert (sid, tid) == ("s1", "t1") and events[0].tool_call_id == "tc1" and events[0].approval.status == "allow"
    code, r = api.call("/api/sessions/s1/approval", {**ids, "allow": False, "reason": " make it shorter\nplease "})
    assert code == 200 and api.tf.sessions.sent[-1][2][0].approval.status == "deny"
    assert api.tf.sessions.sent[-1][2][0].approval.reason == "make it shorter\nplease"
    n = len(api.tf.sessions.sent)
    assert api.call("/api/sessions/s2/approval", {"turn_id": "t9", "thread_id": "main", "tool_call_id": "tcB", "allow": True})[0] == 409
    for body in ({**ids}, {**ids, "allow": "yes"}, {**ids, "allow": True, "tool_call_id": "a b"}, {**ids, "allow": False, "reason": "x" * 3000},
                 {"allow": True}):
        assert api.call("/api/sessions/s1/approval", body)[0] == 400, body
    assert api.call("/api/sessions/s%2F1/approval", {**ids, "allow": True})[0] == 400
    assert len(api.tf.sessions.sent) == n


def _add_question(tf, answered=False):
    """Session s4: the agent asked which case (ask_user_question, the shape seen on a live TrueForge 0.188)."""
    q = json.dumps({"question": "Which claim case would you like me to audit?", "options": ["c18-letter-agrees", "c26-letter-pdf"]})
    tf.sessions.sessions = [s for s in tf.sessions.sessions if s.id != "s4"]
    tf.sessions.sessions.append(NS(id="s4", title="Audit · try 1", created_at="2026-12-13T11:00:00Z", metadata={},
                                   last_turn_details=NS(id="t4", state=NS(status="paused")), source=None, agent=None))
    tf.sessions.turns["s4"] = [NS(id="t4", state=NS(status="paused"))]
    evs = [NS(type="model.message", id="q1", content="I see several cases. Which one is yours?",
              tool_calls=[NS(id="call_q", function=NS(name="ask_user_question", arguments=q),
                             tool_info=NS(name="ask_user_question", type="truefoundry-system"))]),
           NS(type="tool.response_required", id="q2", thread_id="main", created_at="2026-12-13T11:01:00Z",
              tool_calls=[NS(id="call_q", source_event_id="q1")])]
    if answered:
        evs.append(NS(type="user.tool_response", id="q3", thread_id="main", tool_call_id="call_q", content="c26-letter-pdf"))
    tf.sessions.events[("s4", "t4")] = evs


def test_question_pending_and_inbox(api):
    _add_question(api.tf)
    code, p = api.call("/api/sessions/s4/pending")
    assert code == 200 and p == [{"kind": "question", "turn_id": "t4", "thread_id": "main", "tool_call_id": "call_q",
                                  "tool_name": "ask_user_question",
                                  "arguments": {"question": "Which claim case would you like me to audit?",
                                                "options": ["c18-letter-agrees", "c26-letter-pdf"]},
                                  "created_at": "2026-12-13T11:01:00Z", "question": "Which claim case would you like me to audit?",
                                  "options": ["c18-letter-agrees", "c26-letter-pdf"], "multi": False}]
    assert all(x["kind"] == "approval" for x in api.call("/api/sessions/s2/pending")[1])
    code, inbox = api.call("/api/approvals")
    q = [a for a in inbox if a["session_id"] == "s4"]
    assert code == 200 and len(inbox) == 3 and q[0]["kind_label"] == "Question" and q[0]["trustable"] is False and q[0]["case_id"] is None


def test_question_fields_shapes():
    f = webapi.question_fields
    assert f({"question": "Q?", "options": ["a", " b ", ""]}) == {"question": "Q?", "options": ["a", "b"], "multi": False}
    assert f({"questions": [{"question": "Q?", "options": [{"label": "A"}, {"value": "B"}], "multi_select": True}]}) == {
        "question": "Q?", "options": ["A", "B"], "multi": True}
    assert f({}) == {"question": "", "options": [], "multi": False} and f(None)["options"] == []


def test_answer(api):
    _add_question(api.tf)
    ids = {"turn_id": "t4", "thread_id": "main", "tool_call_id": "call_q"}
    code, r = api.call("/api/sessions/s4/answer", {**ids, "content": "  c26-letter-pdf "})
    assert code == 200 and r == {"ok": True, "tool_call_id": "call_q", "content": "c26-letter-pdf"}
    sid, tid, events = api.tf.sessions.sent[-1]
    assert (sid, tid) == ("s4", "t4") and events[0].type == "user.tool_response"
    assert (events[0].thread_id, events[0].tool_call_id, events[0].content) == ("main", "call_q", "c26-letter-pdf")
    n = len(api.tf.sessions.sent)
    for body in ({**ids}, {**ids, "content": ""}, {**ids, "content": "   "}, {**ids, "content": "x" * 1001}, {**ids, "content": 5},
                 {**ids, "content": "a", "tool_call_id": "a b"}, {**ids, "content": "a", "turn_id": None}, {"content": "a"}):
        assert api.call("/api/sessions/s4/answer", body)[0] == 400, body
    assert api.call("/api/sessions/s%2F4/answer", {**ids, "content": "a"})[0] == 400
    assert api.call("/api/sessions/s4/answer", {**ids, "content": "a"}, origin="http://evil.example")[0] == 403
    # an approval is not a question, and a question is not an approval
    assert api.call("/api/sessions/s1/answer", {"turn_id": "t1", "thread_id": "main", "tool_call_id": "tc1", "content": "yes"})[0] == 409
    assert api.call("/api/sessions/s4/approval", {**ids, "allow": True})[0] == 409
    assert api.call("/api/sessions/s4/answer", {**ids, "thread_id": "other", "content": "a"})[0] == 409
    assert len(api.tf.sessions.sent) == n
    _add_question(api.tf, answered=True)
    assert api.call("/api/sessions/s4/pending")[1] == []
    assert api.call("/api/sessions/s4/answer", {**ids, "content": "a"})[0] == 409
    assert len(api.tf.sessions.sent) == n


def test_messages(api):
    code, r = api.call("/api/sessions/s1/messages", {"text": "  Explain the   biggest deduction "})
    assert code == 200 and r["turn_id"] == "t2" and r["status"] == "running"
    sid, inp = api.tf.sessions.turns_created[-1]
    assert sid == "s1" and inp[0]["content"][0]["text"] == "Explain the biggest deduction"
    assert api.call("/api/sessions/s1/messages", {"text": "x" * 301})[0] == 400
    assert api.call("/api/sessions/s1/messages", {"text": "  "})[0] == 400


def test_schedules(api):
    code, s = api.call("/api/schedules")
    assert code == 200 and [(x["name"], x["status"], x["cron"]) for x in s] == [("claim-inbox-watcher", "paused", "0 * * * *"),
                                                                                ("claim-escalation-watcher", "active", "0 9 * * *")]
    assert s[0]["last_run"] is None and s[1]["last_run"]["id"] == "r1" and s[1]["agent"] == "claim-escalation-watcher"
    code, runs = api.call("/api/schedules/claim-escalation-watcher/runs")
    assert code == 200 and [r["id"] for r in runs] == ["r1", "r0"]
    code, r = api.call("/api/schedules/claim-escalation-watcher/run", {})
    assert code == 200 and r["run"]["id"] == "r2" and api.tf.schedules.created == ["sc2"]
    assert api.call("/api/schedules/nope/run", {})[0] == 404
    assert api.call("/api/schedules/Bad_Name/run", {})[0] == 400
    assert api.tf.schedules.created == ["sc2"]


def test_trueforge_down_is_502(api, monkeypatch):
    def boom():
        raise ConnectionError("Cannot connect")
    tf = NS(sessions=NS(list=lambda limit=25: boom()), schedules=NS(list=lambda limit=25: boom()))
    monkeypatch.setattr(webapi, "tf_client", lambda: tf)
    for path in ("/api/sessions", "/api/schedules", "/api/approvals"):
        code, r = api.call(path)
        assert code == 502 and "TrueForge" in r["error"]


def test_dns_rebinding_host_is_refused(api):
    """A page on evil.example re-pointed at 127.0.0.1 still sends its own Host: refused, GET and POST."""
    assert api.call("/api/health", host="evil.example")[0] == 403
    assert api.call("/api/claims", host="evil.example:8765")[0] == 403
    assert api.call("/api/verify", {"case_id": "x"}, host="evil.example")[0] == 403
    for ok in ("localhost:3000", "127.0.0.1:8765", "localhost", "[::1]:8765"):
        assert api.call("/api/health", host=ok)[0] == 200, ok
