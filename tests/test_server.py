import json

import pytest

from claimaudit import server
from tests.test_engine import BASE_ROWS


@pytest.fixture
def env(make_case, tmp_path, monkeypatch):
    def _mk(**over):
        d = make_case(BASE_ROWS, **over)
        monkeypatch.setenv("CASES_DIR", str(d.parent))
        monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
        return d.name
    return _mk


def test_path_traversal_rejected(env):
    env()
    for bad in ("../etc", "..", "a/b", ""):
        assert "error" in server.audit_claim(bad)


def test_audit_returns_report_and_writes_json(env):
    cid = env(insurer_settled_amount=30000)
    out = server.audit_claim(cid)
    assert out["recommended_action"] == "grievance" and out["shortfall"] == 2625.0
    assert "Insurer underpaid" in out["report"]


def test_submit_grievance_writes_outbox(env, tmp_path):
    cid = env(insurer_settled_amount=30000)
    letter = "Claim T-1: payable ₹32,625.00, you paid ₹30,000.00, please pay the shortfall of ₹2,625.00."
    out = server.submit_grievance(cid, letter)
    assert out["reference"].startswith("GRV-")
    saved = json.loads(next((tmp_path / "outbox" / "insurer").glob("*.json")).read_text(encoding="utf-8"))
    assert saved["shortfall"] == 2625.0 and saved["text"] == letter


def test_submit_grievance_refused_when_not_recommended(env):
    assert "error" in server.submit_grievance(env(insurer_settled_amount=32625), "x")  # no shortfall
    assert "error" in server.submit_grievance(env(bill_total_stated=1), "x")  # stopped


def test_document_request(env, tmp_path):
    cid = env(documents_submitted=["claim_form"])
    assert "error" not in server.send_document_request(cid, "Demo City Hospital billing desk",
                                                     "Please send the discharge summary, final bill, payment receipt, investigation "
                                                     "reports, pharmacy bills and ID proof.")
    assert list((tmp_path / "outbox" / "email").glob("*.json"))
    assert "error" in server.send_document_request(env(), "x", "y")  # nothing missing


def test_check_documents(env):
    out = server.check_documents(env(documents_submitted=["claim_form"]))
    assert "discharge_summary" in out["missing"]


def test_gated_tools_annotated_destructive():
    tools = {t.name: t for t in server.mcp._tool_manager.list_tools()}
    for name in ("save_extracted_bill", "set_row_category", "submit_grievance", "send_document_request"):
        assert tools[name].annotations.destructive_hint is True
    assert tools["audit_claim"].annotations.read_only_hint is True
