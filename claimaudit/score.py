"""Score the test set: python -m claimaudit.score [--cases tests/cases] [--e2e CASE_ID ...]

Default mode runs the same tool pipeline the agent uses (PDF: read -> validate -> save; then audit) and compares with
expected.json. --e2e runs the named cases through a real TrueForge session (auto-approving gated tools) and checks the
audit.json the agent's audit_claim call wrote."""
import argparse
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from claimaudit import pdfbill, textcheck
from claimaudit.escalation import check_escalation
from claimaudit.pipeline import run_case
from claimaudit.policy import load_policy
from claimaudit.loader import load_case

TOL = 0.005


def run_pipeline(case_dir: Path) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp) / case_dir.name
        shutil.copytree(case_dir, d, ignore=shutil.ignore_patterns("expected.json", "audit.json", "bill.extracted.csv", "bill.extracted.json"))
        if (d / "estimate.json").exists():
            from claimaudit.estimate import estimate
            est = estimate(d)
            return {"status": est["status"], "recommended_action": "none" if est["status"] == "ok" else "human_review",
                    "flags": est.get("flags", []) if est["status"] != "ok" else [], "summary": {}, "missing_documents": [], "estimate": est}
        if (d / "overrides.offline.json").exists():  # the scripted human answer (see expected.json "answers")
            (d / "overrides.offline.json").rename(d / "overrides.json")
        if (d / "bill.pdf").exists() and not (d / "bill.csv").exists():
            parsed = pdfbill.read_bill_pdf(d / "bill.pdf")
            problems = pdfbill.validate_rows(parsed["rows"], parsed["stated_total"], parsed.get('error'))
            if problems:
                return {"status": "stopped", "recommended_action": "human_review", "flags": problems, "summary": {}, "missing_documents": []}
            pdfbill.save_bill_csv(d, parsed["rows"], pdf_digest=parsed["pdf_digest"])
        res = run_case(d)
        if (d / "insurer_reply.json").exists():
            res["escalation"] = check_escalation(d, res, outbox_dir=d)
        return res


def compare(res: dict, exp: dict) -> list[str]:
    errs = []
    if res["status"] != exp["status"]:
        errs.append(f"status {res['status']} != {exp['status']}")
    if res["recommended_action"] != exp["action"]:
        errs.append(f"action {res['recommended_action']} != {exp['action']}")
    for k in ("payable", "shortfall"):
        if k in exp:
            got = res["summary"].get(k, {}).get("value")
            if got is None or abs(got - exp[k]) > TOL:
                errs.append(f"{k} {got} != {exp[k]}")
    if "payable_as_written" in exp:
        got = res["summary"].get("payable_as_written", res["summary"].get("payable", {})).get("value")
        if got is None or abs(got - exp["payable_as_written"]) > TOL:
            errs.append(f"payable_as_written {got} != {exp['payable_as_written']}")
    got_flags = sorted(f["flag"] for f in res["flags"])
    if got_flags != sorted(exp["flags"]) and not (exp["status"] == "stopped" and set(exp["flags"]) <= set(got_flags)):
        errs.append(f"flags {got_flags} != {sorted(exp['flags'])}")
    if "rebuttal" in exp:
        rb, want = res.get("rebuttal") or {}, exp["rebuttal"]
        got = {str(l["bill_row"]): l["verdict"] for l in rb.get("lines", []) if l["bill_row"] is not None}
        for row, v in want.get("verdicts", {}).items():
            if got.get(row) != v:
                errs.append(f"letter row {row}: {got.get(row)} != {v}")
        if abs((rb.get("disputed_total") or 0) - want.get("disputed_total", 0)) > TOL:
            errs.append(f"disputed_total {rb.get('disputed_total')} != {want.get('disputed_total')}")
        if sorted(f["flag"] for f in rb.get("flags", [])) != sorted(want.get("flags", [])):
            errs.append(f"letter flags {[f['flag'] for f in rb.get('flags', [])]} != {want.get('flags')}")
    if "escalation" in exp and "escalation" not in res:
        errs.append("missing escalation result")
    if "escalation" in exp and "escalation" in res:
        e, want = res["escalation"], exp["escalation"]
        if e.get("status") != want["status"]:
            errs.append(f"escalation {e.get('status')} != {want['status']}")
        if "remaining" in want and abs((e.get("remaining") or 0) - want["remaining"]) > TOL:
            errs.append(f"remaining {e.get('remaining')} != {want['remaining']}")
        if "deadline" in want:
            omb = next((r for r in e.get("routes", []) if r["name"] == "Insurance Ombudsman"), {})
            if omb.get("deadline") != want["deadline"]:
                errs.append(f"ombudsman deadline {omb.get('deadline')} != {want['deadline']}")
    if "estimate" in exp:
        e, want = res.get("estimate") or {}, exp["estimate"]
        got = {"insurer_covers": e.get("insurer_covers"), "you_pay": e.get("you_pay"),
               "what_if_saving": (e.get("what_if") or {}).get("saving")}
        for k, v in want.items():
            if got.get(k) is None or abs(got[k] - v) > TOL:
                errs.append(f"estimate {k} {got.get(k)} != {v}")
    if "missing_documents" in exp and sorted(res["missing_documents"]) != sorted(exp["missing_documents"]):
        errs.append(f"missing_documents {res['missing_documents']} != {exp['missing_documents']}")
    if "lines" in exp:  # {"<row>": admissible}: the hand-worked amount allowed on each bill row, not only the total
        got = {str(l["row"]): l["admissible"] for l in res.get("lines") or []}
        for row, want in exp["lines"].items():
            if got.get(str(row)) is None or abs(got[str(row)] - want) > TOL:
                errs.append(f"row {row} admissible {got.get(str(row))} != {want}")
    if "flag_rows" in exp:  # {"FLAG": [rows]}: which bill row each row-level flag points at
        for flag, rows in exp["flag_rows"].items():
            got = sorted(f.get("row") or _row_of(f) for f in res["flags"] if f["flag"] == flag)
            if got != sorted(rows):
                errs.append(f"{flag} rows {got} != {sorted(rows)}")
    return errs


