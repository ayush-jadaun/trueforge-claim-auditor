"""General questions, answered deterministically: explain(topic) from policies/glossary.yaml and search_policy(policy, query)
over a policy's own clauses (rule pack + wording PDF text). Sources are only what this repository already holds:
regulator rules (policies/regulator_rules.yaml via rights.rule_ref), escalation citations (claimaudit/escalation.py) and
the policy's clause text. Nothing here computes a rupee figure.
"""
import difflib
import re
from functools import cache, lru_cache
from pathlib import Path

import yaml

from claimaudit import escalation, guidance, rights
from claimaudit.policy import POLICY_DIR, load_policy
from claimaudit.whatif import WhatIfError, policy_ids

WORDINGS = POLICY_DIR / "wordings"
STOP = {"what", "whats", "is", "a", "an", "the", "does", "do", "mean", "means", "meaning", "how", "my", "me", "of", "in", "on",
        "for", "to", "about", "explain", "tell", "and", "or", "it", "this", "that", "work", "works", "please", "define", "i",
        "can", "you", "policy", "insurance", "health", "rule", "rules", "under", "with", "are", "why", "which", "should", "get"}
CLAUSE_START = re.compile(r"^\s*(?:\d+(?:\.\d+)+|[A-Z](?:\(\w+\))?)\s+")
MAX_QUERY = 200


def _norm(s) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).split())


def _tokens(s) -> list[str]:
    return [t for t in _norm(s).split() if t not in STOP]


@cache
def topics() -> dict:
    return yaml.safe_load((POLICY_DIR / "glossary.yaml").read_text(encoding="utf-8"))["topics"]


def _names() -> dict[str, str]:
    """normalised name/alias -> topic id."""
    out = {}
    for tid, t in topics().items():
        for n in [tid.replace("_", " "), t["title"], *(t.get("aliases") or [])]:
            out.setdefault(_norm(n), tid)
    return out


def match(query) -> str | None:
    """The best topic id for a free-text query, or None. Exact name -> alias inside the query -> close spelling -> words."""
    q = _norm(query)
    if not q:
        return None
    names = _names()
    if q in names:
        return names[q]
    inside = [(len(n), tid) for n, tid in names.items() if len(n) >= 2 and re.search(rf"\b{re.escape(n)}\b", q)]
    if inside:
        return max(inside)[1]
    core = " ".join(_tokens(q))
    if core in names:
        return names[core]
    close = difflib.get_close_matches(core or q, list(names), n=1, cutoff=0.8)
    if close:
        return names[close[0]]
    qt = set(_tokens(q))
    best, score = None, 0.0
    for n, tid in names.items():
        nt = set(_tokens(n))
        if qt and nt:
            s = len(qt & nt) / len(qt | nt)
            if s > score:
                best, score = tid, s
    return best if score >= 0.5 else None


def _clauses_of(pol: dict, fields: list[str]) -> list[dict]:
    out = []
    for f in fields:
        v = pol.get(f)
        texts = []
        if isinstance(v, str):
            texts = [v]
        elif isinstance(v, dict):
            texts = [v["clause"]] if "clause" in v else [x["clause"] for x in v.values() if isinstance(x, dict) and "clause" in x]
        elif isinstance(v, list):
            texts = [x["clause"] for x in v if isinstance(x, dict) and "clause" in x]
        for t in texts:
            for part in re.split(r"\s+\|\s+(?=\S+\.pdf p\.\d+ line)", t):
                if part.strip() and not any(c["clause"] == part for c in out):
                    out.append({"field": f, "clause": part.strip()})
    if fields and not out:
        out.append({"field": fields[0], "clause": f"this policy has no {fields[0].replace('_clause', '').replace('_', ' ')} clause"})
    return out


def topic_list() -> list[dict]:
    return [{"topic": tid, "title": t["title"]} for tid, t in topics().items()]


