from claimaudit import plain


def test_own_documents_are_not_sent_to_the_hospital():
    fixes = {p["label"]: p["fix"] for p in plain._problems({"missing_documents": ["id_proof", "payment_receipt"]})}
    assert fixes["Missing document: id proof"].startswith("This is your own document") or any(
        "own document" in f for l, f in fixes.items() if "id" in l)
    assert any("hospital" in f for l, f in fixes.items() if "receipt" in l)


def test_paid_within_a_rupee_is_not_called_exact():
    text = plain._summary({}, "paid_correctly", [], {"allows": 60660, "paid": 60659.5})
    assert "exactly" not in text and "within ₹1" in text
    assert "exactly" in plain._summary({}, "paid_correctly", [], {"allows": 100, "paid": 100})