def _row_of(flag: dict) -> int | None:
    import re
    m = re.match(r"row (\d+)", flag.get("detail") or "")
    return int(m.group(1)) if m else None


def score(cases_dir: Path) -> int:
    dirs = sorted(d for d in cases_dir.iterdir() if (d / "expected.json").exists())
    if not dirs:
        print("No scenarios found")
        return 1
    passed = 0
    for d in dirs:
        exp = json.loads((d / "expected.json").read_text(encoding="utf-8"))
        errs = compare(run_pipeline(d), exp)
        passed += not errs
        print(f"{'PASS' if not errs else 'FAIL'}  {d.name}" + ("" if not errs else "  -> " + "; ".join(errs)))
    print(f"\nScore: {passed}/{len(dirs)}")
    return 0 if passed == len(dirs) else 1


def _answer(arguments, script: dict) -> tuple[str, str]:
    """Pick a scripted answer for an ask_user_question call: first script key found in the question wins,
    matched to the option that starts with the scripted value; otherwise the 'Stop'/'Deny' option."""
    try:
        args = json.loads(arguments or "{}")
    except json.JSONDecodeError:
        args = {}
    q, opts = str(args.get("question", "")), [str(o) for o in args.get("options") or []]
    for key, want in script.items():
        if key.lower() in q.lower():
            return q, next((o for o in opts if o.lower().startswith(want.lower())), want)
    return q, next((o for o in opts if o.lower().startswith(("stop", "deny", "no"))), opts[-1] if opts else "Stop")


def _final_message(tf, sid) -> str:
    """The agent's last plain message in the main thread (streamed text arrives as deltas; read the stored events)."""
    final = ""
    for t in tf.sessions.list_turns(session_id=sid):
        for ev in tf.sessions.list_turn_events(session_id=sid, turn_id=t.id, order="asc"):
            if ev.type == "model.message" and ev.thread_id == "main" and ev.content and not ev.tool_calls:
                final = ev.content if isinstance(ev.content, str) else " ".join(getattr(c, "text", "") or "" for c in ev.content)
    return final


