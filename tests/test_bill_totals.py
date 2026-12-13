"""Judge 2: a hospital footer "Total / Less Advance / Net Payable" ends with the balance still due, not the bill total."""
from claimaudit.headers import is_summary_row
from claimaudit.pdfbill import stated_total


def test_last_total_line_is_the_bill_total():
    assert stated_total("Items...\nGrand Total: Rs. 43,850.00\nAmount in words: ...") == 43850.0
    assert stated_total("Total: 1,200.00") == 1200.0 and stated_total("no total here") is None


def test_net_payable_after_an_advance_uses_the_gross_total():
    footer = "Total Amount: Rs. 43,850.00\nLess: Advance Paid: Rs. 20,000.00\nNet Payable: Rs. 23,850.00"
    assert stated_total(footer) == 43850.0
    assert stated_total("Grand Total: 43,850\nAdvance received 15,000\nLess Deposit 5,000\nAmount Payable: 23,850") == 43850.0


def test_a_discount_or_a_net_that_does_not_add_up_is_left_alone():
    # a discount really lowers the bill: the net stays the stated total, so a mismatch with the rows still stops the audit
    assert stated_total("Total: 50,000\nLess Discount: 5,000\nNet Payable: 45,000") == 45000.0
    # advance present but gross - advance != net: no guessing
    assert stated_total("Total: 50,000\nLess Advance: 10,000\nNet Payable: 39,000") == 39000.0


def test_advance_and_balance_rows_inside_the_table_are_not_bill_items():
    for d in ("Less: Advance", "Advance Paid", "Less Deposit", "Deposit received", "Balance Payable"):
        assert is_summary_row(d, "", 20000.0), d
    assert not is_summary_row("Advance Paid", "2026-03-11", 20000.0)  # a dated row is kept and flagged, never dropped
    assert not is_summary_row("Advanced life support", "", 5000.0)
