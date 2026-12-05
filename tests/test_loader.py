from claimaudit.categories import categorise
from claimaudit.loader import load_case, parse_money, parse_date


def test_parse_money_indian_format():
    assert parse_money("₹1,20,000.50") == 120000.5
    assert parse_money(" 500 ") == 500.0
    assert parse_money("") is None
    assert parse_money("abc") is None


def test_parse_date_formats():
    assert str(parse_date("2026-03-10")) == "2026-03-10"
    assert str(parse_date("10/03/2026")) == "2026-03-10"
    assert str(parse_date("10-03-2026")) == "2026-03-10"
    assert parse_date("31/02/2026") is None


def test_categorise_longest_keyword_and_messy_case():
    assert categorise("  ICU   Nursing Charges ", None) == "nursing"
    assert categorise("ICU bed", None) == "icu_rent"
    assert categorise("Syringe 5ml", None) == "consumables"


def test_categorise_explicit_wins_and_unknown_none():
    assert categorise("Syringe", "pharmacy") == "pharmacy"
    assert categorise("Mystery item", None) is None
    assert categorise("Mystery item", "bogus") is None


def test_load_case_rows_have_sources_and_categories(make_case):
    d = make_case([{"description": "Room Rent", "amount": "₹3,000", "qty": 3, "rate": "1,000"}])
    case = load_case(d)
    r = case["rows"][0]
    assert (r["row"], r["category"], r["amount"], r["qty"], r["rate"]) == (1, "room_rent", 3000.0, 3.0, 1000.0)
    assert r["source"] == "bill.csv row 1"
    assert case["errors"] == []


def test_missing_amount_is_missing_field(make_case):
    d = make_case([{"description": "Room Rent", "amount": "500"}, {"description": "CBC", "amount": "", "rate": "100"}])
    errs = load_case(d)["errors"]
    assert {"flag": "MISSING_FIELD", "source": "bill.csv row 2"}.items() <= errs[0].items()


def test_unmapped_description_flagged(make_case):
    errs = load_case(make_case([{"description": "Mystery item", "amount": "10"}]))["errors"]
    assert errs[0]["flag"] == "UNCATEGORISED"


def test_missing_claim_field(make_case):
    d = make_case([{"description": "CBC", "amount": "10"}])
    import json
    c = json.loads((d / "claim.json").read_text())
    del c["admission_date"]
    (d / "claim.json").write_text(json.dumps(c))
    errs = load_case(d)["errors"]
    assert errs[0]["flag"] == "MISSING_FIELD" and "admission_date" in errs[0]["detail"]


def test_pdf_only_case_needs_extraction(tmp_path):
    (tmp_path / "claim.json").write_text("{}")
    (tmp_path / "bill.pdf").write_bytes(b"%PDF")
    case = load_case(tmp_path)
    assert case["bill_source"] == "pdf"
    assert any(e["flag"] == "NEEDS_EXTRACTION" for e in case["errors"])