def check_chat(text, audit, case_dir):
    """Check numeric evidence available in the session, without broadening the filing gate."""
    case = load_case(case_dir)
    evidence = dict(audit)
    figures = []
    rows = case["rows"]
    if not rows and (case_dir / "bill.pdf").exists():
        parsed = pdfbill.read_bill_pdf(case_dir / "bill.pdf")
        rows = parsed["rows"]
        if rows and parsed["stated_total"] is not None and all(r["amount"] is not None for r in rows):
            total = sum(r["amount"] for r in rows)
            figures.extend([total, parsed["stated_total"], abs(total - parsed["stated_total"])])
    summary = audit.get("summary", {})
    policy = load_policy(case["claim"].get("policy_id"))
    # Only explanation checks may use a non-binding cap or a rejected letter's arithmetic.
    if policy and "sublimit_applied" in summary:
        sub = policy["sub_limits"].get(case["claim"].get("procedure"))
        if sub:
            figures.append(float(sub["amount"]))
    for flag in audit.get("flags", []):
        if flag["flag"] == "TOTAL_MISMATCH":
            figures.extend(flag[k] for k in ("row_total", "bill_discrepancy") if k in flag)
        if flag["flag"] == "SETTLEMENT_TOTAL_MISMATCH":
            figures.extend(flag[k] for k in ("calculated_net", "letter_paid") if k in flag)
    if "copay_amount" in summary and "sublimit_applied" in summary:
        figures.append(summary["sublimit_applied"]["value"] - summary["copay_amount"]["value"])
    for row in rows:
        figures.extend([row.get("rate"), row.get("amount")])
    categories = {}
    proportional = 0
    for line in audit.get("lines", []):
        totals = categories.setdefault(line["category"], [0, 0])
        totals[0] += line["billed"]
        totals[1] += line["admissible"]
        if line["reason"].startswith("proportionate deduction:"):
            proportional += line["deduction"]
    figures.extend(categories.values())
    figures.append(round(proportional, 2))
    if (case_dir / "insurer_reply.json").exists():
        evidence["escalation"] = check_escalation(case_dir, audit)
    evidence["chat_values"] = figures
    # A reconciliation tolerance is not a claim amount. Do not exempt ₹1 in general.
    shortfall = summary.get("shortfall", {}).get("value")
    if shortfall is not None and abs(shortfall) <= 1:
        text = re.sub(r"\bmatches the policy(?: calculation)? \(?within ₹1(?!\w|[.,]\d)", "", text, flags=re.I)
    # A stopped report can quote malformed counts verbatim. Match only the
    # corresponding field diagnostic, not the same number elsewhere in prose.
    for flag in audit.get("flags", []):
        detail = flag.get("detail", "")
        match = re.fullmatch(r"claim\.json field '(room_days|icu_days|patient_age)' invalid: '(₹[0-9]+)'", detail)
        if flag["flag"] == "MISSING_FIELD" and match:
            field, value = match.groups()
            name = field.replace("_", r"\\?_")
            text = re.sub(rf"\bfield '?{name}'? (?:is )?invalid(?::| because it is) '{value}'", "", text)
    return textcheck.check_text(text, evidence, "explanation", case["claim"], policy)


def check_audit_blocks(final: str, audit: dict, case_id: str) -> list[str]:
    """Numeric accuracy alone cannot catch a missing card or a rewritten evidence table."""
    from claimaudit.server import audit_response

    expected = audit_response(audit, case_id)
    card, report = expected["card"].strip(), expected["report"].strip()
    errors = []
    if card not in final:
        errors.append("missing or modified audit card")
    if report not in final:
        errors.append("missing or modified audit report")
    if not errors and final.index(report) < final.index(card):
        errors.append("audit report precedes card")
    return errors


