"""Launcher endpoints for the BimaAudit web app (web/). Routed from claimaudit/launcher.py Handler.

Contract: docs/plans/2026-12-13-bimaaudit-ui-and-escalation-watcher.md section 3. Every rupee figure comes from the
engine (audit.json, the estimate, the escalation rules); this module only selects and formats. The TrueForge
endpoints (/api/sessions..., /api/schedules..., /api/approvals) are fallbacks for the browser SDK and use the Python
trueforge_sdk. Path parameters are validated by regex before any file or TrueForge access.
"""
import base64
import json
import os
import re
import secrets
import shutil
import threading
from datetime import date, datetime, timedelta, timezone
from itertools import islice
from pathlib import Path
from urllib.parse import parse_qs

from claimaudit import escalation, plain, portfolio, security

TF_PAGE = 25  # TrueForge 0.188 rejects a page size above 25 ("Too big: expected number to be <=25")

ROOT = Path(__file__).resolve().parent.parent
WORDINGS = ROOT / "policies" / "wordings"
SID = re.compile(r"[A-Za-z0-9_-]{1,80}")
EVENT_ID = re.compile(r"[A-Za-z0-9_.:-]{1,120}")
SCHEDULE = re.compile(r"[a-z0-9-]{1,64}")
CASE = re.compile(r"[A-Za-z0-9_-]{1,64}")
POLICY = re.compile(r"[a-z0-9_-]{1,64}")
MAX_MESSAGE = 300
MAX_REASON = 2000
MAX_ANSWER = 1000
QUESTION_TOOL = "ask_user_question"
MAX_PDF = 20_000_000
# A claim uploaded from the app (POST /api/cases): the input files of RUBRIC §1 and §11, and nothing else.
UPLOAD_NAMES = ("claim.json", "bill.csv", "bill.pdf", "settlement.csv", "settlement.pdf", "estimate.json", "quote.csv")
MAX_UPLOAD_BYTES = 16_000_000  # all files of one claim; above the per-file limits, so the audit can flag FILE_TOO_LARGE
MAX_UPLOAD_BODY = 24_000_000  # the JSON request that carries them in base64
UPLOAD_LOCK = threading.Lock()
KINDS = ("grievance", "document_request", "complaint", "explanation", "email")
KIND_LABEL = {"submit_grievance": "Grievance to insurer", "send_document_request": "Email to hospital",
              "file_bima_bharosa_complaint": "Bima Bharosa complaint", "file_ombudsman_complaint": "Ombudsman complaint",
              "save_extracted_bill": "Save extracted bill", "set_row_category": "Set a bill item's category",
              "save_policy_pack": "Save policy rules", "mark_accident": "Accident answer", "send_email": "Email"}
CLAUSE_TITLE = {"room_cap": "Room rent limit", "icu_cap": "ICU limit", "proportionate_clause": "Proportionate deduction",
                "non_payable_clause": "Non-payable items", "copay": "Co-payment", "sub_limits": "Sub-limits",
                "waiting": "Waiting periods", "window": "Pre- and post-hospitalisation", "required_documents": "Documents required",
                "exclusions_clause": "Permanent exclusions", "sum_insured": "Sum insured"}
STATUS_LABEL = {"underpaid": "Underpaid", "paid_correctly": "Paid correctly", "overpaid": "Paid more than required",
                "stopped": "Needs fixing", "missing_documents": "Documents missing", "human_review": "Needs your input",
                "estimate": "Estimate", None: "Not audited"}
# record-keeping tools a human may trust for a few minutes (approve-until-expiry); sending tools are always asked one by one
TRUSTABLE = ("save_extracted_bill", "set_row_category")
TRUST_MAX_MINUTES = 30
FANOUT = ROOT / "docs" / "fanout.json"
OPEN = ("wait", "bima_bharosa", "ombudsman", "late", "not_maintainable", "invalid")


class Raw:
    """A non-JSON response body (the policy PDF)."""

    def __init__(self, data: bytes, ctype: str, headers: dict | None = None):
        self.data, self.ctype, self.headers = data, ctype, headers or {}


class TFError(Exception):
    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code, self.msg = code, msg


def _server():
    from claimaudit import server
    return server


def _cases_dir() -> Path:
    return _server()._cases_dir()


def _outbox_dir() -> Path:
    return _server()._outbox_dir()


def tf_client():
    """The TrueForge client (tests replace this function with a fake)."""
    from claimaudit import launcher
    launcher._env()
    from trueforge_sdk import TrueForge
    return TrueForge(base_url=os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790"), token=os.getenv("TRUEFORGE_TOKEN") or None,
                     timeout=30)


def _g(o, k, default=None):
    if o is None:
        return default
    v = o.get(k, default) if isinstance(o, dict) else getattr(o, k, default)
    return default if v is None else v


