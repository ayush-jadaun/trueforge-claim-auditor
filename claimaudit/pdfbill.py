"""PDF hospital bill intake (rubric layout) and a generator for sample/judge PDFs.

Layout: one table with header Date | Description | Qty | Rate | Amount [| Category],
followed by a line starting with "Total" (or "Grand Total") and the bill total.
Categories are never chosen by the model: Category column if present, else keyword table.
"""
import csv
import hashlib
import io
import re
from pathlib import Path

import pdfplumber
from fpdf import FPDF

from claimaudit import reconciliation as recon
from claimaudit.security import MAX_ROWS, file_too_large
from claimaudit.categories import categorise, unwrap_pdf_description
from claimaudit.headers import add_fixes, is_summary_row, map_headers
from claimaudit.loader import EXTRACTED, EXTRACTION_RECORD, load_bill_rows, parse_date, parse_money, qty_rate

COLS = ["date", "description", "qty", "rate", "amount", "category"]
TOTAL_RE = re.compile(r"^[ \t]*(?:grand[ \t]+total|net[ \t]+payable|net[ \t]+amount|total[ \t]+amount|bill[ \t]+amount|"
                      r"amount[ \t]+payable|total)\b[^\n]*?(?<![\d.,])(\d[\d,]*(?:\.\d+)?)(?![\d.,]|\s*%)", re.I | re.M)  # skip "18%"
TOTAL_ROW = re.compile(r"^(?:sub[ -]?)?(?:grand )?total\b|^net (?:payable|amount)\b|^amount payable\b", re.I)
NET_LABEL = re.compile(r"^[ \t]*(?:net[ \t]+payable|net[ \t]+amount|amount[ \t]+payable)\b", re.I)
ADVANCE_RE = re.compile(r"^[ \t]*(?:less[ \t]*:?[ \t]*)?(?:advance|deposit)(?:[ \t]+(?:paid|received|amount|deposited))?\b"
                        r"[^\n]*?(?<![\d.,])(\d[\d,]*(?:\.\d+)?)(?![\d.,])", re.I | re.M)
LINE_RE = re.compile(r"^(\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})\s+(.+?)\s+([\d.]+)\s+([\d,]+\.?\d*)\s+([\d,]+\.?\d*)(?:\s+([a-z_]+))?$")


def _row(page_no, i, date, desc, qty, rate, amount, category=None):
    desc = " ".join(unwrap_pdf_description(desc or "").split())
    return {"row": i, "date": (date or "").strip(), "description": desc, **qty_rate(qty, rate, amount),
            "category": categorise(desc, category or None),
            "category_given": (category or "").strip(), "source": f"bill.pdf p.{page_no} table row {i}"}


