"""Policy wording PDF -> approved rule pack.

The model drafts a pack in which every rule carries the exact `quote` it came from and a `source` (page/line).
validate_pack() then checks, deterministically, that each quote really is in the PDF and really contains the
rule's number. Only a pack that passes, and that the human approves (save_policy_pack is approval-gated),
is written to policies/custom/<policy_id>.yaml.

Pack format submitted by the agent:
{"name": "...", "rules": {
  "room_cap_pct" | "room_cap_fixed": {"value", "quote", "source"},      # omit both = no room-rent limit
  "icu_cap_pct"  | "icu_cap_fixed":  {"value", "quote", "source"},      # omit both = no ICU limit
  "proportionate": {"quote", "source"},                                 # required when there is a room cap
  "non_payable": {"quote", "source"},                                   # optional
  "copay": [{"min_age", "pct", "quote", "source"}],                     # [] = no co-pay
  "sub_limits": {"<procedure>": {"value", "quote", "source"}},
  "initial_waiting_days", "ped_waiting_months", "pre_hospitalisation_days", "post_hospitalisation_days":
                 {"value", "quote", "source"},                          # all required
  "specific_waiting_months": {"<procedure>": {"value", "quote", "source"}},
  "required_documents": {"value": [doc, ...], "quote", "source"}}}      # required
"""
import re
from datetime import datetime
from pathlib import Path

import pdfplumber
import yaml
from fpdf import FPDF

from claimaudit.loader import PROCEDURES
from claimaudit.policy import CUSTOM_DIR as _CUSTOM, POLICY_DIR
from claimaudit.report import inr

CUSTOM_DIR = _CUSTOM
RESERVED = {"basic", "plus", "senior", "categories", "custom"}
DOCS = ("claim_form", "discharge_summary", "final_bill", "payment_receipt", "investigation_reports", "pharmacy_bills", "id_proof")
SCALARS = ("room_cap_pct", "room_cap_fixed", "icu_cap_pct", "icu_cap_fixed", "initial_waiting_days", "ped_waiting_months",
           "pre_hospitalisation_days", "post_hospitalisation_days")