def _s(v):
    """Enum / datetime -> plain JSON value."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.isoformat()
    return getattr(v, "value", v) if not isinstance(v, (str, int, float, bool)) else v


def _tf(fn):
    """Run a TrueForge call; map its failures to an HTTP status the page can show."""
    try:
        return fn()
    except TFError:
        raise
    except Exception as e:  # ApiError (status_code) or a connection error
        code = getattr(e, "status_code", None)
        if code in (400, 403, 404, 409):
            raise TFError(code, f"TrueForge: {str(getattr(e, 'body', '') or e)[:300]}")
        raise TFError(502, f"TrueForge isn't reachable ({str(e)[:200]})")


# ------------------------------------------------------------------------------------------------ claims
def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def plain_for(case_id: str, d: Path, audit: dict | None) -> dict | None:
    """plain for /api/result: from audit.json, or (an estimate case) from the estimate. Falls back to the engine's verdict
    line if the plain rephrasing fails, so the page always has something engine-made to show."""
    g = escalation.latest_grievance(_outbox_dir(), case_id)
    try:
        if audit:
            return plain.from_audit(case_id, d, audit, g["reference"] if g else None)
        if (d / "estimate.json").exists():
            from claimaudit import estimate
            return plain.from_estimate(case_id, d, estimate.estimate(d))
        return None
    except Exception:
        if not audit:
            return None
        from claimaudit.report import _verdict
        s = audit.get("summary") or {}
        v = lambda k: (s.get(k) or {}).get("value")  # noqa: E731
        return {"verdict": "human_review", "headline": _verdict(audit).replace("*", ""), "summary": "", "cuts": [], "problems": [],
                "money": {"billed": v("billed"), "allows": v("payable"), "paid": v("insurer_paid"), "owed": v("shortfall")},
                "next": [], "policy": None, "facts": {"days": None, "rows": len(audit.get("lines") or []), "files": []}}


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else None


def _waiting_runs() -> dict:
    from claimaudit import launcher
    with launcher.LOCK:
        return {r["case_id"]: r["state"] for r in launcher.RUNS.values() if r["state"] in ("waiting_approval", "waiting_answer")}


def claims() -> list[dict]:
    srv = _server()
    grv = {i["case_id"]: i for i in escalation.open_grievances(_cases_dir(), _outbox_dir())["items"]}
    waiting = _waiting_runs()
    rows = []
    for c in srv.list_cases():
        cid = c["case_id"]
        d = srv._case_dir(cid)
        if not d:
            continue
        audit = _read_json(d / "audit.json")
        p = plain_for(cid, d, audit if isinstance(audit, dict) else None)
        claim = _read_json(d / "claim.json") or _read_json(d / "estimate.json") or {}
        claim = claim if isinstance(claim, dict) else {}
        money = (p or {}).get("money") or {}
        verdict = (p or {}).get("verdict")
        g = grv.get(cid)
        mt = [f.stat().st_mtime for f in d.iterdir() if f.is_file()]
        if g:
            ref_ts = escalation.ref_date(g["reference"])
            mt.append(datetime(ref_ts.year, ref_ts.month, ref_ts.day, tzinfo=timezone.utc).timestamp() if ref_ts else 0)
        if cid in waiting:
            stage = "waiting_for_you"
            label = "Waiting for your approval" if waiting[cid] == "waiting_approval" else "Waiting for your answer"
        elif g and g["status"] in OPEN:
            stage = "with_insurer"
            label = ("Escalation due" if g["due"] else
                     f"With insurer · day {g['age_days']} of 14" if g["status"] == "wait" else "With insurer")
        elif g:
            stage, label = "resolved", "Resolved" if g["status"] == "resolved" else "Nothing to escalate"
        elif audit and verdict in ("paid_correctly", "overpaid"):
            stage, label = "resolved", STATUS_LABEL[verdict]
        elif audit:
            stage, label = "audited", STATUS_LABEL.get(verdict, "Audited")
            if verdict == "underpaid" and money.get("owed"):
                label = f"Underpaid {plain.rupees(money['owed'])}"
        else:
            stage, label = "new", "Not audited" if verdict != "estimate" else "Estimate"
        rows.append({"case_id": cid, "claim_id": claim.get("claim_id"), "policy_name": ((p or {}).get("policy") or {}).get("name"),
                     "bill": c["bill"], "audited": c["audited"], "verdict": verdict if (audit or verdict == "estimate") else None,
                     "billed": money.get("billed"), "allows": money.get("allows"), "paid": money.get("paid"), "owed": money.get("owed"),
                     "status_label": label, "stage": stage, "updated_at": _iso(max(mt) if mt else None),
                     "grievance": {"reference": g["reference"], "filed_at": g["filed_at"], "days_left": g["days_left_in_window"]} if g else None})
    return rows


def overview() -> dict:
    rows = claims()
    grv = escalation.open_grievances(_cases_dir(), _outbox_dir())
    today = date.fromisoformat(grv["as_of"])
    owed = [r for r in rows if r["verdict"] == "underpaid" and r["owed"]]
    dates = []
    for i in grv["items"]:
        if i["status"] == "wait" and i["follow_up_date"]:
            dates.append((i["follow_up_date"], i["case_id"], "Insurer's 14 days to answer the grievance end"))
        for r in i["routes"]:
            key = "bima_bharosa" if r["name"] == escalation.BB else "ombudsman"
            if r.get("deadline") and r["eligible"] and not i["filed"].get(key):
                dates.append((r["deadline"], i["case_id"], f"Last day to file with the {r['name']}"))
            elif r.get("from") and not r["eligible"] and i["status"] != "wait":
                dates.append((r["from"], i["case_id"], f"{r['name']} complaint possible from this day"))
    dates = sorted(x for x in dates if x[0] >= today.isoformat())
    nd = dates[0] if dates else None
    return {"claims_total": len(rows), "audited": sum(1 for r in rows if r["audited"]), "underpaid_count": len(owed),
            "owed_total": round(sum(r["owed"] for r in owed), 2), "open_grievances": sum(1 for i in grv["items"] if i["status"] in OPEN),
            "next_deadline": {"case_id": nd[1], "date": nd[0], "days_left": (date.fromisoformat(nd[0]) - today).days, "what": nd[2]}
            if nd else None}


def portfolio_view() -> dict:
    return portfolio.portfolio(_cases_dir(), _outbox_dir())


def fanout():
    """docs/fanout.json written by scripts/measure_fanout.py (the user runs it; it costs model calls)."""
    data = _read_json(FANOUT) if FANOUT.is_file() else None
    return (200, data) if isinstance(data, dict) else (404, {"error": "not measured yet (run python scripts/measure_fanout.py --cases ...)"})


def grievances() -> dict:
    return escalation.open_grievances(_cases_dir(), _outbox_dir())


def insurer_reply(case_id: str, body: dict):
    from claimaudit.pipeline import run_case
    d = _server()._case_dir(case_id)
    if not d:
        return 404, {"error": "unknown case"}
    extra = set(body) - {"decision", "reply_date", "paid", "days_ago"}
    if extra:
        return 400, {"error": f"unexpected field(s): {', '.join(sorted(extra))}"}
    decision = body.get("decision")
    if decision not in escalation.DECISIONS:
        return 400, {"error": f"decision must be one of {', '.join(escalation.DECISIONS)}"}
    rd = body.get("reply_date")
    if rd is not None:
        if not isinstance(rd, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", rd):
            return 400, {"error": "reply_date must be YYYY-MM-DD"}
        try:
            rd = date.fromisoformat(rd)
        except ValueError:
            return 400, {"error": "reply_date is not a real date"}
    paid = body.get("paid", 0)
    if paid is None:
        paid = 0
    days_ago = body.get("days_ago")
    if not escalation.latest_grievance(_outbox_dir(), case_id):
        return 409, {"error": "no grievance has been filed for this case yet, so there is no reply to record"}
    try:
        reply = escalation.make_reply(_outbox_dir(), case_id, decision, paid=paid, days_ago=days_ago, reply_date=rd)
    except ValueError as e:
        return 400, {"error": str(e)}
    escalation.write_reply(d, reply)
    e = escalation.check_escalation(d, run_case(d))
    return 200, {"ok": True, "reply": reply, "escalation": e}


def upload_case(body: dict):
    """Save a new claim's input files as cases/<case_id>/, the same folder a person would make by hand (RUBRIC §1).

    Only the input files of the rubric are taken, under their fixed names; a saved audit, expected answer or override
    can never arrive this way. An existing claim is never replaced or added to. The contents are not checked here:
    a wrong or oversized file is the audit's to flag, so it is stored as given. The folder appears in one step
    (written under a hidden name, then renamed), so a half-written claim is never listed or audited."""
    cid, files = body.get("case_id"), body.get("files")
    if set(body) - {"case_id", "files"}:
        return 400, {"error": "send only case_id and files"}
    if not isinstance(cid, str) or not CASE.fullmatch(cid):
        return 400, {"error": "The claim name may use only letters, digits, - and _, up to 64 characters"}
    if not isinstance(files, list) or not files or len(files) > len(UPLOAD_NAMES):
        return 400, {"error": f"Choose 1 to {len(UPLOAD_NAMES)} files"}
    data, total = {}, 0
    for f in files:
        name = f.get("name") if isinstance(f, dict) else None
        text = f.get("data") if isinstance(f, dict) else None
        name = name.lower() if isinstance(name, str) else ""
        if name not in UPLOAD_NAMES:
            return 400, {"error": f"A claim takes only these files: {', '.join(UPLOAD_NAMES)}"}
        if name in data:
            return 400, {"error": f"{name} was sent twice"}
        try:
            data[name] = base64.b64decode(text, validate=True) if isinstance(text, str) else None
        except ValueError:
            data[name] = None
        if data[name] is None:
            return 400, {"error": f"{name} could not be read"}
        total += len(data[name])
    if total > MAX_UPLOAD_BYTES:
        return 413, {"error": f"These files are {total:,} bytes together; an upload takes at most {MAX_UPLOAD_BYTES:,}"}
    root = _cases_dir()
    tmp = root / f".upload-{secrets.token_hex(8)}"
    try:
        root.mkdir(parents=True, exist_ok=True)
        with UPLOAD_LOCK:
            # compared without case: Windows and macOS would treat "Judge-1" and "judge-1" as the same folder
            if cid.lower() in {p.name.lower() for p in root.iterdir()}:
                return 409, {"error": f"A claim named '{cid}' already exists. Choose another name."}
            tmp.mkdir()
            for name, raw in data.items():
                (tmp / name).write_bytes(raw)
            os.rename(tmp, root / cid)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)
        return 400, {"error": f"Couldn't save a claim named '{cid}'. Try another name."}
    return 201, {"case_id": cid, "files": sorted(data)}


def verify(body: dict):
    srv = _server()
    cid, text, kind = body.get("case_id"), body.get("text"), body.get("kind", "grievance")
    if not isinstance(cid, str) or not srv._case_dir(cid):
        return 404, {"error": "unknown case"}
    if not isinstance(text, str) or not text.strip():
        return 400, {"error": "text is required"}
    if len(text) > security.MAX_LETTER_CHARS * 2:
        return 413, {"error": "text too long"}
    if kind not in KINDS:
        return 400, {"error": f"kind must be one of {', '.join(KINDS)}"}
    if kind == "email":  # the email agent's draft: the same check its send tool applies (claimaudit/correspondence.py)
        from claimaudit import correspondence
        party = body.get("party") if body.get("party") in correspondence.PARTIES else "insurer"
        subject = body.get("subject") if isinstance(body.get("subject"), str) else None
        res, claim, pol = srv._context(srv._case_dir(cid))
        chk = correspondence.check(subject, text, res, claim, pol, party)
    else:
        chk = srv.verify_text(cid, text, kind)
    total = chk.get("figures_checked", 0)
    return 200, {**chk, "figures_total": total, "figures_ok": max(0, total - len(chk.get("bad_figures") or []))}


# ------------------------------------------------------------------------------------------------ what-if (hypothetical)
def what_if(body: dict):
    """POST /api/what-if {case_id, changes}: the what_if tool's result (engine re-run in memory; writes nothing)."""
    srv = _server()
    cid, changes = body.get("case_id"), body.get("changes")
    if not isinstance(cid, str) or not CASE.fullmatch(cid) or not srv._case_dir(cid):
        return 404, {"error": "unknown case"}
    if not isinstance(changes, dict) or not changes:
        return 400, {"error": "changes must be a non-empty object, e.g. {\"room_rent_per_day\": 3000}"}
    if len(json.dumps(changes, default=str)) > 4000:
        return 413, {"error": "changes too large"}
    out = srv.what_if(cid, changes)
    return (400 if "error" in out else 200), out


