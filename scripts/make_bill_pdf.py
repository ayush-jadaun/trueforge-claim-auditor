"""Turn a bill.csv into a bill.pdf in the rubric layout.
Usage: python scripts/make_bill_pdf.py cases/X/bill.csv cases/X/bill.pdf [--no-category] [--total 12345]"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from claimaudit.pdfbill import make_bill_pdf  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("csv")
ap.add_argument("pdf")
ap.add_argument("--no-category", action="store_true")
ap.add_argument("--total", type=float, help="print a different Total (to make a mismatch case)")
a = ap.parse_args()
make_bill_pdf(a.csv, a.pdf, with_category=not a.no_category, total_override=a.total)
print("wrote", a.pdf)
