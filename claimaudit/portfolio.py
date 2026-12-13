"""Portfolio view over many claims: the batch row each batch sub-agent returns, the counts and the one-line headline
("36 claims · ₹X underpaid in total · 7 need documents · 3 stopped").

Deterministic and model-free. Every figure is copied from, or summed over, engine results (pipeline.run_case);
the model never adds anything up.
"""
from pathlib import Path

from claimaudit import plain

TOL = plain.TOL

# The fixed reply format of a batch sub-agent (D12). TrueForge 0.188 cannot attach a response_format to a dynamic
# sub-agent (create_sub_agent only takes name, input and model), so the MCP tool `audit_row` returns exactly this
# object and the sub-agent copies it. Kept here as a JSON schema so tests (and any future sub-agent spec) use one shape.
NUM = {"type": ["number", "null"]}
ROW_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["case_id", "status", "recommended_action", "payable", "insurer_paid", "shortfall", "disputed_total", "flags"],
    "properties": {
        "case_id": {"type": "string"},
        "status": {"type": "string"},
        "recommended_action": {"type": ["string", "null"]},
        "payable": NUM, "insurer_paid": NUM, "shortfall": NUM, "disputed_total": NUM,
        "flags": {"type": "array", "items": {"type": "string"}},
    },
}


def _v(res: dict, key: str):
    return ((res.get("summary") or {}).get(key) or {}).get("value")


def row(case_id: str, res: dict) -> dict:
    """The batch row (ROW_SCHEMA) of one engine result."""
    ok = res.get("status") == "ok"
    return {"case_id": case_id, "status": res.get("status"), "recommended_action": res.get("recommended_action"),
            "payable": _v(res, "payable") if ok else None, "insurer_paid": _v(res, "insurer_paid") if ok else None,
            "shortfall": _v(res, "shortfall") if ok else None, "disputed_total": (res.get("rebuttal") or {}).get("disputed_total"),
            "flags": [f["flag"] for f in res.get("flags") or []]}


def schema_errors(obj, schema: dict = ROW_SCHEMA) -> list[str]:
    """A small JSON-schema check (object / string / number / null / array) for ROW_SCHEMA-like schemas."""
    def ok_type(v, t):
        ts = t if isinstance(t, list) else [t]
        return any({"string": isinstance(v, str), "null": v is None, "array": isinstance(v, list), "object": isinstance(v, dict),
                    "number": isinstance(v, (int, float)) and not isinstance(v, bool)}[x] for x in ts)
    if not isinstance(obj, dict):
        return ["not an object"]
    errs = [f"missing {k}" for k in schema["required"] if k not in obj]
    if schema.get("additionalProperties") is False:
        errs += [f"unexpected {k}" for k in obj if k not in schema["properties"]]
    for k, spec in schema["properties"].items():
        if k in obj and not ok_type(obj[k], spec["type"]):
            errs.append(f"{k}: wrong type")
        elif k in obj and spec["type"] == "array":
            errs += [f"{k}[{i}]: wrong type" for i, x in enumerate(obj[k]) if not ok_type(x, spec["items"]["type"])]
    return errs


def counts(results: list[tuple[str, dict]]) -> dict:
    """Counts over (case_id, engine result) pairs, by the same verdict as plain.py and /api/overview: owed_total = sum of
    the engine's shortfalls of the 'underpaid' claims (a claim still missing documents is counted under need_documents)."""
    owed = [_v(r, "shortfall") for _, r in results if r.get("status") == "ok" and plain._verdict(r) == "underpaid"]
    return {"claims": len(results), "underpaid_count": len(owed), "owed_total": round(sum(owed), 2),
            "need_documents": sum(1 for _, r in results if r.get("status") == "ok" and r.get("recommended_action") == "document_request"),
            "stopped": sum(1 for _, r in results if r.get("status") != "ok")}


def headline(c: dict) -> str:
    n = c["claims"]
    parts = [f"{n} claim{'s' if n != 1 else ''}", f"{plain.rupees(c['owed_total'])} underpaid in total",
             f"{c['need_documents']} need{'s' if c['need_documents'] == 1 else ''} documents", f"{c['stopped']} stopped"]
    return " · ".join(parts)


def portfolio(cases_dir, outbox_dir) -> dict:
    """GET /api/portfolio: every claim case re-run through the engine (read-only: audit.json is not written)."""
    from claimaudit import escalation, server
    from claimaudit.pipeline import run_case
    results, rows, audited = [], [], 0
    for c in server.list_cases():
        cid = c["case_id"]
        d = server._case_dir(cid)
        if not d or c["bill"].startswith("estimate"):
            continue  # a pre-admission estimate is not a claim
        audited += 1 if c["audited"] else 0
        try:
            res = run_case(d)
        except Exception as e:  # one broken folder must not hide the others
            rows.append({"case_id": cid, "verdict": "error", "owed": None, "next_step": f"Fix the case files ({str(e)[:80]})"})
            results.append((cid, {"status": "error", "flags": []}))
            continue
        results.append((cid, res))
        verdict = plain._verdict(res)
        sf = _v(res, "shortfall")
        g = escalation.latest_grievance(outbox_dir, cid)
        nxt = plain._next(cid, res, verdict, {"owed": sf if res.get("status") == "ok" and (sf or 0) > TOL else 0}, g["reference"] if g else None)
        rows.append({"case_id": cid, "verdict": verdict,
                     "owed": round(sf, 2) if res.get("status") == "ok" and sf is not None and sf > TOL else (0.0 if res.get("status") == "ok" else None),
                     "next_step": nxt[0]["label"] if nxt else None})
    c = counts(results)
    return {"claims": c["claims"], "audited": audited, "underpaid_count": c["underpaid_count"], "owed_total": c["owed_total"],
            "need_documents": c["need_documents"], "stopped": c["stopped"], "headline": headline(c), "rows": rows}