def room_limits(policy_id: str, query: str = ""):
    """GET /api/room-limits/{policy_id}[?sum_insured=…&case_id=…]: the room_limits tool's result."""
    srv = _server()
    q = parse_qs(query)
    si, cid = (q.get("sum_insured") or [None])[0], (q.get("case_id") or [None])[0]
    if cid is not None and (not CASE.fullmatch(cid) or not srv._case_dir(cid)):
        return 404, {"error": "unknown case"}
    if si is not None:
        try:
            si = float(si)
        except ValueError:
            return 400, {"error": "sum_insured must be a number"}
    out = srv.room_limits(policy_id, si, cid)
    if "error" in out:
        return (404 if out["error"].startswith("unknown policy") else 400), out
    return 200, out


# ------------------------------------------------------------------------------------------------ policy
def _clause(key: str, text: str) -> dict:
    m = re.match(r"\s*([A-Z][A-Z0-9-]*)\s*§\s*([\d.]+)\s*(.*)", text or "")
    if m:
        return {"section": m.group(1), "number": m.group(2), "title": CLAUSE_TITLE.get(key, key.replace("_", " ").capitalize()),
                "text": m.group(3).strip()}
    m = re.match(r"\s*(\S+\.pdf)\s+p\.(\d+)\s+line\s+(\d+):\s*\"?(.*?)\"?\s*$", text or "", re.S)
    if m:
        return {"section": f"{m.group(1)} p.{m.group(2)}", "number": f"line {m.group(3)}",
                "title": CLAUSE_TITLE.get(key, key.replace("_", " ").capitalize()), "text": " ".join(m.group(4).split())}
    return {"section": "", "number": "", "title": CLAUSE_TITLE.get(key, key.replace("_", " ").capitalize()), "text": " ".join(str(text).split())}


