import os
import time

from claimaudit import server
from claimaudit.card import check_openui
from tests.test_review_fixes import C02, C02_CLAIM


def _mk(tmp_path, monkeypatch, make_case):
    root = tmp_path / "inbox"
    root.mkdir()
    import shutil
    for name, over in (("a-under", {}), ("b-ok", {"insurer_settled_amount": 44100}), ("c-stop", {"bill_total_stated": 1})):
        d = make_case(C02, **{**C02_CLAIM, **over})
        shutil.move(str(d), str(root / name))
    monkeypatch.setenv("CASES_DIR", str(root))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    return root


def test_audited_flag_tracks_inputs(tmp_path, monkeypatch, make_case):
    root = _mk(tmp_path, monkeypatch, make_case)
    assert {c["case_id"]: c["audited"] for c in server.list_cases()} == {"a-under": False, "b-ok": False, "c-stop": False}
    server.audit_claim("a-under")
    assert {c["case_id"]: c["audited"] for c in server.list_cases()}["a-under"] is True
    time.sleep(0.05)
    os.utime(root / "a-under" / "claim.json")  # claim edited after the audit -> needs a new audit
    assert {c["case_id"]: c["audited"] for c in server.list_cases()}["a-under"] is False


def test_batch_summary_rows_and_card(tmp_path, monkeypatch, make_case):
    _mk(tmp_path, monkeypatch, make_case)
    out = server.batch_summary(["a-under", "b-ok", "c-stop"])
    rows = {r["case_id"]: r for r in out["rows"]}
    assert rows["a-under"]["shortfall"] == 4100.0 and rows["a-under"]["action"] == "grievance"
    assert rows["b-ok"]["action"] == "none"
    assert rows["c-stop"]["status"] == "stopped" and rows["c-stop"]["shortfall"] is None
    assert out["total_recoverable"] == 4100.0
    assert check_openui(out["card"]) == [] and "₹4,100.00" in out["card"] and "needs review" in out["card"]
    assert "error" in server.batch_summary(["../x"])["rows"][0]


def test_batch_card_says_pdf_needs_extraction(tmp_path, monkeypatch, make_case):
    from claimaudit import pdfbill
    root = _mk(tmp_path, monkeypatch, make_case)
    d = root / "a-under"
    pdfbill.make_bill_pdf(d / "bill.csv", d / "bill.pdf", with_category=False)
    (d / "bill.csv").unlink()
    out = server.batch_summary(["a-under"])
    assert 'Tag("PDF bill to extract"' in out["card"] and "extract the PDF bill" in out["card"]
