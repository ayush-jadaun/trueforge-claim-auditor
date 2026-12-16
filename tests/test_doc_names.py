"""Letters name documents in plain words: a raw field name such as pharmacy_bills is refused before approval."""
from claimaudit import textcheck

RES = {"status": "ok", "recommended_action": "document_request", "missing_documents": ["pharmacy_bills", "id_proof"],
       "summary": {}, "lines": [], "flags": []}
CLAIM = {"claim_id": "c1", "documents_submitted": ["claim_form"]}


def test_raw_document_keys_are_refused():
    chk = textcheck.check_text("Please send the pharmacy_bills and id_proof for claim c1.", RES, "document_request", CLAIM, None)
    assert not chk["ok"]
    assert "write 'pharmacy bills', not 'pharmacy_bills'" in chk["missing"]
    assert "write 'id proof', not 'id_proof'" in chk["missing"]


def test_plain_names_pass():
    chk = textcheck.check_text("Please send the pharmacy bills and ID proof for claim c1.", RES, "document_request", CLAIM, None)
    assert chk["ok"], chk


def test_chat_explanations_may_quote_field_names():
    chk = textcheck.check_text("Missing: pharmacy_bills.", {"chat_values": []}, "explanation", CLAIM, None)
    assert not any("not 'pharmacy_bills'" in m for m in chk["missing"])