REQUIRED = ("initial_waiting_days", "ped_waiting_months", "pre_hospitalisation_days", "post_hospitalisation_days", "required_documents")
TEXT_ONLY = ("proportionate", "non_payable")
ALLOWED = set(SCALARS) | set(TEXT_ONLY) | {"copay", "sub_limits", "specific_waiting_months", "required_documents"}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def numbers(text: str) -> set[float]:
    t = re.sub(r"(?i)(rs\.?|inr|₹)", " ", str(text))
    return {float(m.replace(",", "")) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", t)}


def number_in(quote: str, value) -> bool:
    try:
        return float(value) in numbers(quote)
    except (TypeError, ValueError):
        return False


def read_policy_lines(path) -> list[dict]:
    out = []
    with pdfplumber.open(path) as pdf:
        for p_no, page in enumerate(pdf.pages, 1):
            out += [{"page": p_no, "line": n, "text": t} for n, t in enumerate((page.extract_text() or "").splitlines(), 1)]
    return out


# Each rule's quote must be *about* that rule, not just contain the right number somewhere.
RULE_WORDS = {"room_cap": r"room|accommodation", "icu_cap": r"\bicu\b|intensive", "copay": r"co-?\s?pay|\bbear",
              "pre_hospitalisation_days": r"\bbefore\b|pre-hospital", "post_hospitalisation_days": r"\bafter\b|post-hospital",
              "ped_waiting_months": r"pre-existing", "initial_waiting_days": r"\bfirst\b|commencement|initial",
              "proportionate": r"proportion", "non_payable": r"non-?\s?payable|excluded", "required_documents": r"document",
              "cataract": r"cataract", "hernia": r"hernia", "knee_replacement": r"knee|joint"}
CLAUSE_PREFIX = re.compile(r"^\s*(?:\d+(?:\.\d+)+|[A-Z](?:\(\w+\))?)\s+")
CLAUSE_INSIDE = re.compile(r"[.;]\s+(?:\d+\.\d+|[A-Z]\(\w+\))\s")
LIMITS = {"pct": (0, 100), "min_age": (0, 119), "value": (0, 1e9)}


def _check_rule(name: str, rule, text: str, errs: list, values: tuple = ("value",)) -> None:
    if not isinstance(rule, dict):
        errs.append(f"{name}: must be an object with value, quote and source")
        return
    quote, src = rule.get("quote"), rule.get("source")
    if not isinstance(quote, str) or not quote.strip() or not src:
        errs.append(f"{name}: needs both 'quote' (verbatim policy text) and 'source' (page/line)")
        return
    body = CLAUSE_PREFIX.sub("", quote)  # a leading clause number like "4.1" or "B(ii)" is not the rule's number
    if len(body.split()) < 4:
        errs.append(f"{name}: quote is too short to identify a clause: \"{quote[:80]}\"")
        return
    if norm(quote) not in text:
        errs.append(f"{name}: quote not found in the policy PDF: \"{quote[:80]}\"")
        return
    if CLAUSE_INSIDE.search(quote):
        errs.append(f"{name}: quote runs across more than one clause; quote one clause only")
        return
    key = name.split("[")[0].split(".")[-1].removesuffix("_pct").removesuffix("_fixed")
    words = RULE_WORDS.get(key)
    if words and not re.search(words, quote, re.I):
        errs.append(f"{name}: quote is not about this rule (expected words like /{words}/): \"{quote[:80]}\"")
    for v in values:
        val = rule.get(v)
        lo, hi = LIMITS.get(v, LIMITS["value"])
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not lo <= val <= hi:
            errs.append(f"{name}: '{v}' must be a number between {lo:g} and {hi:g} (got {val!r})")
        elif v == "min_age" and val == 0:
            if re.search(r"\baged?\b|years of age|years or (?:above|older)", body, re.I):
                errs.append(f"{name}: the quote states an age condition, so min_age cannot be 0")
        elif not number_in(body, val):
            errs.append(f"{name}: {v} {val} does not appear in its quote \"{quote[:80]}\"")


def validate_pack(policy_id: str, pack: dict, lines: list[dict]) -> list[str]:
    errs = []
    if not isinstance(policy_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", policy_id):
        errs.append("policy_id must be 2-41 chars of a-z, 0-9 and '-'")
    elif policy_id in RESERVED or (POLICY_DIR / f"{policy_id}.yaml").exists():
        errs.append(f"policy_id '{policy_id}' is reserved for a shipped policy; choose a new id")
    if not isinstance(pack, dict) or not isinstance(pack.get("rules"), dict) or not pack.get("name"):
        return errs + ["pack must be {\"name\": ..., \"rules\": {...}}"]
    rules, text = pack["rules"], norm(" ".join(l["text"] for l in lines))
    for k in rules:
        if k not in ALLOWED:
            errs.append(f"unknown rule '{k}'")
    for k in REQUIRED:
        if k not in rules:
            errs.append(f"missing required rule '{k}'")
    for a, b in (("room_cap_pct", "room_cap_fixed"), ("icu_cap_pct", "icu_cap_fixed")):
        if a in rules and b in rules:
            errs.append(f"give either {a} or {b}, not both")
    for k in SCALARS:
        if k in rules:
            _check_rule(k, rules[k], text, errs)
            if k.endswith("_pct") and isinstance(rules[k], dict) and isinstance(rules[k].get("value"), (int, float)) and rules[k]["value"] > 100:
                errs.append(f"{k}: a percentage cannot exceed 100")
    for k in TEXT_ONLY:
        if k in rules:
            _check_rule(k, rules[k], text, errs, values=())
    if ("room_cap_pct" in rules or "room_cap_fixed" in rules) and "proportionate" not in rules:
        errs.append("a room-rent cap needs the 'proportionate' clause quote (how associated expenses are reduced)")
    copay = rules.get("copay", [])
    if not isinstance(copay, list):
        errs.append("copay must be a list")
    else:
        for i, c in enumerate(copay):
            _check_rule(f"copay[{i}]", c, text, errs, values=("pct", "min_age"))
    for group in ("sub_limits", "specific_waiting_months"):
        g = rules.get(group, {})
        if not isinstance(g, dict):
            errs.append(f"{group} must be an object keyed by procedure")
            continue
        for proc, r in g.items():
            if proc not in PROCEDURES or proc == "other":
                errs.append(f"{group}: unknown procedure '{proc}' (allowed: cataract, knee_replacement, hernia)")
            _check_rule(f"{group}.{proc}", r, text, errs)
    docs = rules.get("required_documents")
    if isinstance(docs, dict):
        _check_rule("required_documents", docs, text, errs, values=())
        vals = docs.get("value")
        if not isinstance(vals, list) or not vals or any(d not in DOCS for d in vals):
            errs.append(f"required_documents.value must be a non-empty list from {', '.join(DOCS)}")
        elif docs.get("quote"):
            for d in vals:
                if norm(d.replace("_", " ")) not in norm(docs["quote"]):
                    errs.append(f"required_documents: '{d}' is not named in the quote")
    return errs


def locate(quote: str, lines: list[dict]) -> str:
    """Page/line where a verified quote starts, computed from the PDF itself (never trusted from the model)."""
    qn = norm(quote)
    hits = [i for i in range(len(lines)) if qn in norm(" ".join(l["text"] for l in lines[i:i + 8]))]
    if not hits:
        return "location not found"
    first = lines[max(hits)]
    return f"p.{first['page']} line {first['line']}"


def to_policy(policy_id: str, pack: dict, file: str, lines: list[dict] | None = None) -> dict:
    r = pack["rules"]
    def _clause(rule: dict, file: str) -> str:
        where = locate(rule["quote"], lines) if lines else rule["source"]
        return f"{file} {where}: \"{rule['quote']}\""
    def cap(prefix):
        if f"{prefix}_pct" in r:
            return {"pct_of_si": r[f"{prefix}_pct"]["value"], "clause": _clause(r[f"{prefix}_pct"], file)}
        if f"{prefix}_fixed" in r:
            return {"fixed": r[f"{prefix}_fixed"]["value"], "clause": _clause(r[f"{prefix}_fixed"], file)}
        return None
    waits = [r["initial_waiting_days"], r["ped_waiting_months"], *r.get("specific_waiting_months", {}).values()]
    return {
        "policy_id": policy_id,
        "name": f"{pack['name']} (rules extracted from {file}, approved by human)",
        "room_cap": cap("room_cap"), "icu_cap": cap("icu_cap"),
        "proportionate_clause": _clause(r["proportionate"], file) if "proportionate" in r else "No room rent limit; no proportionate deduction",
        "non_payable_clause": _clause(r["non_payable"], file) if "non_payable" in r else "IRDAI List I non-payable items (standard exclusion)",
        "copay": [{"min_age": c["min_age"], "pct": c["pct"], "clause": _clause(c, file)} for c in r.get("copay", [])],
        "sub_limits": {p: {"amount": v["value"], "clause": _clause(v, file)} for p, v in r.get("sub_limits", {}).items()},
        "waiting": {"initial_days": r["initial_waiting_days"]["value"], "ped_months": r["ped_waiting_months"]["value"],
                    "specific": {p: v["value"] for p, v in r.get("specific_waiting_months", {}).items()},
                    "clause": " | ".join(dict.fromkeys(_clause(w, file) for w in waits))},
        "window": {"pre_days": r["pre_hospitalisation_days"]["value"], "post_days": r["post_hospitalisation_days"]["value"],
                   "clause": " | ".join(dict.fromkeys(_clause(r[k], file) for k in ("pre_hospitalisation_days", "post_hospitalisation_days")))},
        "required_documents": {"list": r["required_documents"]["value"], "clause": _clause(r["required_documents"], file)},
    }


def save_pack(policy_id: str, pack: dict, lines: list[dict], file: str) -> Path:
    errs = validate_pack(policy_id, pack, lines)
    if errs:
        raise ValueError("; ".join(errs))
    CUSTOM_DIR.mkdir(parents=True, exist_ok=True)
    path = CUSTOM_DIR / f"{policy_id}.yaml"
    header = f"# Extracted from {file}; every value verified against a verbatim quote; approved by a human at {datetime.now().isoformat(timespec='seconds')}\n"
    path.write_text(header + yaml.safe_dump(to_policy(policy_id, pack, file, lines), sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


# ---------- synthetic policy wordings (sample inputs) ----------

def _amt(x) -> str:
    return inr(float(x)).lstrip("₹").removesuffix(".00")


def wording_for(p: dict) -> list[dict]:
    """Natural-language clauses for a shipped policy pack. Each clause: key, no, text, plus the values it states."""
    c = []
    pre, post = p["window"]["pre_days"], p["window"]["post_days"]
    c.append({"key": "pre_hospitalisation_days", "no": "2.3", "value": pre,
              "text": f"Pre-hospitalisation medical expenses incurred up to {pre} days before the date of admission are covered."})
    c.append({"key": "post_hospitalisation_days", "no": "2.4", "value": post,
              "text": f"Post-hospitalisation medical expenses incurred up to {post} days after discharge are covered."})
    w = p["waiting"]
    c.append({"key": "initial_waiting_days", "no": "3.1", "value": w["initial_days"],
              "text": f"Claims for any illness contracted within {w['initial_days']} days of the first policy commencement are excluded, except accidents."})
    c.append({"key": "ped_waiting_months", "no": "3.2", "value": w["ped_months"],
              "text": f"Pre-existing diseases are covered only after {w['ped_months']} months of continuous coverage."})
    for i, (proc, m) in enumerate(w["specific"].items(), 3):
        c.append({"key": f"specific_waiting_months.{proc}", "no": f"3.{i}", "value": m,
                  "text": f"Treatment for {proc.replace('_', ' ')} is covered only after {m} months of continuous coverage."})
    if p.get("room_cap"):
        c.append({"key": "room_cap_pct", "no": "4.1", "value": p["room_cap"]["pct_of_si"],
                  "text": f"Room, boarding and nursing expenses are payable up to {p['room_cap']['pct_of_si']}% of the Sum Insured per day."})
        c.append({"key": "proportionate", "no": "4.3",
                  "text": "If the Insured Person occupies a room with rent above the eligible limit, the associated medical expenses shall be "
                          "payable in the same proportion as the eligible room rent bears to the actual room rent, except pharmacy, "
                          "consumables, implants and diagnostics."})
    else:
        c.append({"key": "room_cap_none", "no": "4.1", "text": "Room rent is payable at actuals; there is no room rent limit."})
    if p.get("icu_cap"):
        c.append({"key": "icu_cap_pct", "no": "4.2", "value": p["icu_cap"]["pct_of_si"],
                  "text": f"Intensive Care Unit (ICU) charges are payable up to {p['icu_cap']['pct_of_si']}% of the Sum Insured per day."})
    c.append({"key": "non_payable", "no": "5.1",
              "text": "Items listed in List I of the IRDAI guidelines (non-medical or non-payable items) are excluded."})
    for i, cp in enumerate(p["copay"]):
        cond = "" if not cp["min_age"] else f" if the Insured Person is aged {cp['min_age']} years or above at admission"
        c.append({"key": "copay", "no": f"6.{i + 1}", "pct": cp["pct"], "min_age": cp["min_age"],
                  "text": f"A co-payment of {cp['pct']}% shall apply to every admissible claim{cond}."})
    for i, (proc, s) in enumerate(p["sub_limits"].items(), 1):
        per = "per eye" if proc == "cataract" else "per admission"
        c.append({"key": f"sub_limits.{proc}", "no": f"7.{i}", "value": s["amount"],
                  "text": f"Expenses for {proc.replace('_', ' ')} are limited to INR {_amt(s['amount'])} {per}."})
    docs = ", ".join(d.replace("_", " ") for d in p["required_documents"]["list"])
    c.append({"key": "required_documents", "no": "9.2", "value": list(p["required_documents"]["list"]),
              "text": f"The following documents are required for reimbursement: {docs}."})
    return c


METRO_CARE = [  # a differently-worded synthetic policy with a FIXED room-rent cap
    {"key": "initial_waiting_days", "no": "A(1)", "value": 30,
     "text": "No claim is payable for an illness contracted within the first 30 days of cover, other than an accident."},
    {"key": "ped_waiting_months", "no": "A(2)", "value": 48,
     "text": "Pre-existing diseases become payable after 48 months of uninterrupted cover."},
    {"key": "specific_waiting_months.cataract", "no": "A(3)", "value": 24,
     "text": "Cataract, hernia and knee replacement surgeries are payable after 24 months of uninterrupted cover."},
    {"key": "specific_waiting_months.hernia", "no": "A(3)", "value": 24, "same_as": "A(3)"},
    {"key": "specific_waiting_months.knee_replacement", "no": "A(3)", "value": 24, "same_as": "A(3)"},
    {"key": "room_cap_fixed", "no": "B(ii)", "value": 4000,
     "text": "Accommodation in a single private room is covered up to Rs. 4,000 per day."},
    {"key": "icu_cap_fixed", "no": "B(iii)", "value": 8000, "text": "Intensive care is covered up to Rs. 8,000 per day."},
    {"key": "proportionate", "no": "B(iv)",
     "text": "Where the room occupied costs more than the eligible room, the Company will pay associated medical expenses in the "
             "same proportion, other than medicines, consumables, implants and diagnostic tests."},
    {"key": "pre_hospitalisation_days", "no": "C", "value": 60,
     "text": "Medical expenses incurred 60 days before admission and 90 days after discharge are covered."},
    {"key": "post_hospitalisation_days", "no": "C", "value": 90, "same_as": "C"},
    {"key": "copay", "no": "D", "pct": 15, "min_age": 65,
     "text": "Insured persons who are 65 years of age or older bear 15% of every admissible claim."},
    {"key": "sub_limits.cataract", "no": "E(1)", "value": 35000, "text": "Cataract surgery is limited to Rs. 35,000 per eye."},
    {"key": "sub_limits.hernia", "no": "E(2)", "value": 50000, "text": "Hernia repair is limited to Rs. 50,000 per admission."},
    {"key": "required_documents", "no": "F", "value": list(DOCS),
     "text": "Claim documents: claim form, discharge summary, final bill, payment receipt, investigation reports, pharmacy bills and id proof."},
    {"key": "non_payable", "no": "G", "text": "Items listed as non-payable by IRDAI (List I) are excluded."},
]


def _text_of(clauses: list[dict], c: dict) -> str:
    if "text" in c:
        return c["text"]
    return next(x["text"] for x in clauses if x["no"] == c["same_as"] and "text" in x)


def reference_pack(clauses: list[dict], name: str = "Synthetic policy") -> dict:
    """The pack a correct extractor would submit for these clauses (used by tests and as the agent's worked example)."""
    rules: dict = {}
    for c in clauses:
        if c["key"] == "room_cap_none":
            continue
        q = {"quote": _text_of(clauses, c), "source": f"clause {c['no']}"}
        if c["key"] == "copay":
            rules.setdefault("copay", []).append({"min_age": c["min_age"], "pct": c["pct"], **q})
        elif c["key"] in TEXT_ONLY:
            rules[c["key"]] = q
        elif "." in c["key"]:
            group, proc = c["key"].split(".")
            rules.setdefault(group, {})[proc] = {"value": c["value"], **q}
        else:
            rules[c["key"]] = {"value": c["value"], **q}
    rules.setdefault("copay", [])
    return {"name": name, "rules": rules}


def make_policy_pdf(title: str, clauses: list[dict], pdf_path) -> None:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.multi_cell(0, 8, title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(0, 5, "Policy wording - synthetic document for testing. Not a real insurance product.", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", size=10)
    seen = set()
    for c in clauses:
        if "text" not in c or c["no"] in seen:
            continue
        seen.add(c["no"])
        pdf.multi_cell(0, 6, f"{c['no']}  {c['text']}", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
    pdf.output(str(pdf_path))
