import csv
import json

from claimaudit.card import check_openui, render_estimate_card
from claimaudit.estimate import estimate

QUOTE = [("Private Room Rent", 4, 6000), ("Nursing Charges", 4, 1000), ("Surgeon Fee", 1, 20000), ("OT Charges", 1, 10000),
         ("Pharmacy", 1, 15000), ("Ultrasound Abdomen", 1, 3000), ("Syringe consumables", 1, 2000)]
EST = {"policy_id": "basic", "patient_age": 45, "sum_insured": 300000, "sum_insured_remaining": 300000,
       "policy_start_date": "2022-01-01", "admission_date": "2026-03-10", "discharge_date": "2026-03-14",
       "room_days": 4, "icu_days": 0, "procedure": "other", "is_pre_existing": False}


def _case(tmp_path, **over):
    d = tmp_path / "est"
    d.mkdir(exist_ok=True)
    (d / "estimate.json").write_text(json.dumps({**EST, **over}), encoding="utf-8")
    with open(d / "quote.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "description", "qty", "rate", "amount"])
        for desc, q, r in QUOTE:
            w.writerow(["2026-03-11", desc, q, r, q * r])
    return d


def test_estimate_and_room_what_if(tmp_path):
    e = estimate(_case(tmp_path))
    assert e["status"] == "ok"
    assert (e["quote_total"], e["insurer_covers"], e["you_pay"]) == (78000.0, 44100.0, 33900.0)
    w = e["what_if"]
    assert w["room_cap_per_day"] == 3000.0 and w["quoted_room_per_day"] == 6000.0
    assert (w["quote_total"], w["insurer_covers"], w["you_pay"], w["saving"]) == (66000.0, 59400.0, 6600.0, 27300.0)


def test_no_room_cap_no_what_if(tmp_path):
    e = estimate(_case(tmp_path, policy_id="plus"))
    assert e["what_if"] is None and e["you_pay"] == 0.0
    assert any("room" in t.lower() for t in e["tips"])


def test_waiting_period_warns(tmp_path):
    e = estimate(_case(tmp_path, policy_start_date="2026-02-20"))
    assert e["insurer_covers"] == 0.0 and e["you_pay"] == 78000.0
    assert any("waiting period" in w.lower() for w in e["warnings"])


def test_bad_input_stops_with_fix(tmp_path):
    d = _case(tmp_path)
    (d / "estimate.json").write_text(json.dumps({**EST, "policy_id": "gold"}))
    e = estimate(d)
    assert e["status"] == "stopped" and all(f.get("fix") for f in e["flags"])


def test_estimate_card_valid(tmp_path):
    card = render_estimate_card("est", estimate(_case(tmp_path)))
    assert check_openui(card) == [] and "₹27,300.00" in card and "₹33,900.00" in card
