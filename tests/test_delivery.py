"""Demo delivery: off by default, signed like ACS expects, always to DEMO_INBOX only, never breaks a filing."""
import base64
import hashlib
import hmac
import json

from claimaudit import delivery, mailtools
from tests.test_email import GOOD, box  # noqa: F401 (fixture)

KEY = base64.b64encode(b"k" * 32).decode()
CONN = f"endpoint=https://demo.india.communication.azure.com/;accesskey={KEY}"


def _on(monkeypatch):
    monkeypatch.setenv("ACS_CONNECTION_STRING", CONN)
    monkeypatch.setenv("ACS_SENDER", "DoNotReply@example.azurecomm.net")
    monkeypatch.setenv("DEMO_INBOX", "demo@example.com")


class _Resp:
    status = 202
    headers = {"operation-location": "https://x/emails/operations/op-1?api-version=2023-03-31"}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_off_when_unset(monkeypatch):
    for k in ("ACS_CONNECTION_STRING", "ACS_SENDER", "DEMO_INBOX"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(delivery.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("sent")))
    assert delivery.deliver("mail", "s", "t", "Hospital billing desk") is None


def test_signed_request_and_body_go_only_to_the_demo_inbox(monkeypatch):
    _on(monkeypatch)
    seen = []
    monkeypatch.setattr(delivery.urllib.request, "urlopen", lambda req, timeout: seen.append(req) or _Resp())
    delivery.deliver("mail", "Room rent", "Write to someone@hospital.example please", "Claims team, DemoCare").join(5)
    req = seen[0]
    assert req.full_url == "https://demo.india.communication.azure.com/emails:send?api-version=2023-03-31"
    body = json.loads(req.data)
    assert body["recipients"] == {"to": [{"address": "demo@example.com"}]}
    assert body["senderAddress"] == "DoNotReply@example.azurecomm.net"
    assert body["content"]["subject"] == "[BimaAudit demo -> Claims team, DemoCare] Room rent"
    h = {k.lower(): v for k, v in req.header_items()}
    assert h["x-ms-content-sha256"] == base64.b64encode(hashlib.sha256(req.data).digest()).decode()
    to_sign = f"POST\n/emails:send?api-version=2023-03-31\n{h['x-ms-date']};demo.india.communication.azure.com;{h['x-ms-content-sha256']}"
    sig = base64.b64encode(hmac.new(base64.b64decode(KEY), to_sign.encode(), hashlib.sha256).digest()).decode()
    assert h["authorization"] == f"HMAC-SHA256 SignedHeaders=x-ms-date;host;x-ms-content-sha256&Signature={sig}"


def test_a_real_send_queues_one_copy_after_the_outbox_write(box, monkeypatch):  # noqa: F811
    _on(monkeypatch)
    seen = []
    monkeypatch.setattr(delivery.urllib.request, "urlopen", lambda req, timeout: seen.append(json.loads(req.data)) or _Resp())
    threads = []
    real = delivery.deliver
    monkeypatch.setattr(delivery, "deliver", lambda *a: threads.append(real(*a)) or threads[-1])
    out = mailtools.send_email("sample-settlement-pdf", "hospital", "Query on bill, claim SAMPLE-SETTLEMENT-PDF", GOOD)
    assert out["sent"] is True and len(list((box / "mail").glob("*.json"))) == 1
    threads[0].join(5)
    assert seen[0]["recipients"]["to"] == [{"address": "demo@example.com"}]
    assert "Hospital billing desk" in seen[0]["content"]["subject"]


def test_a_failing_delivery_never_breaks_the_filing(box, monkeypatch):  # noqa: F811
    _on(monkeypatch)
    monkeypatch.setattr(delivery.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(TimeoutError("slow")))
    monkeypatch.setattr(delivery.threading, "Thread", lambda **k: (_ for _ in ()).throw(RuntimeError("no threads")))
    out = mailtools.send_email("sample-settlement-pdf", "hospital", "Query on bill, claim SAMPLE-SETTLEMENT-PDF", GOOD)
    assert out["sent"] is True and len(list((box / "mail").glob("*.json"))) == 1
    delivery._send(delivery._config(), "s", "t")  # the network error is logged, not raised


def test_evidence_files_ride_along_as_attachments(monkeypatch, tmp_path):
    _on(monkeypatch)
    (tmp_path / "audit.json").write_text('{"status": "ok"}', encoding="utf-8")
    (tmp_path / "bill.csv").write_text("row,amount\n1,100\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("not evidence", encoding="utf-8")
    big = tmp_path / "bill.pdf"
    big.write_bytes(b"x" * (delivery.MAX_ATTACH + 1))
    seen = []
    monkeypatch.setattr(delivery.urllib.request, "urlopen", lambda req, timeout: seen.append(json.loads(req.data)) or _Resp())
    files = [tmp_path / n for n in ("audit.json", "bill.csv", "notes.txt", "bill.pdf", "missing.json")]
    delivery.deliver("grievance", "s", "t", "insurer", files).join(5)
    att = seen[0]["attachments"]
    assert [a["name"] for a in att] == ["audit.json", "bill.csv"]
    assert base64.b64decode(att[0]["contentInBase64"]) == b'{"status": "ok"}'
    assert att[1]["contentType"] == "text/csv"
    assert "Evidence attached: audit.json, bill.csv" in seen[0]["content"]["plainText"]