def read_bill_pdf(path) -> dict:
    if problem := file_too_large(Path(path)):
        return {"rows": [], "lines": [], "parsed": False, "stated_total": None,
                "error": {"flag": "FILE_TOO_LARGE", "source": "bill.pdf", "detail": problem}}
    rows, lines, text_all = [], [], []
    idx, ncols = None, None  # column map from the last header seen (tables may continue on later pages)
    try:
        snapshot = Path(path).read_bytes()
        pdf = pdfplumber.open(io.BytesIO(snapshot))
    except Exception as e:  # not a PDF / corrupt
        return {"rows": [], "stated_total": None, "lines": [], "parsed": False, "error": f"unreadable PDF: {e}"}
    with pdf:
        for p_no, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            text_all.append(text)
            lines += [{"page": p_no, "line": n, "text": t} for n, t in enumerate(text.splitlines(), 1)]
            for table in page.extract_tables():
                cols = map_headers([c or "" for c in table[0]])
                if "description" in cols and "amount" in cols:
                    idx, ncols, body = cols, len(table[0]), table[1:]
                elif idx is not None and len(table[0]) == ncols:
                    body = table  # continuation of the bill table without a repeated header
                else:
                    continue
                for cells in body:
                    get = lambda c: cells[idx[c]] if c in idx else None
                    if not any(cells) or is_summary_row(get("description") or "", get("date") or "", parse_money(get("amount")),
                                                        sum(x["amount"] or 0 for x in rows)):
                        continue  # blank row, or a "Total"/"Net Payable" row inside the table
                    rows.append(_row(p_no, len(rows) + 1, get("date"), get("description"), get("qty"), get("rate"),
                                     get("amount"), get("category")))
    parsed = bool(rows)
    if not parsed:  # fallback: plain text lines
        in_table = False
        for ln in lines:
            text = ln["text"].strip()
            if TOTAL_ROW.match(text):
                in_table = False
                continue
            if re.search(r"\b(?:description|particulars|item)\b", text, re.I) and re.search(r"\b(?:amount|rate)\b", text, re.I):
                in_table = True
                continue
            if text and in_table and not LINE_RE.match(text):
                return {"rows": [], "stated_total": stated_total("\n".join(text_all)), "lines": lines,
                        "parsed": False, "error": "Unresolved text in bill table. Check wrapped descriptions or provide CSV."}
            m = LINE_RE.match(ln["text"].strip())
            if m:
                in_table = True
                rows.append(_row(ln["page"], len(rows) + 1, *m.groups()))
                rows[-1]["source"] = f"bill.pdf p.{ln['page']} line {ln['line']}"
    amount, problem = _footer("\n".join(text_all))
    result = {"pdf_digest": hashlib.sha256(snapshot).hexdigest(), "rows": rows, "stated_total": amount, "lines": lines, "parsed": parsed or bool(rows)}
    if problem:
        result["error"] = {"flag": "TOTAL_MISMATCH", "source": "bill.pdf footer", "detail": problem}
    return result


def stated_total(text: str) -> float | None:
    return _footer(text)[0]


def _footer(text: str) -> tuple[float | None, str | None]:
    """The bill total: the last total line. One exception (judge 2): a footer "Total 43,850 / Less Advance 20,000 /
    Net Payable 23,850" ends with the balance still due after an advance the patient already paid. An advance is a
    payment, not a cut, so the bill total is the gross line: used only when gross - advances = net exactly. A discount
    or anything else that lowers the net is not an advance, so it still stops with TOTAL_MISMATCH."""
    found = [(m.group(0), parse_money(m.group(1))) for m in TOTAL_RE.finditer(text)]
    if not found:
        return None, None
    last_label, last = found[-1]
    if last is None:
        return None, None
    discounts = re.findall(r"^[ \t]*(?:less[ \t]*:?[ \t]*)?discount\b([^\n]*)", text, re.I | re.M)
    for line in discounts:
        amounts = re.findall(r"\d[\d,]*(?:\.\d+)?", line)
        if not amounts or any(parse_money(a) != 0 for a in amounts):
            return last, "Discount in PDF footer. Provide net charges allocated to the bill rows."
    advances = [parse_money(a) for a in ADVANCE_RE.findall(text)]
    if advances and NET_LABEL.match(last_label):
        gross = next((v for label, v in reversed(found[:-1]) if not NET_LABEL.match(label)), None)
        if gross is None or None in advances:
            return last, "An advance requires a readable gross total and payment amounts."
        paid = recon.total(advances)
        if recon.money(gross) - paid != recon.money(last):
            return last, f"Gross {gross:,.2f} minus advances {paid:,.2f} does not equal net {last:,.2f}."
        return gross, None
    return last, None


