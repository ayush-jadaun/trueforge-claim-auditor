from pathlib import Path

from claimaudit.card import check_openui, render_card
from claimaudit.pipeline import run_case
from tests.test_review_fixes import C02, C02_CLAIM
from tests.test_settlement import AGREED, EXTRA, _write

CASES = Path(__file__).parent / "cases"


def test_ok_card_has_kpis_chart_tabs_and_buttons(make_case):
    card = render_card(run_case(make_case(C02, **C02_CLAIM)))
    assert card.startswith("```openui\nroot = Stack(") and card.rstrip().endswith("```")
    for s in ("₹78,000.00", "₹44,100.00", "₹4,100.00", "BarChart(", "Tabs(", "Table(", "Callout(\"warning\"",
              'Button("Explain the biggest deduction"', 'Tag("Room-rent cap"', 'Tag("Proportionate"'):
        assert s in card, s
    assert "Submit the grievance" not in card  # actions run before the final message; buttons only offer follow-ups
    assert check_openui(card) == []


def test_rebuttal_tab_with_verdict_tags(make_case):
    d = make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": 34600})
    _write(d, AGREED + EXTRA)
    card = render_card(run_case(d))
    assert '"Insurer letter"' in card and 'Tag("over-deducted ₹7,500.00", null, "sm", "danger")' in card
    assert check_openui(card) == []


def test_stopped_card_has_error_and_no_numbers(make_case):
    card = render_card(run_case(make_case(C02, **{**C02_CLAIM, "bill_total_stated": 1})))
    assert 'Callout("error"' in card and "Payable" not in card and "TOTAL_MISMATCH" in card
    assert check_openui(card) == []


def test_quotes_and_newlines_escaped(make_case):
    rows = [{"description": 'Admission Kit "special"\ mix', "amount": 100}]
    card = render_card(run_case(make_case(rows, policy_id="plus", room_days=0)))
    assert '\\"special\\"' in card and check_openui(card) == []


def test_every_test_case_card_is_valid_and_small(tmp_path):
    import shutil
    from claimaudit.score import run_pipeline  # handles PDF extraction like the agent
    from claimaudit.card import render_estimate_card
    for d in sorted(CASES.iterdir()):
        res = run_pipeline(d)
        card = render_estimate_card(d.name, res["estimate"]) if "estimate" in res else render_card(res)
        assert check_openui(card) == [], d.name
        assert len(card) < 8000, (d.name, len(card))


def test_checker_catches_problems():
    assert check_openui("```openui\nx = Card([])\n```")  # no root
    assert check_openui('```openui\nroot = Stack([a])\na = Card([])\nb = Card([])\n```')  # b unreferenced
    assert check_openui('```openui\nroot = Stack([a)\na = Card([])\n```')  # unbalanced


def test_letter_tab_opens_first_when_present(make_case):
    d = make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": 34600})
    _write(d, AGREED + EXTRA)
    card = render_card(run_pipeline_like(d))
    assert "tabs = Tabs([" in card and card.split("tabs = Tabs([")[1].split("])")[0].endswith("t2")  # last tab = open tab in TrueForge


def run_pipeline_like(d):
    return run_case(d)


def test_letter_tab_streams_first(make_case):
    d = make_case(C02, **{**C02_CLAIM, "insurer_settled_amount": 34600})
    _write(d, AGREED + EXTRA)
    card = render_card(run_case(d))
    body = card.split("\n")
    last_tab_lines = [i for i, l in enumerate(body) if l.split(" = ")[0] in ("t2", "rbsum", "rbtbl")]
    other = [i for i, l in enumerate(body) if l.split(" = ")[0] in ("t1", "chart", "dedtbl", "t3", "flagtbl", "t4", "docs")]
    assert min(last_tab_lines) > max(other)  # TrueForge opens the tab whose content streamed in last