def _clauses(pol: dict) -> list[dict]:
    out, seen = [], set()

    def add(key, text):
        if not isinstance(text, str):
            return
        for part in re.split(r"\s+\|\s+(?=\S+\.pdf p\.\d+ line)", text):  # an imported rule can quote several lines
            if part.strip() and part not in seen:
                seen.add(part)
                out.append(_clause(key, part))

    for k, v in pol.items():
        if k.endswith("_clause"):
            add(k, v)
        elif isinstance(v, dict):
            if "clause" in v:
                add(k, v["clause"])
            for sub in v.values():
                if isinstance(sub, dict) and "clause" in sub:
                    add(k, sub["clause"])
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, dict) and "clause" in item:
                    add(k, item["clause"])

    def order(c):
        try:
            return (0, [int(x) for x in c["number"].split(".") if x])
        except ValueError:
            n = re.search(r"\d+", c["number"])
            return (1, [int(n.group())] if n else [0])
    return sorted(out, key=order)


def _wording_path(policy_id: str) -> Path | None:
    if not POLICY.fullmatch(policy_id or ""):
        return None
    root = WORDINGS.resolve()
    p = WORDINGS / f"{policy_id}.pdf"
    if not p.is_file() or p.is_symlink() or p.resolve().parent != root:
        return None
    return p


