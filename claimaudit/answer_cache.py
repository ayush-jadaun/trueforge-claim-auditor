"""Saved answers for policy questions: the same question about the same policy is answered by a model once, then
replayed for no tokens.

Only policy chats are saved. They are read-only: five lookup tools, no claim, no approval, nothing sent. A claim chat
is never saved, because its answer depends on files, approvals and filings that change.

An answer is reused only while everything it was built from is byte-for-byte the same. The key is a digest of
- the question, normalised the way the launcher normalises it for routing;
- every file under policies/ (rule packs, wordings, glossary, regulator rules), so any policy change misses;
- every module in claimaudit/ (the tools that produced the facts) and the exact text and instructions the model got.

An answer is saved only if the run finished without a question or an approval and called at least one tool, so
something the model said without looking at the policy is never replayed. "Ask again" in the app passes fresh=True and
goes to the model.
"""
import hashlib
import json
import os
import threading
import time
from pathlib import Path

from claimaudit import routing
from claimaudit.overrides import write_json_atomic

ROOT = Path(__file__).resolve().parent.parent
LOCK = threading.Lock()
MAX_ENTRIES = 200
MAX_AGE_SECONDS = 30 * 24 * 3600
CACHEABLE = {"standard", "policy", "definition"}  # not "chat" (no tool) or "arithmetic" (Python already computed it)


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


def eligible(run: dict) -> bool:
    return bool(run.get("policy_id")) and not run.get("case_id") and run.get("task", "standard") in CACHEABLE


def key(run: dict, sent_text: str, instructions: str) -> str:
    parts = [routing.normalize(run["instruction"]), run["policy_id"], run.get("task", "standard"), sent_text, instructions,
             sources_digest()]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _load() -> dict:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def lookup(k: str, now: float | None = None) -> dict | None:
    with LOCK:
        hit = _load().get(k)
    if not isinstance(hit, dict) or not hit.get("answer"):
        return None
    if (now or time.time()) - float(hit.get("saved_at") or 0) > MAX_AGE_SECONDS:
        return None
    return hit


def storable(answer: str, tools: list[str], interacted: bool) -> bool:
    """Only an answer that came from a tool, in a run that never stopped for a person."""
    return bool(answer and answer.strip()) and bool(tools) and not interacted


def store(k: str, run: dict, answer: str, tools: list[str], model: str, tokens: tuple[int, int], now: float | None = None) -> None:
    entry = {"answer": answer, "tools": tools, "model": model, "tokens_in": tokens[0], "tokens_out": tokens[1],
             "policy_id": run["policy_id"], "question": run["instruction"], "saved_at": now or time.time()}
    with LOCK:
        data = _load()
        data[k] = entry
        if len(data) > MAX_ENTRIES:  # drop the oldest
            for old in sorted(data, key=lambda x: data[x].get("saved_at") or 0)[: len(data) - MAX_ENTRIES]:
                del data[old]
        path().parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(path(), data)
