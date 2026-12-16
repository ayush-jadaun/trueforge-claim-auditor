"""A claim uploaded from the app becomes the same cases/<id>/ folder a person would make by hand."""
import base64
import http.client
import json
import shutil
import socket
from pathlib import Path

import pytest

from claimaudit import launcher, server, webapi

CASES = Path(__file__).parent.parent / "cases"


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def sample(*names) -> list[dict]:
    return [{"name": n, "data": b64((CASES / "sample-normal" / n).read_bytes())} for n in names]


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("CASES_DIR", str(tmp_path))
    return tmp_path


def test_upload_makes_a_claim_the_audit_can_run(root):
    shutil.copytree(CASES / "sample-normal", root / "by-hand", ignore=shutil.ignore_patterns("audit.json"))
    code, out = webapi.upload_case({"case_id": "JUDGE-1", "files": sample("claim.json", "bill.csv")})
    assert (code, out) == (201, {"case_id": "JUDGE-1", "files": ["bill.csv", "claim.json"]})
    assert sorted(p.name for p in (root / "JUDGE-1").iterdir()) == ["bill.csv", "claim.json"]
    assert (root / "JUDGE-1" / "bill.csv").read_bytes() == (CASES / "sample-normal" / "bill.csv").read_bytes()
    assert {"case_id": "JUDGE-1", "bill": "csv", "audited": False} in server.list_cases()
    uploaded, by_hand = server.audit_claim("JUDGE-1"), server.audit_claim("by-hand")
    assert uploaded["status"] == "ok"
    assert (uploaded["payable"], uploaded["shortfall"]) == (by_hand["payable"], by_hand["shortfall"])
    assert not [p for p in root.iterdir() if p.name.startswith(".upload-")]


def test_upload_never_replaces_or_adds_to_a_claim(root):
    assert webapi.upload_case({"case_id": "Judge-1", "files": sample("claim.json")})[0] == 201
    for name in ("Judge-1", "judge-1"):  # the same folder on Windows and macOS
        code, out = webapi.upload_case({"case_id": name, "files": sample("bill.csv")})
        assert code == 409 and "already exists" in out["error"]
    assert [p.name for p in (root / "Judge-1").iterdir()] == ["claim.json"]
    assert [p.name for p in root.iterdir()] == ["Judge-1"]


@pytest.mark.parametrize("name", ["audit.json", "expected.json", "overrides.json", "facts.json", "bill.extracted.csv",
                                  "../claim.json", "sub/claim.json", "claim.json.exe", "", None, 7])
def test_upload_takes_only_the_rubric_input_files(root, name):
    code, out = webapi.upload_case({"case_id": "x", "files": [{"name": name, "data": b64(b"{}")}]})
    assert code == 400 and "only these files" in out["error"]
    assert not list(root.iterdir())


@pytest.mark.parametrize("body,code", [
    ({"case_id": "../x", "files": [{"name": "claim.json", "data": ""}]}, 400),
    ({"case_id": "a" * 65, "files": [{"name": "claim.json", "data": ""}]}, 400),
    ({"case_id": ["x"], "files": [{"name": "claim.json", "data": ""}]}, 400),
    ({"case_id": "x"}, 400),
    ({"case_id": "x", "files": []}, 400),
    ({"case_id": "x", "files": "claim.json"}, 400),
    ({"case_id": "x", "files": [{"name": "claim.json", "data": "not base64!"}]}, 400),
    ({"case_id": "x", "files": [{"name": "claim.json"}]}, 400),
    ({"case_id": "x", "files": [{"name": "claim.json", "data": ""}, {"name": "CLAIM.JSON", "data": ""}]}, 400),
    ({"case_id": "x", "files": [{"name": "claim.json", "data": ""}], "overwrite": True}, 400),
])
def test_upload_refuses_a_bad_request_and_writes_nothing(root, body, code):
    assert webapi.upload_case(body)[0] == code
    assert not list(root.iterdir())


def test_upload_stores_names_in_lower_case(root):
    files = [{"name": "Claim.JSON", "data": b64(b"{}")}, {"name": "BILL.csv", "data": b64(b"row\n")}]
    assert webapi.upload_case({"case_id": "x", "files": files})[1]["files"] == ["bill.csv", "claim.json"]
    assert sorted(p.name for p in (root / "x").iterdir()) == ["bill.csv", "claim.json"]


def test_oversized_file_is_stored_for_the_audit_to_flag(root, monkeypatch):
    big = b"row,date,category,description,qty,rate,amount\n" + b"x" * 2_000_001
    files = sample("claim.json") + [{"name": "bill.csv", "data": b64(big)}]
    assert webapi.upload_case({"case_id": "big", "files": files})[0] == 201
    stopped = server.audit_claim("big")
    assert stopped["payable"] is None and any("FILE_TOO_LARGE" in str(f) for f in stopped["flags"])
    monkeypatch.setattr(webapi, "MAX_UPLOAD_BYTES", 1000)
    code, out = webapi.upload_case({"case_id": "huge", "files": files})
    assert code == 413 and "at most 1,000" in out["error"]
    assert not (root / "huge").exists()


@pytest.fixture
def api(root, monkeypatch):
    """The real launcher handler on a free loopback port."""
    monkeypatch.delenv("CLAIMAUDIT_CONTAINER", raising=False)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    httpd = launcher.serve(port)

    def post(path, body, origin="http://localhost:4173", raw=None):
        payload = raw if raw is not None else json.dumps(body).encode()
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        try:
            c.request("POST", path, payload, {"Content-Type": "application/json", "Origin": origin})
            r = c.getresponse()
            return r.status, json.loads(r.read() or b"null")
        finally:
            c.close()

    yield post
    httpd.shutdown()
    httpd.server_close()


def test_launcher_takes_an_upload_larger_than_an_ordinary_request(root, api):
    pdf = b"%PDF-1.4\n" + b"0" * 60_000  # well over the 32 kB limit of every other request
    files = sample("claim.json") + [{"name": "bill.pdf", "data": b64(pdf)}]
    assert api("/api/cases", {"case_id": "pdf-claim", "files": files}) == (201, {"case_id": "pdf-claim", "files": ["bill.pdf", "claim.json"]})
    assert (root / "pdf-claim" / "bill.pdf").read_bytes() == pdf
    assert api("/api/verify", {"case_id": "pdf-claim", "text": "x" * 60_000})[0] == 413  # the larger limit is for uploads only


def test_launcher_refuses_an_upload_from_another_site(root, api):
    status, out = api("/api/cases", {"case_id": "x", "files": sample("claim.json")}, origin="https://evil.example")
    assert status == 403 and out == {"error": "origin not allowed"}
    assert not list(root.iterdir())