def policy(policy_id: str):
    from claimaudit import rights
    from claimaudit.policy import load_policy
    pol = load_policy(policy_id) if POLICY.fullmatch(policy_id or "") else None
    if not pol:
        return 404, {"error": f"unknown policy '{policy_id}'"}
    meta = plain._policy(policy_id) or {"name": pol.get("name"), "insurer": None}
    return 200, {"id": policy_id, "name": meta["name"], "insurer": meta["insurer"], "full_name": pol.get("name"),
                 "clauses": _clauses(pol), "wording_pdf": f"/api/policy/{policy_id}/pdf" if _wording_path(policy_id) else None,
                 "regulator_check": rights.conflicts(pol), "regulator_rules": rights.catalogue(pol)}


def rules(query: str = ""):
    """GET /api/rules[?policy_id=…]: every government rule the audit checks, with its issuer, reference, status and link,
    and the documents the escalation steps cite. With policy_id, each rule also says whether that policy conflicts."""
    from claimaudit import rights
    from claimaudit.policy import load_policy
    pid = (parse_qs(query).get("policy_id") or [None])[0]
    pol = None
    if pid is not None:
        pol = load_policy(pid) if POLICY.fullmatch(pid) else None
        if not pol:
            return 404, {"error": f"unknown policy '{pid}'"}
    return 200, {"regulator": rights.IRDAI, "rules": rights.catalogue(pol), "documents": rights.DOCUMENTS,
                 "note": "Links go to the issuing body's own publication where one was found; otherwise to the copy the "
                         "cited paragraph was checked against. A superseded circular is shown as history, not as a current rule."}


def policies() -> list[dict]:
    """GET /api/policies: every loaded rule pack (built-in and imported) with its display name, for the assistant."""
    from claimaudit import rights
    from claimaudit.policy import load_policy
    from claimaudit.whatif import policy_ids

    def cap(cfg) -> str:
        if not cfg:
            return "No limit"
        return f"{plain.rupees(cfg['fixed'])}/day" if "fixed" in cfg else f"{cfg['pct_of_si']:g}% of SI/day"

    def copay(rules) -> str:
        if not rules:
            return "None"
        c = rules[0]
        return f"{c['pct']:g}% from age {c['min_age']}" if c.get("min_age") else f"{c['pct']:g}% on every claim"

    out = []
    for pid in policy_ids():
        meta, pol = plain._policy(pid), load_policy(pid)
        if meta and pol:
            subs = pol.get("sub_limits") or []
            out.append({"id": pid, "name": meta["name"], "insurer": meta["insurer"], "wording_pdf": bool(_wording_path(pid)),
                        "room": cap(pol.get("room_cap")), "copay": copay(pol.get("copay")),
                        "sub_limits": len(subs) if isinstance(subs, (list, dict)) else 0,
                        "to_question": len(rights.conflicts(pol))})
    return out


def policy_pdf(policy_id: str):
    p = _wording_path(policy_id)
    if not p or p.stat().st_size > MAX_PDF:
        return 404, {"error": "no wording PDF for this policy"}
    return 200, Raw(p.read_bytes(), "application/pdf", {"Content-Disposition": f'inline; filename="{policy_id}.pdf"',
                                                         "X-Content-Type-Options": "nosniff"})


def bill_preview(case_id: str) -> tuple[int, dict]:
    """GET /api/bill-preview/{case_id}: the rows the server reads from bill.pdf, shown on the save approval. Read-only."""
    from claimaudit import server
    d = server._case_dir(case_id)
    if not d or not (d / "bill.pdf").exists() or server.security.file_too_large(d / "bill.pdf"):
        return 404, {"error": "no readable bill.pdf for this case"}
    try:
        parsed = server._parsed_pdf(d)
    except Exception:  # a broken PDF must not take the request thread down
        return 422, {"error": "bill.pdf could not be read"}
    keys = ("row", "date", "description", "qty", "rate", "amount")
    return 200, {"review_id": server._review_id(d, parsed), "rows": [{k: r.get(k) for k in keys} for r in parsed["rows"]]}


# ------------------------------------------------------------------------------------------------ TrueForge fallbacks
def _tool(tc) -> tuple[str, dict]:
    """(real tool name, parsed arguments) of a tool call; unwraps the deferred-loading call_tool wrapper."""
    fn = _g(tc, "function")
    name = _g(_g(tc, "tool_info"), "name") or _g(fn, "name") or ""
    raw = _g(fn, "arguments") or "{}"
    try:
        args = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except (ValueError, TypeError):
        args = {"_raw": str(raw)[:2000]}
    if (name == "call_tool" or _g(fn, "name") == "call_tool") and isinstance(args, dict):
        name = args.get("tool_name") or args.get("toolName") or args.get("name") or name
        inner = args.get("arguments", args.get("args", args.get("input", args.get("parameters", {}))))
        if isinstance(inner, str):
            try:
                inner = json.loads(inner)
            except ValueError:
                inner = {"_raw": inner[:2000]}
        args = inner if isinstance(inner, dict) else {"value": inner}
    return name, args if isinstance(args, dict) else {"value": args}


def _options(v) -> list[str]:
    """ask_user_question options -> plain labels (strings as sent by the model; {label|value|text} objects tolerated)."""
    out = []
    for o in v if isinstance(v, list) else []:
        label = o if isinstance(o, (str, int, float)) else (o.get("label") or o.get("value") or o.get("text")) if isinstance(o, dict) else None
        if label is not None and str(label).strip():
            out.append(str(label).strip()[:300])
    return out[:20]