def validate_rows(rows: list[dict], stated_total: float | None, error: str | dict | None = None) -> list[dict]:
    if len(rows) > MAX_ROWS:
        return add_fixes([{"flag": "TOO_MANY_ROWS", "source": "bill.pdf",
                           "detail": f"The bill exceeds {MAX_ROWS} rows."}])
    if isinstance(error, dict):
        return add_fixes([error])
    if error:
        return add_fixes([{"flag": "MISSING_FIELD", "detail": error, "source": "bill.pdf",
                           "fix": "Provide a text PDF (not a scan) with the bill table, or a bill.csv instead."}])
    errs = []
    for r in rows:
        src = r.get("source", f"row {r.get('row')}")
        if not r.get("description") or parse_date(r.get("date")) is None or None in (r.get("qty"), r.get("rate"), r.get("amount")):
            miss = [k for k, bad in (("date", parse_date(r.get("date")) is None), ("description", not r.get("description")),
                                     ("qty", r.get("qty") is None), ("rate", r.get("rate") is None), ("amount", r.get("amount") is None)) if bad]
            errs.append({"flag": "MISSING_FIELD", "detail": f"row {r.get('row')}: {', '.join(miss)} missing or invalid", "source": src})
            continue
        if recon.line_mismatch(r["qty"], r["rate"], r["amount"]):
            errs.append({"flag": "LINE_MISMATCH", "detail": f"row {r['row']}: invalid quantity, rate or amount", "source": src})
        if categorise(r["description"], r.get("category_given") or None) is None:
            errs.append({"flag": "UNCATEGORISED", "detail": f"row {r['row']}: cannot categorise '{r['description']}'", "source": src})
    if not rows:
        errs.append({"flag": "MISSING_FIELD", "detail": "no bill rows found in PDF", "source": "bill.pdf"})
    total = recon.total(r["amount"] or 0 for r in rows)
    if stated_total is None:
        errs.append({"flag": "MISSING_FIELD", "detail": "no 'Total' line found in PDF", "source": "bill.pdf"})
    elif recon.outside_tolerance(total, stated_total):
        errs.append({"flag": "TOTAL_MISMATCH", "detail": f"rows sum to {total:,.2f} but PDF Total is {stated_total:,.2f}", "source": "bill.pdf Total line"})
    return add_fixes(errs)


def save_bill_csv(case_dir, rows: list[dict], name: str = EXTRACTED, *, pdf_digest: str | None = None) -> Path:
    from claimaudit.overrides import write_json_atomic

    path = Path(case_dir) / name
    output = io.StringIO(newline="")
    w = csv.writer(output)
    w.writerow(["row", "date", "category", "description", "qty", "rate", "amount", "source"])
    for r in rows:
        w.writerow([r["row"], r["date"], r.get("category_given") or r.get("category") or "", r["description"],
                    r["qty"], r["rate"], r["amount"], r["source"]])
    data = output.getvalue().encode("utf-8")
    path.write_bytes(data)
    if name == EXTRACTED:
        digest = pdf_digest or hashlib.sha256((path.parent / "bill.pdf").read_bytes()).hexdigest()
        write_json_atomic(path.parent / EXTRACTION_RECORD, {"pdf": digest, "csv": hashlib.sha256(data).hexdigest()})
    return path


def make_bill_pdf(csv_path, pdf_path, with_category: bool = True, total_override: float | None = None,
                  hospital: str = "Demo City Hospital (synthetic)") -> None:
    errs: list = []
    rows = load_bill_rows(Path(csv_path), errs)
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 10, hospital + " - Final Bill", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=8)
    head = ["Date", "Description", "Qty", "Rate", "Amount"] + (["Category"] if with_category else [])
    widths = (22, 70, 12, 26, 28, 32) if with_category else (24, 90, 14, 30, 32)
    with pdf.table(col_widths=widths, text_align="LEFT") as t:
        t.row(head)
        for r in rows:
            cells = [r["date"].strftime("%d/%m/%Y"), r["description"], f"{r['qty']:g}", f"{r['rate']:.2f}", f"{r['amount']:.2f}"]
            t.row(cells + ([r["category"] or ""] if with_category else []))
    total = total_override if total_override is not None else sum(r["amount"] for r in rows)
    pdf.set_font("Helvetica", "B", 10)
    pdf.ln(4)
    pdf.cell(0, 8, f"Total: {total:.2f}", new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(pdf_path))
