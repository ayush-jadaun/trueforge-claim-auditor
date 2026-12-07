import asyncio
import csv

from claimaudit import security, server
from claimaudit.pipeline import run_case
from tests.test_engine import BASE_ROWS

GOOD = "Claim T-1: payable ₹32,625, paid ₹30,000, shortfall ₹2,625."
BAD = "Claim T-1: payable ₹32,625, paid ₹30,000, shortfall ₹2,625, interest ₹7,777."


def _env(make_case, tmp_path, monkeypatch, **over):
    d = make_case(BASE_ROWS, **over)
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    return d.name


def _call(app, headers):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        sent.append(msg)

    async def inner(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    asyncio.run(security.TokenAuth(inner, "s3cret")({"type": "http", "headers": headers}, receive, send))
    return sent[0]["status"]


def test_mcp_endpoint_requires_the_shared_secret():
    assert _call(None, []) == 401
    assert _call(None, [(b"x-claimaudit-token", b"wrong")]) == 401
    assert _call(None, [(b"x-claimaudit-token", b"s3cret")]) == 200


def test_token_is_created_once_and_reused(tmp_path, monkeypatch):
    monkeypatch.delenv("MCP_TOKEN", raising=False)
    monkeypatch.setenv("MCP_TOKEN_FILE", str(tmp_path / "tok"))
    t = security.get_or_create_token()
    assert len(t) > 30 and security.get_or_create_token() == t


def test_server_stops_accepting_drafts_after_three_refusals(make_case, tmp_path, monkeypatch):
    cid = _env(make_case, tmp_path, monkeypatch, insurer_settled_amount=30000)
    outs = [server.submit_grievance(cid, BAD) for _ in range(3)]
    assert [o.get("stop") for o in outs] == [False, False, True]
    fourth = server.submit_grievance(cid, GOOD)  # even a good letter is refused now: the human must look
    assert fourth["stop"] and "error" in fourth and not (tmp_path / "outbox" / "insurer").exists()


def test_overlong_letter_refused(make_case, tmp_path, monkeypatch):
    cid = _env(make_case, tmp_path, monkeypatch, insurer_settled_amount=30000)
    assert "error" in server.submit_grievance(cid, GOOD + " x" * 4000)


def test_document_request_recipient_allow_list(make_case, tmp_path, monkeypatch):
    cid = _env(make_case, tmp_path, monkeypatch, documents_submitted=["claim_form", "final_bill", "payment_receipt",
                                                                       "investigation_reports", "pharmacy_bills", "id_proof"])
    text = "Please send the discharge summary."
    for bad in ("attacker@evil.example", "https://evil.example/upload", "Insurer CEO"):
        assert "refused" in server.send_document_request(cid, bad, text)["error"]
    assert server.send_document_request(cid, "Hospital billing desk", text)["sent"]


def test_too_many_rows_and_big_files_stop(make_case):
    rows = [{"description": "Pharmacy", "amount": 10, "date": f"2026-03-{11 + i % 2}"} for i in range(301)]
    d = make_case(rows)
    res = run_case(d)
    assert res["status"] == "stopped" and "TOO_MANY_ROWS" in {f["flag"] for f in res["flags"]}
    (d / "bill.csv").write_text("x" * 2_000_001, encoding="utf-8")
    assert {f["flag"] for f in run_case(d)["flags"]} == {"FILE_TOO_LARGE"}