def question_fields(args: dict) -> dict:
    """{question, options, multi} from ask_user_question's arguments. The real shape (TrueForge 0.188, seen live) is
    {"question": "...", "options": ["...", ...]}; a nested questions[0] and a multi-select flag are read if present."""
    a = args if isinstance(args, dict) else {}
    if isinstance(a.get("questions"), list) and a["questions"] and isinstance(a["questions"][0], dict):
        a = {**a["questions"][0], **{k: v for k, v in a.items() if k != "questions"}}
    q = a.get("question") or a.get("text") or a.get("prompt") or ""
    multi = next((a[k] for k in ("multi_select", "multiSelect", "multiple", "allow_multiple") if k in a), False)
    return {"question": str(q)[:2000], "options": _options(a.get("options") or a.get("choices")), "multi": multi is True}


def _turn_pending(tf, sid: str, turn_id: str) -> list[dict]:
    """Open items of one turn: approvals (tool.approval_required) and questions (tool.response_required, the
    ask_user_question tool), each until a user.tool_approval / user.tool_response / tool.response for it appears."""
    calls, asked, done = {}, [], set()
    for ev in _tf(lambda: list(islice(tf.sessions.list_turn_events(session_id=sid, turn_id=turn_id, order="asc"), 2000))):
        t = _g(ev, "type")
        if t == "model.message":
            for tc in _g(ev, "tool_calls") or []:
                calls[_g(tc, "id")] = tc
        elif t in ("tool.approval_required", "tool.response_required"):
            kind = "approval" if t == "tool.approval_required" else "question"
            for ref in _g(ev, "tool_calls") or []:
                asked.append((kind, _g(ref, "id"), _g(ev, "thread_id"), _g(ev, "created_at")))
        elif t in ("user.tool_approval", "tool.response", "user.tool_response"):
            done.add(_g(ev, "tool_call_id"))
    out, seen = [], set()
    for kind, tcid, thread, at in asked:
        if tcid in done or tcid in seen:
            continue
        seen.add(tcid)
        name, args = _tool(calls.get(tcid))
        item = {"kind": kind, "turn_id": turn_id, "thread_id": thread, "tool_call_id": tcid, "tool_name": name or (QUESTION_TOOL if kind == "question" else ""),
                "arguments": args, "created_at": _s(at)}
        if kind == "question":
            item.update(question_fields(args))
        out.append(item)
    return out


def pending(tf, sid: str) -> list[dict]:
    """Approvals and questions still open in a session (see _turn_pending), in turns that are paused."""
    out = []
    for t in _tf(lambda: list(islice(tf.sessions.list_turns(session_id=sid, limit=25), 100))):
        if str(_s(_g(_g(t, "state"), "status"))) == "paused":
            out += _turn_pending(tf, sid, _g(t, "id"))
    return out


def _session(s) -> dict:
    src = _g(s, "source")
    agent = _g(s, "agent")
    return {"id": _g(s, "id"), "title": _g(s, "title"), "created_at": _s(_g(s, "created_at")),
            "status": _s(_g(_g(_g(s, "last_turn_details"), "state"), "status")), "metadata": dict(_g(s, "metadata") or {}),
            "source": {"type": _s(_g(src, "type")), "schedule_id": _g(src, "id"), "run_id": _g(src, "run_id")} if src else None,
            "agent": _g(agent, "name") or _g(agent, "agent_name")}


def sessions(tf, limit: int) -> list[dict]:
    return [_session(s) for s in _tf(lambda: list(islice(tf.sessions.list(limit=min(limit, TF_PAGE)), limit)))]


def approval(tf, sid: str, body: dict):
    ids = {k: body.get(k) for k in ("turn_id", "thread_id", "tool_call_id")}
    bad = [k for k, v in ids.items() if not isinstance(v, str) or not EVENT_ID.fullmatch(v)]
    if bad:
        return 400, {"error": f"invalid {', '.join(bad)}"}
    allow = body.get("allow")
    if not isinstance(allow, bool):
        return 400, {"error": "allow must be true or false"}
    reason = body.get("reason")
    if reason is not None and (not isinstance(reason, str) or len(reason) > MAX_REASON):
        return 400, {"error": f"reason must be text of at most {MAX_REASON} characters"}
    trust = body.get("trust_minutes")
    if trust is not None:
        if not allow:
            return 400, {"error": "trust_minutes only goes with allow: true"}
        if isinstance(trust, bool) or not isinstance(trust, int) or not 1 <= trust <= TRUST_MAX_MINUTES:
            return 400, {"error": f"trust_minutes must be a whole number from 1 to {TRUST_MAX_MINUTES}"}
    open_now = [p for p in _turn_pending(tf, sid, ids["turn_id"]) if p["kind"] == "approval" and p["tool_call_id"] == ids["tool_call_id"]
                and p["thread_id"] == ids["thread_id"]]
    if not open_now:
        return 409, {"error": "this approval is no longer open (already answered, or not found)"}
    tool = open_now[0]["tool_name"]
    if trust is not None and tool not in TRUSTABLE:
        return 400, {"error": f"{KIND_LABEL.get(tool, tool)} can't be trusted for a while: letters and complaints are always asked "
                              "one by one. Approve this one on its own."}
    from trueforge_sdk import types as T
    out = {"ok": True, "allow": allow, "tool_name": tool}
    if trust is not None:  # TrueForge's approval policy: allow this tool in this session until expire_at, then ask again
        until = (datetime.now(timezone.utc) + timedelta(minutes=trust)).replace(microsecond=0)
        until_iso = until.isoformat().replace("+00:00", "Z")
        pol = T.UserToolApprovalPolicyMessage(policies=[T.ToolApprovalPolicyItem(
            server_name=connector_name(), name=tool, policy=T.ToolApprovalPolicyAllowSession(expire_at=until_iso))])
        try:
            _tf(lambda: tf.sessions.create_turn_events(session_id=sid, turn_id=ids["turn_id"], events=[pol]))
            out.update(trusted_until=until_iso)
        except TFError as e:  # the one-off approval below still goes through
            out.update(trusted_until=None, trust_error=e.msg)
    # The reason is kept as typed (an edited letter). With none, the field is left out: TrueForge 0.188 refuses
    # reason: null ("expected string, received null"), and a field passed as None is sent as null.
    why = reason.strip() if reason else ""
    decision = T.ApprovalAllow() if allow else T.ApprovalDeny(reason=why) if why else T.ApprovalDeny()
    ev = T.UserToolApprovalInputEvent(approval=decision, thread_id=ids["thread_id"], tool_call_id=ids["tool_call_id"])
    _tf(lambda: tf.sessions.create_turn_events(session_id=sid, turn_id=ids["turn_id"], events=[ev]))
    return 200, out


