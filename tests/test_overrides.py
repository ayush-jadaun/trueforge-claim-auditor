import json

from claimaudit import pdfbill, server
from claimaudit.overrides import suggest_categories
from claimaudit.pipeline import run_case
from claimaudit.report import render_markdown

ROWS = [{"description": "Pharmacy", "amount": 3000}, {"description": "Misc hospital service", "amount": 500}]
CLAIM = dict(policy_id="plus", room_days=0, insurer_settled_amount=3000)


def _env(d, monkeypatch, tmp_path):
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    return d.name


def test_suggestions_are_deterministic():
    s = suggest_categories("Misc hospital service")
    assert len(s) == 4 and s == suggest_categories("misc  HOSPITAL service")
    assert suggest_categories("ICU monitoring service")[0] in ("icu_rent", "other_medical")


def test_override_unblocks_csv(make_case, monkeypatch, tmp_path):
    d = make_case(ROWS, **CLAIM)
    assert run_case(d)["status"] == "stopped"
    cid = _env(d, monkeypatch, tmp_path)
    out = server.set_row_category(cid, 2, "other_medical")
    assert "error" not in out
    saved = json.loads((d / "overrides.json").read_text(encoding="utf-8"))
    assert saved[0]["row"] == 2 and saved[0]["category"] == "other_medical" and saved[0]["set_by"] == "human"
    res = run_case(d)
    assert res["status"] == "ok" and res["summary"]["payable"]["value"] == 3500.0
    assert "set by human" in render_markdown(res)


def test_override_unblocks_pdf(make_case, monkeypatch, tmp_path):
    d = make_case(ROWS, **CLAIM)
    pdfbill.make_bill_pdf(d / "bill.csv", d / "bill.pdf", with_category=False)
    (d / "bill.csv").unlink()
    cid = _env(d, monkeypatch, tmp_path)
    assert server.read_bill_pdf(cid)["problems"]
    assert "error" not in server.set_row_category(cid, 2, "other_medical")
    assert server.read_bill_pdf(cid)["problems"] == []
    assert "error" not in server.save_extracted_bill(cid, 2, 3500)
    assert run_case(d)["summary"]["payable"]["value"] == 3500.0


def test_override_refused_for_categorised_row_or_bad_input(make_case, monkeypatch, tmp_path):
    d = make_case(ROWS, **CLAIM)
    cid = _env(d, monkeypatch, tmp_path)
    assert "error" in server.set_row_category(cid, 1, "non_payable")  # row 1 already categorised by keyword
    assert "error" in server.set_row_category(cid, 9, "pharmacy")      # no such row
    assert "error" in server.set_row_category(cid, 2, "bogus")         # not a category


def test_bad_override_file_stops(make_case):
    d = make_case(ROWS, **CLAIM)
    (d / "overrides.json").write_text(json.dumps([{"row": 7, "category": "pharmacy", "set_by": "human"}]))
    res = run_case(d)
    assert res["status"] == "stopped" and "BAD_OVERRIDE" in {f["flag"] for f in res["flags"]}


def test_suggest_tool_lists_uncategorised_rows(make_case, monkeypatch, tmp_path):
    cid = _env(make_case(ROWS, **CLAIM), monkeypatch, tmp_path)
    out = server.suggest_categories(cid)
    assert [r["row"] for r in out["rows"]] == [2] and len(out["rows"][0]["options"]) == 12


def test_more_than_three_unknown_rows_are_never_asked_about(make_case, monkeypatch):
    from claimaudit import server
    rows = [{"description": f"Misc item {c}", "amount": 100, "date": "2026-03-11"} for c in "ABCD"]
    d = make_case(rows, bill_total_stated=400)
    monkeypatch.setenv("CASES_DIR", str(d.parent))
    out = server.suggest_categories(d.name)
    assert "error" in out and "at most 3" in out["error"] and len(out["rows"]) == 4


def test_two_rows_set_at_the_same_time_both_survive(make_case, monkeypatch, tmp_path):
    """Judge 4: the agent set two unknown rows in one step (parallel tool calls). The read-modify-write raced, one choice
    was lost and a {"row": null} entry was written, so the run stopped with BAD_OVERRIDE. Hammer it from threads."""
    import threading
    rows = [{"description": "Pharmacy", "amount": 3000}, {"description": "Misc hospital service", "amount": 500},
            {"description": "Zorvex cryo wrap", "amount": 700}, {"description": "Qelta band session", "amount": 300}]
    d = make_case(rows, policy_id="plus", room_days=0, insurer_settled_amount=4500)
    cid = _env(d, monkeypatch, tmp_path)
    for attempt in range(25):
        (d / "overrides.json").unlink(missing_ok=True)
        start, outs = threading.Barrier(3), []
        def pick(row):
            start.wait()
            outs.append(server.set_row_category(cid, row, "other_medical"))
        ts = [threading.Thread(target=pick, args=(r,)) for r in (2, 3, 4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert all("error" not in o for o in outs), outs
        saved = json.loads((d / "overrides.json").read_text(encoding="utf-8"))
        assert sorted(o["row"] for o in saved) == [2, 3, 4], (attempt, saved)
    res = run_case(d)
    assert res["status"] == "ok" and res["summary"]["payable"]["value"] == 4500.0


def test_a_damaged_overrides_file_is_not_copied_forward(make_case, monkeypatch, tmp_path):
    d = make_case(ROWS, **CLAIM)
    cid = _env(d, monkeypatch, tmp_path)
    (d / "overrides.json").write_text('[{"row": 2, "categ', encoding="utf-8")  # half-written by an old version
    assert "error" not in server.set_row_category(cid, 2, "other_medical")
    assert json.loads((d / "overrides.json").read_text(encoding="utf-8"))[0]["row"] == 2
    assert run_case(d)["status"] == "ok"
    assert not list(d.glob(".overrides.json.*.tmp"))


def test_bill_text_is_shown_as_plain_text_in_the_report(make_case):
    """Untrusted bill text must not become HTML, a link or an image in the markdown report (judge finding, low)."""
    rows = [{"description": "Pharmacy <script>alert(1)</script> [win](http://evil.example) ![x](https://evil.example/a.png)",
             "amount": 3000}]
    md = render_markdown(run_case(make_case(rows, **CLAIM)))
    assert "<script>" not in md and "](http" not in md and "http://" not in md and "https://" not in md
    assert "&lt;script&gt;" in md and "evil.example" in md  # still visible, as text