def e2e(case_ids: list[str], cases_dir: Path) -> int:
    import os
    from scripts.setup_agent import load_env
    from trueforge_sdk import TrueForge
    load_env()
    tf = TrueForge(base_url=os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790"), token=os.getenv("TRUEFORGE_TOKEN") or None, timeout=600)
    live = Path(os.getenv("CASES_DIR", "cases"))
    passed = 0
    box = Path(os.getenv("OUTBOX_DIR", "outbox"))
    from uuid import uuid4
    for fixture in case_ids:
        if fixture not in {d.name for d in cases_dir.iterdir() if (d / "expected.json").exists()}:
            raise ValueError(f"Unknown fixture {fixture}")
        cid = f"replay-{uuid4().hex[:12]}"
        shutil.copytree(cases_dir / fixture, live / cid, ignore=shutil.ignore_patterns("expected.json", "audit.json", "overrides.offline.json"))
        started = time.monotonic()
        sid = tf.sessions.create(agent={"name": "claim-auditor"}).data.id
        verb = "Estimate before admission" if (cases_dir / fixture / "estimate.json").exists() else "Audit claim"
        turn_input = [{"type": "user.message", "content": [{"type": "text", "text": f"{verb} {cid}"}]}]
        exp = json.loads((cases_dir / fixture / "expected.json").read_text(encoding="utf-8"))
        approvals, questions, turn_error, tokens, turn_id, last_id, calls = 0, [], None, 0, None, None, {}
        while True:
            pending, asks, status = [], [], None
            stream = tf.sessions.create_turn_stream(session_id=sid, input=turn_input) if turn_input else sub
            with stream as s:
                for ev in s:
                    last_id = ev.id
                    if ev.type == "turn.created":
                        turn_id = ev.turn_id
                    if ev.type == "model.message" and ev.tool_calls:
                        for c in ev.tool_calls:
                            calls[c.id] = c.function.arguments
                    if ev.type == "tool.approval_required":
                        pending += [(ev.thread_id, c.id) for c in ev.tool_calls]
                    if ev.type == "tool.response_required":
                        asks += [(ev.thread_id, c.id) for c in ev.tool_calls]
                    if ev.type == "turn.done":
                        if ev.state.status == "error":
                            turn_error = ev.state.message
                        m = getattr(ev.state, "metrics", None)
                        tokens += ((m.total_input_tokens or 0) + (m.total_output_tokens or 0)) if m else 0
                    if ev.type in ("turn.update", "turn.done"):
                        status = ev.state.status
                        if status != "running":
                            break
            if status != "paused" or not (pending or asks):
                break
            approvals += len(pending)
            events = [{"type": "user.tool_approval", "thread_id": t, "tool_call_id": c, "approval": {"status": "allow"}} for t, c in pending]
            if any(c not in calls for _, c in asks):  # streamed messages arrive as deltas; read the merged ones
                for ev in tf.sessions.list_turn_events(session_id=sid, turn_id=turn_id, order="asc"):
                    if ev.type == "model.message" and ev.tool_calls:
                        calls.update({tc.id: tc.function.arguments for tc in ev.tool_calls})
            for t, c in asks:
                q, answer = _answer(calls.get(c), exp.get("answers", {}))
                questions.append(f"{q} -> {answer}")
                events.append({"type": "user.tool_response", "thread_id": t, "tool_call_id": c, "content": answer})
            sub = tf.sessions.subscribe_to_turn(session_id=sid, turn_id=turn_id, after_event_id=last_id, request_options={"timeout_in_seconds": 600})
            tf.sessions.create_turn_events(session_id=sid, turn_id=turn_id, events=events)
            turn_input = None
        audit_file = live / cid / "audit.json"
        chat = ""
        if turn_error:
            errs = [f"turn error: {turn_error}"]
        elif "estimate" in exp:  # no audit.json for an estimate: check the agent's final answer carries the engine's figure
            from claimaudit.report import inr
            final = _final_message(tf, sid)
            want_pay = inr(float(exp["estimate"]["you_pay"]))
            errs = [] if want_pay in final else [f"final answer does not show you_pay {want_pay}"]
        elif not audit_file.exists():
            errs = ["missing persisted audit result"]
        else:
            audit = json.loads(audit_file.read_text(encoding="utf-8"))
            errs = compare(audit, exp.get("after_answer", exp))
            if exp.get("answers") and not questions:
                errs.append("required human question was skipped")
            # the chat is only prompt-checked, so measure it: every rupee figure in the final answer must come from the audit
            final = _final_message(tf, sid)
            if not final.strip():
                errs.append("empty final response")
            elif exp.get("action") != "escalate":
                errs.extend(check_audit_blocks(final, audit, cid))
            chk = check_chat(final, audit, live / cid)
            chat = f" marked_figures={chk['figures_checked']} unsupported={len(chk['bad_figures'])}"
            if chk["bad_figures"]:
                errs.append(f"final answer has figures not in the audit: {chk['bad_figures']}")
        # approvals the human should have been asked for: PDF save (if input is valid) + the recommended action
        want = exp.get("approvals") if "approvals" in exp else (exp["action"] in ("grievance", "document_request")) + ((cases_dir / fixture / "bill.pdf").exists() and exp["status"] == "ok")
        if not turn_error and approvals != want:
            errs.append(f"approval requests {approvals} != expected {want}")
        sent = [f.name for f in box.glob(f"*/*-{cid}-*.json")] if box.exists() else []
        if exp["action"] in ("grievance", "document_request") and len(sent) != 1:
            errs.append(f"expected exactly one mock filing, found {len(sent)}")
        if (exp.get("no_outbox") or exp["action"] == "none") and sent:
            errs.append(f"must send nothing, but the outbox has {sent}")
        if questions and not exp.get("answers"):
            errs.append(f"unexpected question(s): {questions}")
        passed += not errs
        shutil.rmtree(live / cid, ignore_errors=True)
        print(f"{'PASS' if not errs else 'FAIL'}  {fixture} ({cid})  session={sid} approvals={approvals} seconds={time.monotonic()-started:.1f} tokens={tokens}{chat}" + ("" if not errs else "  -> " + "; ".join(errs)))
    print(f"\nE2E score: {passed}/{len(case_ids)}")
    return 0 if passed == len(case_ids) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="tests/cases")
    ap.add_argument("--e2e", nargs="+", metavar="CASE_ID")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    sys.exit(e2e(a.e2e, Path(a.cases)) if a.e2e else score(Path(a.cases)))


if __name__ == "__main__":
    main()