def answer(tf, sid: str, body: dict):
    """Answer the agent's open question (ask_user_question) with a user.tool_response."""
    ids = {k: body.get(k) for k in ("turn_id", "thread_id", "tool_call_id")}
    bad = [k for k, v in ids.items() if not isinstance(v, str) or not EVENT_ID.fullmatch(v)]
    if bad:
        return 400, {"error": f"invalid {', '.join(bad)}"}
    content = body.get("content")
    content = content.strip() if isinstance(content, str) else ""
    if not content or len(content) > MAX_ANSWER:
        return 400, {"error": f"content must be 1-{MAX_ANSWER} characters"}
    open_now = [p for p in _turn_pending(tf, sid, ids["turn_id"]) if p["kind"] == "question" and p["tool_call_id"] == ids["tool_call_id"]
                and p["thread_id"] == ids["thread_id"]]
    if not open_now:
        return 409, {"error": "this question is no longer open (already answered, or not found)"}
    from trueforge_sdk import types as T
    ev = T.UserToolResponseInputEvent(content=content, thread_id=ids["thread_id"], tool_call_id=ids["tool_call_id"])
    _tf(lambda: tf.sessions.create_turn_events(session_id=sid, turn_id=ids["turn_id"], events=[ev]))
    return 200, {"ok": True, "tool_call_id": ids["tool_call_id"], "content": content}


def connector_name() -> str:
    """The MCP server name the agents use (the approval policy is keyed by server name + tool name)."""
    return os.getenv("MCP_CONNECTOR_NAME", "claim-auditor-tools")


def message(tf, sid: str, body: dict):
    text = body.get("text")
    text = " ".join(text.split()) if isinstance(text, str) else ""
    if not text or len(text) > MAX_MESSAGE:
        return 400, {"error": f"text must be 1-{MAX_MESSAGE} characters"}
    inp = [{"type": "user.message", "content": [{"type": "text", "text": text}]}]
    t = _tf(lambda: tf.sessions.create_turn(session_id=sid, input=inp))
    turn = _g(t, "data", t)
    return 200, {"ok": True, "session_id": sid, "turn_id": _g(turn, "id"), "status": _s(_g(_g(turn, "state"), "status"))}


def _run(r) -> dict:
    return {"id": _g(r, "id"), "status": _s(_g(r, "status")), "scheduled_for": _s(_g(r, "scheduled_for")),
            "triggered_at": _s(_g(r, "triggered_at")), "session_id": _g(r, "session_id"), "reason": _g(r, "reason"),
            "created_at": _s(_g(r, "created_at"))}


def _runs(tf, schedule_id: str, limit: int = 10) -> list[dict]:
    runs = [_run(r) for r in _tf(lambda: list(islice(tf.schedules.list_runs(schedule_id=schedule_id, limit=min(limit, TF_PAGE)), limit)))]
    return sorted(runs, key=lambda r: str(r["created_at"] or ""), reverse=True)


def _schedule_by_name(tf, name: str):
    found = [s for s in _tf(lambda: list(islice(tf.schedules.list(limit=TF_PAGE), 500))) if _g(s, "name") == name]
    if not found:
        raise TFError(404, f"no schedule named '{name}' (run python scripts/setup_agent.py --schedule)")
    return found[0]


def schedules(tf) -> list[dict]:
    out = []
    for s in _tf(lambda: list(islice(tf.schedules.list(limit=TF_PAGE), 500))):
        m = _g(s, "manifest")
        try:
            runs = _runs(tf, _g(s, "id"), 5)
        except TFError:
            runs = []
        out.append({"id": _g(s, "id"), "name": _s(_g(s, "name")), "agent": _s(_g(s, "agent_name")), "cron": _s(_g(m, "cron")),
                    "timezone": _s(_g(m, "timezone")), "task": _g(m, "task"), "status": _s(_g(m, "status")),
                    "last_run": runs[0] if runs else None})
    return out


