"""Judge 4: documents written as people write them ("Discharge Summary", "Claim Form") count as submitted."""
from claimaudit.loader import doc_id
from claimaudit.pipeline import run_case

ROWS = [{"description": "Pharmacy", "amount": 3000}]
HUMAN = ["Claim Form", "Discharge Summary", "Final Bill", "Payment Receipt", "Investigation Reports", "Pharmacy Bills", "ID Proof"]


def test_document_names_normalise_to_policy_ids():
    assert [doc_id(x) for x in HUMAN] == ["claim_form", "discharge_summary", "final_bill", "payment_receipt",
                                          "investigation_reports", "pharmacy_bills", "id_proof"]
    assert doc_id(" discharge-summary ") == "discharge_summary" and doc_id("Lab reports") == "investigation_reports"
    assert doc_id("KYC") == "id_proof" and doc_id("Hospital bill") == "final_bill"
    assert doc_id("Something else") == "something_else"  # unknown names are kept, never mapped to a real document


def test_variant_names_do_not_trigger_a_document_request(make_case):
    res = run_case(make_case(ROWS, policy_id="plus", room_days=0, insurer_settled_amount=2000, documents_submitted=HUMAN))
    assert res["missing_documents"] == [] and res["recommended_action"] == "grievance"


def test_a_really_missing_document_is_still_requested(make_case):
    res = run_case(make_case(ROWS, policy_id="plus", room_days=0, insurer_settled_amount=2000, documents_submitted=HUMAN[:-1]))
    assert res["missing_documents"] == ["id_proof"] and res["recommended_action"] == "document_request"
