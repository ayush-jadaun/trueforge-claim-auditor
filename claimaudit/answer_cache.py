"""Content-addressed answer reuse for standalone launcher runs, never for writes or interactive sessions."""
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

from claimaudit import cache_backend as backend, routing
from claimaudit.overrides import write_json_atomic

ROOT = Path(__file__).resolve().parent.parent
LOCK = threading.Lock()
MAX_ENTRIES = 200
MAX_AGE_SECONDS = 86400
TTL = {"policy": MAX_AGE_SECONDS, "summary": 7 * 86400, "claim": 1800, "audit": 3600, "pdf": 86400, "whatif": 1800}
POLICY_KINDS = {"policy", "summary"}
CLAIM_TOOLS = {"get_claim", "audit_claim", "check_documents", "what_if"}
# A restrictive first filter; completed runs also require a successful, same-case read trace.
ACTION = re.compile(r"\b(send|submit|file|draft|approve|deny|cancel|save|change|mark|update|escalate|"
                    r"grievance|complaint|appeal|reply|status|deadline|today|now|yesterday|tomorrow|latest)\b")


def path() -> Path:
    return Path(os.getenv("ANSWER_CACHE_DIR", ROOT / ".cache")) / "policy_answers.json"


def _digest_files(folder: Path, pattern: str) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in folder.rglob(pattern) if p.is_file() and "__pycache__" not in p.parts):
        h.update(f.relative_to(folder).as_posix().encode())
        h.update(b"\0")
        h.update(f.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


def sources_digest() -> str:
    """One digest over the policy data and the code that reads it."""
    return hashlib.sha256((_digest_files(ROOT / "policies", "*") + _digest_files(ROOT / "claimaudit", "*.py")).encode()).hexdigest()


def kind(run):
    if backend.judge_mode():
        return None
    task = run.get("task", "standard")
    cid = run.get("case_id")
    if run.get("policy_id"):
        if not cid and task in {"standard", "policy", "definition"}:
            return "policy" if task == "standard" else "summary"
        return None
    if not cid or not backend.enabled():
        return None
    text = routing.normalize(run["instruction"])
    if text == f"audit claim {cid.lower()}":
        return "audit"
    if task == "claim" or (task == "standard" and not ACTION.search(text) and
                           re.match(r"^(what|which|how|why|when|is|are|does|did|can|if|show|list|read|explain|check)\b", text)):
        return "claim"
    return None


# Only split a follow-up into a new chat if it names its own subject. "Why?",
# "what about that?" and other references need the existing TrueForge history.
def standalone(run):
    group = kind(run)
    if not group:
        return False
    if group == "audit" or run.get("task") in {"claim", "definition", "policy"}:
        return True
    question = routing.normalize(run["instruction"])
    return (not re.search(r"\b(it|that|those|they|them|previous|above|instead|same|again|also)\b", question)
            and bool(re.search(r"\b(claim|bill|insurer|settlement|shortfall|payable|documents?|deduction|policy|"
                               r"co[ -]?pay|room|icu|cataract|hernia|surgery|premium|coverage|waiting period)\b", question)))


def eligible(run):
    return kind(run) is not None


def _digest(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 12 * 1024 * 1024:
        raise ValueError("Not a cacheable input")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _address(group, parts):
    scope = [str(Path.home()), str(path().resolve()), os.getenv("ANSWER_CACHE_SCOPE", "local"),
             os.getenv("MCP_CONNECTOR_NAME", "claim-auditor-tools"), os.getenv("TRUEFORGE_BASE_URL", "")]
    digest = hashlib.sha256(json.dumps([scope, sources_digest(), parts], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return group + ":" + digest


def claim_sources(d):
    from claimaudit import server
    files = {f.name: _digest(f) for f in d.iterdir() if f.name != "audit.json" and (f.is_file() or f.is_symlink())}
    index = server._index_path()
    return [str(d.resolve()), files, str(index.resolve()), _digest(index) if index.exists() else None]


def key(run: dict, sent_text: str, instructions: str) -> str:
    group = kind(run)
    if not group:
        raise ValueError("Not eligible for replay")
    message, _, context = sent_text.partition("\n\n")
    parts = [routing.normalize(run["instruction"]), run.get("policy_id"), run.get("task", "standard"),
             routing.normalize(message), context, instructions]
    if group not in POLICY_KINDS:
        from claimaudit import server
        d = server._case_dir(run["case_id"])
        if not d:
            raise ValueError("Missing claim")
        parts.extend([run["case_id"], claim_sources(d)])
    return _address(group, parts)


def _load() -> dict:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def lookup(k: str, now: float | None = None) -> dict | None:
    group = k.split(":")[0]
    if backend.judge_mode() or group not in TTL:
        return None
    hit = backend.read(k, TTL[group])
    source = "Redis"
    if hit is None and group in POLICY_KINDS:
        with LOCK:
            hit = _load().get(k)
        source = "local"
    if not isinstance(hit, dict) or not isinstance(hit.get("answer"), str) or not hit["answer"].strip():
        return None
    if not isinstance(hit.get("model"), str) or not isinstance(hit.get("tools"), list):
        return None
    if any(type(hit.get(k, 0)) is not int or hit.get(k, 0) < 0 for k in ("tokens_in", "tokens_out", "tokens_cached")):
        return None
    saved = hit.get("saved_at")
    if type(saved) not in (int, float) or not 0 <= (time.time() if now is None else now) - saved < TTL[group]:
        return None
    return {**hit, "source": source}


def storable(answer: str, tools: list[str], interacted: bool) -> bool:
    return bool(answer and answer.strip()) and bool(tools) and not interacted


def store(k, run, answer, tools, model, tokens, now=None, audit_digest=None, tokens_cached=0):
    group = k.split(":")[0]
    if group != kind(run) or not storable(answer, tools, False):
        return
    allowed = set(routing.POLICY_TOOLS) if group in POLICY_KINDS else CLAIM_TOOLS
    if not set(tools) <= allowed:
        return
    entry = {"answer": answer, "tools": tools, "model": model, "tokens_in": tokens[0], "tokens_out": tokens[1],
             "audit_digest": audit_digest, "tokens_cached": tokens_cached, "saved_at": time.time() if now is None else now}
    backend.write(k, entry, TTL[group])
    if group not in POLICY_KINDS:
        return  # never persist a claim in the local policy cache
    with LOCK:
        data = _load()
        data[k] = entry
        if len(data) > MAX_ENTRIES:
            for old in sorted(data, key=lambda x: data[x].get("saved_at") or 0)[: len(data) - MAX_ENTRIES]:
                del data[old]
        path().parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(path(), data)


def read_through(group, d, params, compute, valid):
    """Read-only tool memoization. Never used by the write or verification paths."""
    if not backend.enabled():
        return compute()
    def address():
        return _address(group, [claim_sources(d), params])
    try:
        k = address()
        hit = backend.read(k, TTL[group])
        if hit is not None and valid(hit) and k == address():
            backend.record("tool_hits")
            return hit
    except Exception:
        return compute()
    result = compute()
    try:
        if valid(result) and k == address():
            backend.write(k, result, TTL[group])
    except Exception:
        backend.record("errors")
    return result


def checked_answer(run, answer, calls, results):
    """Require completed reads of the selected resource. Return text and any audit artifact it relies on."""
    from claimaudit import server, score, textcheck
    from claimaudit.loader import load_case
    from claimaudit.policy import load_policy

    group = kind(run)
    if not group or not answer.strip() or not calls or calls.keys() != results.keys():
        return None
    policy = group in POLICY_KINDS
    allowed = set(routing.POLICY_TOOLS) if policy else CLAIM_TOOLS
    field = "policy_id" if policy else "case_id"
    evidence = {}
    for call_id, (name, args) in calls.items():
        result = results[call_id]
        if name not in allowed or args.get(field) != run[field] or not isinstance(result, dict) or not result:
            return None
        if any(result.get(k) for k in ("error", "errors", "problems", "what_if_flags")) or result.get("status") == "stopped":
            return None
        evidence[name] = result
    if policy:
        pack = load_policy(run["policy_id"])
        if not pack or not textcheck.check_text(answer, {"chat_values": [pack, results]}, "explanation", policy=pack)["ok"]:
            return None
        return answer, None
    d = server._case_dir(run["case_id"])
    if not d:
        return None
    digest = None
    if "audit_claim" in evidence:
        artifact = d / "audit.json"
        digest = _digest(artifact)
        audit = json.loads(artifact.read_text(encoding="utf8"))
        out = server.audit_response(audit, d.name)
        if out["status"] != "ok" or any(out[k] != evidence["audit_claim"].get(k) for k in ("card", "report")):
            return None
        if group == "audit":
            if out["recommended_action"] != "none" or score.check_audit_blocks(answer, audit, d.name):
                return None
            # Only replay deterministic output. No model commentary or prior action state.
            return out["card"] + "\n\n" + out["report"], digest
        if not score.check_chat(answer, audit, d)["ok"]:
            return None
    elif group == "audit":
        return None
    else:
        case = load_case(d)
        if case["errors"] or evidence.get("get_claim", {}).get("compact"):
            return None
        claim = case["claim"]
        values = [evidence.get("what_if", {})] + [{k: row.get(k) for k in ("rate", "amount")} for row in case["rows"]]
        if not textcheck.check_text(answer, {"chat_values": values}, "explanation", claim, load_policy(claim.get("policy_id")))["ok"]:
            return None
    return answer, digest


def current(run, hit):
    if not hit.get("audit_digest"):
        return kind(run) != "audit"
    from claimaudit import server
    d = server._case_dir(run["case_id"])
    return bool(d and hit["audit_digest"] == _digest(d / "audit.json"))