def run_schedule(tf, name: str):
    s = _schedule_by_name(tf, name)
    r = _tf(lambda: tf.schedules.create_run(schedule_id=_g(s, "id")))
    return 200, {"ok": True, "schedule": name, "run": _run(_g(r, "data", r))}


def schedule_runs(tf, name: str) -> list[dict]:
    return _runs(tf, _g(_schedule_by_name(tf, name), "id"), 20)


def approvals(tf, limit: int = 20) -> list[dict]:
    out = []
    for s in sessions(tf, limit):
        if s["status"] not in ("paused", None):
            continue
        try:
            items = pending(tf, s["id"])
        except TFError:
            continue
        for p in items:
            cid = s["metadata"].get("case_id") or (p["arguments"] or {}).get("case_id")
            label = "Question" if p["kind"] == "question" else KIND_LABEL.get(p["tool_name"], (p["tool_name"] or "Action").replace("_", " ").capitalize())
            if p["tool_name"] == "send_email":  # say which party, as "Email to hospital" does for a document request
                party = str((p["arguments"] or {}).get("party") or "").lower()
                label = "Email to hospital" if "hospital" in party or "billing" in party else "Email to insurer"
            out.append({**p, "case_id": cid if isinstance(cid, str) and CASE.fullmatch(cid) else None,
                        "kind_label": label,
                        "trustable": p["kind"] == "approval" and p["tool_name"] in TRUSTABLE,
                        "session_id": s["id"], "session_title": s["title"],
                        "from_schedule": bool(s["source"]), "schedule_run_id": (s["source"] or {}).get("run_id")})
    return sorted(out, key=lambda a: str(a["created_at"] or ""), reverse=True)


# ------------------------------------------------------------------------------------------------ routing
def _limit(query: str, default: int = 20) -> int:
    try:
        return max(1, min(50, int(parse_qs(query).get("limit", [default])[0])))
    except (ValueError, TypeError):
        return default


def route_get(path: str, query: str = ""):
    """(status, body) for a GET this module serves, or None."""
    try:
        if path == "/api/overview":
            return 200, overview()
        if path == "/api/claims":
            return 200, claims()
        if path == "/api/grievances":
            return 200, grievances()
        if path == "/api/portfolio":
            return 200, portfolio_view()
        if path == "/api/fanout":
            return fanout()
        m = re.fullmatch(r"/api/bill-preview/([A-Za-z0-9_-]{1,64})", path)
        if m:
            return bill_preview(m.group(1))
        if path == "/api/policies":
            return 200, policies()
        if path == "/api/rules":
            return rules(query)
        m = re.fullmatch(r"/api/policy/([^/]+)/pdf", path)
        if m:
            return policy_pdf(m.group(1)) if POLICY.fullmatch(m.group(1)) else (404, {"error": "unknown policy"})
        m = re.fullmatch(r"/api/policy/([^/]+)", path)
        if m:
            return policy(m.group(1)) if POLICY.fullmatch(m.group(1)) else (404, {"error": "unknown policy"})
        m = re.fullmatch(r"/api/room-limits/([^/]+)", path)
        if m:
            return room_limits(m.group(1), query) if POLICY.fullmatch(m.group(1)) else (404, {"error": "unknown policy"})
        if path == "/api/sessions":
            return 200, sessions(tf_client(), _limit(query))
        m = re.fullmatch(r"/api/sessions/([^/]+)/pending", path)
        if m:
            return (200, pending(tf_client(), m.group(1))) if SID.fullmatch(m.group(1)) else (400, {"error": "invalid session id"})
        if path == "/api/schedules":
            return 200, schedules(tf_client())
        m = re.fullmatch(r"/api/schedules/([^/]+)/runs", path)
        if m:
            return (200, schedule_runs(tf_client(), m.group(1))) if SCHEDULE.fullmatch(m.group(1)) else (400, {"error": "invalid schedule name"})
        if path == "/api/approvals":
            return 200, approvals(tf_client(), _limit(query))
    except TFError as e:
        return e.code, {"error": e.msg}
    return None


def route_post(path: str, body: dict):
    """(status, body) for a POST this module serves, or None."""
    if not isinstance(body, dict):
        return 400, {"error": "send a JSON object"}
    try:
        if path == "/api/cases":
            return upload_case(body)
        m = re.fullmatch(r"/api/cases/([^/]+)/insurer-reply", path)
        if m:
            return insurer_reply(m.group(1), body) if CASE.fullmatch(m.group(1)) else (404, {"error": "unknown case"})
        if path == "/api/verify":
            return verify(body)
        if path == "/api/what-if":
            return what_if(body)
        m = re.fullmatch(r"/api/sessions/([^/]+)/(approval|messages|answer)", path)
        if m:
            if not SID.fullmatch(m.group(1)):
                return 400, {"error": "invalid session id"}
            return {"approval": approval, "messages": message, "answer": answer}[m.group(2)](tf_client(), m.group(1), body)
        m = re.fullmatch(r"/api/schedules/([^/]+)/run", path)
        if m:
            return run_schedule(tf_client(), m.group(1)) if SCHEDULE.fullmatch(m.group(1)) else (400, {"error": "invalid schedule name"})
    except TFError as e:
        return e.code, {"error": e.msg}
    return None