def explain(topic, policy_id=None) -> dict:
    if not isinstance(topic, str) or not topic.strip() or len(topic) > MAX_QUERY:
        raise WhatIfError(f"topic must be a short text (at most {MAX_QUERY} characters), e.g. \"co-pay\"")
    pol = None
    if policy_id is not None:
        pol = load_policy(policy_id) if isinstance(policy_id, str) else None
        if not pol:
            raise WhatIfError(f"unknown policy {policy_id!r}. Valid: {', '.join(policy_ids())}")
    tid = match(topic)
    if not tid:
        return {"found": False, "query": topic, "topics": topic_list(),
                "next_steps": "BimaAudit's glossary has no entry for this. Say so, offer the closest of these `topics`, or call "
                              "`search_policy` to look in the policy's own clauses. Do not answer from memory with any figure, "
                              "percentage, deadline or legal rule. Take no action. End with `Result: information only | Action: none`."}
    t = topics()[tid]
    sources = [rights.rule_ref(r) for r in t.get("regulator_rules") or []]
    sources += [{"citation": getattr(escalation, n)} for n in t.get("escalation_rules") or []]
    out = {"found": True, "topic": tid, "title": t["title"], "plain": " ".join(t["plain"].split()),
           "how_bimaaudit_checks": " ".join(t["checks"].split()), "sources": sources,
           "related": [x for x in _related(tid)], "next_steps": guidance.KNOWLEDGE}
    if any(not s.get("verified", True) for s in sources):
        out["sources_note"] = "regulator rules marked verified: false are a demo set, quick-checked; not legal advice"
    if pol:
        out["policy_id"], out["policy"] = policy_id, pol["name"]
        out["policy_clauses"] = _clauses_of(pol, t.get("policy_fields") or [])
        rules = set(t.get("regulator_rules") or [])
        out["policy_conflicts"] = [c for c in rights.conflicts(pol) if c["rule"] in rules]
    return out


def _related(tid: str) -> list[str]:
    t = topics()[tid]
    mine = set(t.get("policy_fields") or []) | set(t.get("regulator_rules") or [])
    return [o for o, x in topics().items() if o != tid and mine & (set(x.get("policy_fields") or []) | set(x.get("regulator_rules") or []))][:4]


# ---------------------------------------------------------------------------------------------- search_policy
@lru_cache(maxsize=16)
def _wording_clauses(path: str, mtime: float) -> tuple:
    from claimaudit.policy_ingest import read_policy_lines
    blocks: list[dict] = []
    for ln in read_policy_lines(path):
        text = ln["text"].strip()
        if not text:
            continue
        if blocks and not CLAUSE_START.match(text) and blocks[-1]["numbered"]:
            blocks[-1]["text"] += " " + text  # a clause wrapped onto the next line
            continue
        m = CLAUSE_START.match(text)
        blocks.append({"clause": f"{Path(path).name} p.{ln['page']} line {ln['line']}" + (f" ({m.group(0).strip()})" if m else ""),
                       "text": text, "numbered": bool(m)})
    return tuple({"source": "policy wording PDF", "clause": b["clause"], "text": b["text"]} for b in blocks)


def _pack_clauses(pol: dict) -> list[dict]:
    fields = [k for k in pol if k.endswith("_clause") or (isinstance(pol[k], (dict, list)) and k != "required_documents")]
    fields += ["required_documents"] if "required_documents" in pol else []
    out = []
    for c in _clauses_of(pol, fields):
        if c["clause"].startswith("this policy has no"):
            continue
        m = re.match(r"\s*([A-Z][A-Z0-9-]*\s*§\s*[\d.]+)\s*(.*)", c["clause"])
        out.append({"source": "rule pack", "field": c["field"], "clause": m.group(1) if m else c["clause"].split(":")[0],
                    "text": m.group(2) if m else c["clause"]})
    return out


def search_policy(policy_id, query) -> dict:
    pol = load_policy(policy_id) if isinstance(policy_id, str) else None
    if not pol:
        raise WhatIfError(f"unknown policy {policy_id!r}. Valid: {', '.join(policy_ids())}")
    if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY:
        raise WhatIfError(f"query must be a short text (at most {MAX_QUERY} characters), e.g. \"room rent\"")
    terms = [t for t in _tokens(query) if len(t) > 1]
    tid = match(query)
    if tid:
        terms += [_norm(k) for k in topics()[tid].get("keywords") or []]
    terms = list(dict.fromkeys(t for t in terms if t))
    if not terms:
        raise WhatIfError("query has no searchable words; try e.g. \"room rent\", \"co-pay\" or \"waiting period\"")
    found = _pack_clauses(pol)
    wording = WORDINGS / f"{policy_id}.pdf"
    if wording.is_file():
        found += list(_wording_clauses(str(wording), wording.stat().st_mtime))
    hits = []
    for i, c in enumerate(found):
        text = " " + _norm(c["text"]) + " "
        matched = [t for t in terms if re.search(rf"\b{re.escape(t)}", text)]
        if matched:
            hits.append((-len(matched), i, {**c, "matched": matched}))
    hits.sort(key=lambda h: (h[0], h[1]))
    out = {"policy_id": policy_id, "policy": pol["name"], "query": query, "terms": terms, "topic": tid,
           "matches": [h[2] for h in hits[:8]], "wording_pdf": wording.name if wording.is_file() else None,
           "next_steps": guidance.KNOWLEDGE}
    if not hits:
        out["note"] = "no clause of this policy matches; say so and do not guess what the policy says"
    return out
