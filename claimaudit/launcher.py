"""Launcher API: starts a claim audit as a TrueForge session and switches models when one fails (Model 1 -> 2 -> 3).

Served on http://127.0.0.1:8765 (LAUNCHER_PORT; 0 = off) by the same process as the MCP server, for the BimaAudit app
in web/. The runs never answer approvals themselves; the web/ app's endpoints (claimaudit/webapi.py)
pass a human's Approve / Don't send from the page to TrueForge as a user.tool_approval event.

Fallback rules (RUBRIC-independent, see README "Models and fallback"):
- a failed turn's error text: 401/403/404 -> switch now; 429 -> wait 3 s, retry once on the same model, then switch;
  switch on other failures. On the last model retry one initial provider connection timeout before any output.
- watchdog: no event for WATCHDOG_SECONDS while not waiting for a human -> cancel the turn and switch (before the
  model's first output FIRST_RESPONSE_SECONDS=60; on the last model in the chain LAST_MODEL_SECONDS=180);
- a switch always starts a FRESH session on the next model with the same instruction (never continues a half answer);
  the send tools are idempotent per audit (outbox/index.json), so a switch can never send twice;
- every session gets a title and metadata: case id, model, attempt, run id.
"""
import json
import os
import queue
import secrets
import re
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from claimaudit import answer_cache, cache_backend, routing

ROOT = Path(__file__).resolve().parent.parent
RUNS: dict[str, dict] = {}
LOCK = threading.RLock()
SWITCH_NOW = {401, 403, 404}
STATUS = re.compile(r"\((\d{3})\)|\b(\d{3})\b")
ALLOWED_ORIGINS = {"http://localhost:3000", "http://127.0.0.1:3000",  # web/ dev server (Vite)
                   "http://localhost:4173", "http://127.0.0.1:4173"}  # web/ preview build
MAX_INSTRUCTION = 300
MAX_BODY = 32_000  # bytes; a letter is at most 6,000 characters (security.MAX_LETTER_CHARS)
DRAIN_LIMIT = 1_000_000  # an oversized body up to this size is read and discarded before the 413; larger ones are not read


def _env():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from scripts.setup_agent import load_env
    load_env()


def watchdog_seconds() -> float:
    return float(os.getenv("WATCHDOG_SECONDS", "12"))


def first_response_seconds() -> float:
    """Grace before a turn's first model output: starting a session (MCP init, a long prompt) is slower than the gap
    between two streamed events, so the 12 s rule only applies once the model has started answering."""
    return float(os.getenv("FIRST_RESPONSE_SECONDS", "60"))


def last_model_seconds() -> float:
    """Silence allowed on the last model in the chain: there is nothing to switch to, so cancelling early can only fail."""
    return float(os.getenv("LAST_MODEL_SECONDS", "180"))


OUTPUT_PREFIXES = ("model.", "tool.", "mcp.")  # events that show the model has started working (turn.created does not)


def classify(error: str) -> str:
    """'retry' (429: retry once on the same model) or 'switch' (everything else)."""
    m = re.search(r"\((\d{3})\)", error or "") or re.search(r"\b(4\d\d|5\d\d)\b", error or "")
    code = int(m.group(1)) if m else None
    return "retry" if code == 429 else "switch"


def initial_connect_timeout(error: str, started: bool, tokens: int) -> bool:
    """Only replay a failed provider connection before the model or tools did any work."""
    return (not started and not tokens
            and "cannot connect to api" in error.lower() and "connect timeout" in error.lower())


def starts_work(event_type: str) -> bool:
    # TrueForge initializes the connector even when the provider never connects.
    return event_type != "mcp.initialize" and event_type.startswith(OUTPUT_PREFIXES)


def short_model(name: str) -> str:
    n = name.split("/")[-1]
    if n in ("haiku-4-5", "grok-4-7"):
        return "Claude Haiku 4.5" if n == "haiku-4-5" else "Grok 4.7"
    return {"deepseek-v4-1-flash-2": "DeepSeek V4.1 Flash", "claude-sonnet-5-5": "Claude Sonnet", "claude-haiku-5-5": "Claude Haiku"}.get(n, n)


TITLE_MAX = 50  # TrueForge rejects longer session titles (400)


def session_title(case_id: str, model: str, attempt: int) -> str:
    for t in (f"Audit {case_id} · {short_model(model)} · try {attempt}",
              f"{case_id} · {short_model(model).split()[0]} · try {attempt}",
              f"{case_id} · try {attempt}"):
        if len(t) <= TITLE_MAX:
            return t
    return t[:TITLE_MAX]


def _g(o, k):
    return o.get(k) if isinstance(o, dict) else getattr(o, k, None)


def delta_tool_names(buf: dict, ev) -> list[str] | None:
    """Assemble streamed tool-call deltas (name in the first chunk, arguments in pieces) per message. Returns the
    real tool names once the message finishes with finish_reason tool_calls, else None."""
    calls = buf.setdefault(ev.id, {})
    for tc in _g(ev, "tool_calls") or []:
        fn = _g(tc, "function") or {}
        slot = calls.setdefault(_g(tc, "index") or 0, ["", ""])
        slot[0] = _g(fn, "name") or slot[0]
        slot[1] += _g(fn, "arguments") or ""
    fr = _g(ev, "finish_reason")
    if not fr or "tool" not in str(getattr(fr, "value", fr)):
        return None
    names = []
    for name, args in buf.pop(ev.id, {}).values():
        if name == "call_tool":
            try:
                wrapper = json.loads(args or "{}")
                if isinstance(wrapper, dict):
                    name = wrapper.get("tool_name") or wrapper.get("toolName") or wrapper.get("name") or name
            except json.JSONDecodeError:
                pass
        if name and name not in ("list_tools", "get_tool_info"):
            names.append(name)
    return names


class Attempt:
    """One session on one model. run() returns (outcome, detail): done | error | stalled."""

    def __init__(self, tf, spec, instruction: str, metadata: dict, title: str, update, watchdog: float, first_wait: float | None = None):
        self.tf, self.spec, self.instruction, self.metadata, self.title = tf, spec, instruction, metadata, title
        self.update, self.watchdog = update, watchdog
        self.first_wait = first_wait if first_wait is not None else watchdog
        self.q: queue.Queue = queue.Queue()
        self.sid = self.turn_id = self.last_id = None
        self.tokens = [0, 0]
        self.cache_read = 0  # input tokens the provider served from its prompt cache (billed at a fraction)
        self.interacted = False  # the run stopped for a person (approval or question) at least once
        self.started = False
        self.approval_requested = False
        self.deltas: dict = {}

    def _reader(self):
        try:
            inp = [{"type": "user.message", "content": [{"type": "text", "text": self.instruction}]}]
            stream = self.tf.sessions.create_turn_stream(session_id=self.sid, input=inp)
            while True:
                status, n = None, 0
                with stream as s:
                    for ev in s:
                        n += 1
                        self.last_id = getattr(ev, "id", self.last_id)
                        if ev.type == "turn.created":
                            self.turn_id = ev.turn_id
                        self.q.put(("ev", ev))
                        if ev.type in ("turn.update", "turn.done"):
                            status = ev.state.status
                            if status != "running":
                                break
                if status == "paused" or (status is None and self.turn_id):  # waiting for a human: follow the turn
                    if not n:
                        time.sleep(1)
                    stream = self.tf.sessions.subscribe_to_turn(session_id=self.sid, turn_id=self.turn_id, after_event_id=self.last_id,
                                                                request_options={"timeout_in_seconds": 3600})
                    continue
                self.q.put(("end", status))
                return
        except Exception as e:  # connection problems with TrueForge itself
            self.q.put(("exc", str(e)))

    def run(self) -> tuple[str, str]:
        agent = self.spec if isinstance(self.spec, dict) and ("name" in self.spec or "spec" in self.spec) else {"spec": self.spec}
        self.sid = self.tf.sessions.create(agent=agent, metadata=self.metadata).data.id
        self._title()
        self.update(session_id=self.sid, step="session started")
        threading.Thread(target=self._reader, daemon=True).start()
        waiting, error = False, ""
        while True:
            limit = 3600 if waiting else self.watchdog if self.started else self.first_wait
            if self.approval_requested and not waiting:
                # After a decision we cannot safely replay the original instruction.
                limit = max(limit, last_model_seconds())
            try:
                kind, x = self.q.get(timeout=limit)
            except queue.Empty:
                self._cancel()
                return "stalled", f"no response for {limit:g} s"
            if kind == "exc":
                return "error", x
            if kind == "end":
                return ("done", "") if x == "done" else ("error", error or f"turn ended with status {x}")
            ev = x
            self.started = self.started or starts_work(str(ev.type))
            if ev.type == "tool.approval_required":
                waiting, self.interacted = "approval", True
                self.approval_requested = True
                self.update(state="waiting_approval", step="waiting for your approval in TrueForge")
            elif ev.type == "tool.response_required":
                waiting, self.interacted = "answer", True
                self.update(state="waiting_answer", step="waiting for your answer in TrueForge")
            elif ev.type in ("turn.update", "turn.done"):
                st = ev.state.status
                if st == "running" and waiting:
                    self.update(state="running", step="answered, continuing" if waiting == "answer" else "approval decision received, continuing")
                    waiting = False
                if st == "error":
                    error = getattr(ev.state, "message", "") or "model error"
                m = getattr(ev.state, "metrics", None)
                if ev.type == "turn.done" and m:
                    self.tokens = [m.total_input_tokens or 0, m.total_output_tokens or 0]
                    self.cache_read = getattr(m, "total_cache_read_tokens", None) or 0
            elif ev.type == "model.message.delta":
                names = delta_tool_names(self.deltas, ev)
                if names:
                    waiting = False
                    self.update(state="running", step="calling " + ", ".join(names))

    def _title(self) -> bool:
        try:
            self.tf.sessions.update(session_id=self.sid, title=self.title)
        except Exception:
            pass  # the title is cosmetic
        return True

    def _cancel(self):
        try:
            self.tf.sessions.cancel(session_id=self.sid)
        except Exception:
            pass


def _final_line(tf, sid: str) -> str:
    try:
        final = ""
        for t in tf.sessions.list_turns(session_id=sid):
            for ev in tf.sessions.list_turn_events(session_id=sid, turn_id=t.id, order="asc"):
                if ev.type == "model.message" and ev.thread_id == "main" and ev.content and not ev.tool_calls:
                    final = str(ev.content)
        return next((ln.strip() for ln in reversed(final.splitlines()) if ln.strip().startswith("Result")), "")
    except Exception:
        return ""


def _session_answer(tf, sid, run):
    """Only the first standalone turn, with successful read evidence, can be replayed."""
    from claimaudit.webapi import _tool
    turns = list(tf.sessions.list_turns(session_id=sid))
    if len(turns) != 1 or turns[0].state.status != "done":
        return None
    final, calls, results = "", {}, {}
    for ev in tf.sessions.list_turn_events(session_id=sid, turn_id=turns[0].id, order="asc"):
        if ev.type in ("tool.approval_required", "tool.response_required", "user.tool_approval", "user.tool_response"):
            return None
        if ev.type == "model.message":
            if ev.thread_id != "main":
                return None
            for call in ev.tool_calls or []:
                calls[call.id] = _tool(call)
            if ev.content and not ev.tool_calls:
                final = str(ev.content)
        elif ev.type == "tool.response":
            results[ev.tool_call_id] = json.loads(ev.content) if isinstance(ev.content, str) else ev.content
    checked = answer_cache.checked_answer(run, final, calls, results)
    if checked:
        return checked[0], checked[1], [name for name, _ in calls.values()]
    return None


def sent_text(run: dict) -> str:
    """What the model receives for this run: the person's words, then the selected claim or policy."""
    pid, text = run.get("policy_id") or "", run["instruction"]
    if run.get("task", "standard") == "standard":
        return with_case_context(run["case_id"], text) if run["case_id"] else with_policy_context(pid, text)
    if run["task"] == "email":
        return text + "\n\n" + EMAIL_CONTEXT.format(case_id=run["case_id"], party=routing.email_party(text) or "not stated")
    if run["task"] == "claim":
        return text + f'\n\n[Selected claim in the app: {run["case_id"]}. Call get_claim(case_id="{run["case_id"]}").]'
    if run["task"] in ("policy", "definition") and pid:
        return text + f'\n\n[Selected policy in the app: {pid}. Use policy_id="{pid}".]'
    return text


def _cache_key(run, spec):
    if not answer_cache.eligible(run):
        return None
    try:
        # A named agent is chosen only if its instructions match the local manifest.
        if isinstance(spec, dict) and spec.get("name") == AGENT_NAME:
            instructions = (ROOT / "agent" / "instructions.md").read_text(encoding="utf8")
        else:
            instructions = spec["spec"].instructions
        return answer_cache.key(run, sent_text(run), instructions)
    except Exception:
        return None


def _save_answer(run, tf, attempt, spec, model, initial_key):
    if not initial_key or getattr(attempt, "interacted", True):
        return
    try:
        checked = _session_answer(tf, attempt.sid, run)
        if checked and initial_key == _cache_key(run, spec):
            answer, digest, tools = checked
            answer_cache.store(initial_key, run, answer, tools, model, attempt.tokens, audit_digest=digest,
                               tokens_cached=getattr(attempt, "cache_read", 0))
    except Exception:
        cache_backend.record("errors")  # cache failures must not fail a completed run


def _called_reader(tf, sid, tool):
    """A completed turn that skipped its only evidence tool is not a successful read."""
    return any(
        call.function.name == tool
        for turn in tf.sessions.list_turns(session_id=sid)
        for event in tf.sessions.list_turn_events(session_id=sid, turn_id=turn.id, order="asc")
        if event.type == "model.message"
        for call in event.tool_calls or []
    )


def run_with_fallback(run: dict, tf, chain: list[tuple[int, str]], spec_for, sleep=time.sleep) -> None:
    """Drive one launcher run through the model chain. `run` is updated in place (the page polls it)."""
    def update(**kw):
        with LOCK:
            run.update(kw)
            if "step" in kw:
                run["events"].append({"t": round(time.time() - run["started"], 1), "text": kw["step"]})
            run["elapsed"] = round(time.time() - run["started"], 1)

    if not chain:
        update(state="failed", step="no models configured", error="Set MODEL_1 (and MODEL_2 / MODEL_3) in .env")
        return
    failures = []
    for slot, model in chain:
        retried = False
        while True:
            attempt_no = len(run["attempts"]) + 1
            update(state="running", model=model, model_label=short_model(model), slot=slot, attempt=attempt_no,
                   step=f"starting Model {slot} ({short_model(model)})")
            pid = run.get("policy_id") or ""
            meta = {"model": model, "attempt": str(attempt_no), "run_id": run["run_id"], "launcher": "claim-auditor"}
            if run["case_id"]:
                meta["case_id"] = run["case_id"]
            if pid:
                meta["policy_id"] = pid
            title = session_title(run["case_id"], model, attempt_no) if run["case_id"] else policy_session_title(pid, model, attempt_no)
            if run.get("task") == "email":
                title = title.replace("Audit ", "Email ", 1)
            last = slot == chain[-1][0]  # no model to switch to: give it far longer before calling it stalled
            wd = max(watchdog_seconds(), last_model_seconds()) if last else watchdog_seconds()
            spec = spec_for(model)
            initial_key = _cache_key(run, spec)
            a = Attempt(tf, spec, sent_text(run), meta, title, update, wd, first_response_seconds())
            t0 = time.time()
            try:
                outcome, detail = a.run()
                reader = routing.READ_TOOLS.get(run.get("task"))
                if outcome == "done" and reader and not _called_reader(tf, a.sid, reader):
                    outcome, detail = "error", f"missing required {reader} call"
            except Exception as e:
                outcome, detail = "error", str(e)
            cache_read = getattr(a, "cache_read", 0)
            rec = {"slot": slot, "model": model, "session_id": a.sid, "outcome": outcome, "detail": detail,
                   "seconds": round(time.time() - t0, 1), "tokens_in": a.tokens[0], "tokens_out": a.tokens[1],
                   "tokens_cached": cache_read}
            with LOCK:
                run["attempts"].append(rec)
                run["tokens_in"] += a.tokens[0]
                run["tokens_out"] += a.tokens[1]
                run["tokens_cached"] = run.get("tokens_cached", 0) + cache_read
            if outcome == "done":
                _save_answer(run, tf, a, spec, model, initial_key)
                update(state="done", step="finished", session_id=a.sid, result_line=_final_line(tf, a.sid))
                return
            if getattr(a, "approval_requested", False):
                # A fresh session loses both denials and the outcome of any allowed write.
                # Stop even on a 429 or a disconnect before we see the decision itself.
                update(state="failed", step="stopped after approval request", session_id=a.sid,
                       error="No automatic retry after an approval request. Check the original TrueForge session "
                             "and outbox before taking further action.")
                return
            rate_limited = classify(detail) == "retry"
            early_timeout = last and initial_connect_timeout(detail, a.started, sum(a.tokens))
            if outcome == "error" and not retried and (rate_limited or early_timeout):
                retried = True
                reason = "rate-limited (429)" if rate_limited else "connection timed out before output"
                update(notice=f"Model {slot} {reason}. Retrying once in 3 s", step=f"{reason}, retrying once")
                run["notices"].append(run["notice"])
                sleep(3)
                continue
            failures.append(f"Model {slot} ({short_model(model)}): {detail}")
            nxt = next((s for s, _ in chain if s > slot), None)
            notice = f"Model {slot} failed ({detail[:120]})" + (f", switched to Model {nxt}" if nxt else "")
            with LOCK:
                run["notices"].append(notice)
            update(step=notice)
            break
    update(state="failed", step="all models failed", error=f"All {len(chain)} models failed: " + " | ".join(failures))


CASE_CONTEXT = ("[Selected claim in the app: {case_id}. The message is about this claim; never ask for a case id. A general "
                "request (\"tell me about this\", \"check this\") means \"Audit claim {case_id}\". A specific question: answer it "
                "from audit_claim(\"{case_id}\") in plain words, citing row and clause (a \"what if\": what_if; a general question: "
                "explain), and take no action unless asked. This whole chat is only about claim {case_id} and its own files: "
                "never call a tool with a different case_id, and if the person asks about another claim, say that it needs "
                "its own chat. Nothing from another chat is available here.]")


EMAIL_CONTEXT = ("[Selected claim in the app: {case_id}. Party named in the message: {party}. Write the email the person asked "
                 "for about this claim only; use case_id=\"{case_id}\" in every tool call and never ask for a case id.]")


def with_case_context(case_id: str, instruction: str) -> str:
    """What the model receives. The person picks a claim in the app and may type only "Tell me about this", so the
    selected case id (validated by _case_dir before any run starts) is added on its own line unless the text already
    names it. The page keeps showing exactly what the person typed (run["instruction"])."""
    if not case_id or case_id.lower() in instruction.lower():
        return instruction
    return f"{instruction}\n\n{CASE_CONTEXT.format(case_id=case_id)}"


POLICY_CONTEXT = ("[Selected policy in the app: {policy_id} ({name}). A policyholder is asking about this policy, not about a "
                  "claim: never ask for a case id, call no claim tool and take no action. Choose the tool by the question: "
                  "what a term means or how a rule works -> explain(topic, policy_id=\"{policy_id}\"); whether something is "
                  "covered, a waiting period, an exclusion or any clause -> search_policy(\"{policy_id}\", keywords); room or "
                  "ICU rent limits, which room to pick -> room_limits(policy_id=\"{policy_id}\", sum_insured if the person gave "
                  "one, else ask for it when the limit is a % of sum insured); a summary of limits, co-pay, sub-limits or "
                  "documents needed -> get_policy(\"{policy_id}\"); clauses that are unfair or against the rules -> "
                  "scan_policy(\"{policy_id}\"). Answer in plain words only from the tool result, cite clause numbers, and "
                  "state no rupee figure the tool did not return.]")


def policy_session_title(policy_id: str, model: str, attempt: int) -> str:
    for t in (f"Policy {policy_id} · {short_model(model)} · try {attempt}", f"Policy {policy_id} · try {attempt}"):
        if len(t) <= TITLE_MAX:
            return t
    return t[:TITLE_MAX]


def with_policy_context(policy_id: str, instruction: str) -> str:
    """What the model receives for a policy question: the person's words, then the selected policy and which tool fits
    which kind of question. policy_id is validated against the loaded rule packs before any run starts."""
    from claimaudit import plain
    meta = plain._policy(policy_id) or {"name": policy_id}
    return f"{instruction}\n\n{POLICY_CONTEXT.format(policy_id=policy_id, name=meta['name'])}"


AUDIT_UNKNOWN = re.compile(r"^\s*(?:please\s+)?(?:audit|check)\s+(?:claim|case)\s+([A-Za-z0-9]+[-_][A-Za-z0-9_-]*[A-Za-z0-9])", re.I)


def case_names() -> dict[str, set[str]]:
    """Lower-cased folder names and claim ids -> the case folders they mean. A folder name beats another case's claim id."""
    from claimaudit import server
    folders, claim_ids = {}, {}
    for c in server.list_cases():
        cid = c["case_id"]
        folders[cid.lower()] = {cid}
        try:
            claim = json.loads((server._case_dir(cid) / "claim.json").read_text(encoding="utf-8-sig"))
            name = str(claim.get("claim_id") or "").strip().lower()
        except (OSError, ValueError, AttributeError):
            continue
        if name:
            claim_ids.setdefault(name, set()).add(cid)
    return {**claim_ids, **folders}


def resolve_case(selected: str, instruction: str, names: dict[str, set[str]]) -> tuple[str, str]:
    """(case to run, error). A claim the person names in the message beats the one highlighted in the app, so a typed
    "Audit claim X" can never audit a different claim. A plain word such as "normal" counts only after "claim" or "case"."""
    text = instruction.lower()
    named: set[str] = set()
    for name, cases in names.items():
        prefix = "" if re.search(r"[\d_-]", name) else r"(?:claim|case)\s+"
        if re.search(rf"(?<![\w-]){prefix}{re.escape(name)}(?![\w-])", text):
            named |= cases
    if len(named) == 1:
        return named.pop(), ""
    unknown = AUDIT_UNKNOWN.match(instruction)
    if not named and unknown:
        return selected, f"unknown case '{unknown.group(1)}' (put the folder in cases/)"
    return selected, ""


def new_run(case_id: str, instruction: str, policy_id: str = "") -> dict:
    rid = uuid.uuid4().hex[:10]
    run = {"run_id": rid, "case_id": case_id, "policy_id": policy_id, "instruction": instruction, "state": "queued", "step": "queued",
           "started": time.time(), "elapsed": 0.0, "events": [], "notices": [], "attempts": [], "model": None, "slot": None,
           "attempt": 0, "session_id": None, "tokens_in": 0, "tokens_out": 0, "tokens_cached": 0, "result_line": "", "error": "",
           # a saved answer replayed for no tokens (claimaudit/answer_cache.py): the answer text and what it saved
           "cached": False, "answer": "", "saved": None}
    with LOCK:
        RUNS[rid] = run
    return run


# ------------------------------------------------------------------------------------------------ runs kept across restarts
ACTIVE_STATES = ("queued", "running", "waiting_approval", "waiting_answer")
KEEP_RUNS = 50
SAVE_EVERY = 2.0  # seconds; the saver writes only when a run changed, so streamed events cost at most one write per tick


def runs_file() -> Path:
    """Next to the saved answers: /state/cache in the deployment (a volume), .cache/ (gitignored) locally."""
    return Path(os.getenv("RUNS_FILE") or Path(os.getenv("ANSWER_CACHE_DIR", ROOT / ".cache")) / "runs.json")


def save_runs(path: Path | None = None) -> str:
    from claimaudit.overrides import write_json_atomic
    path = path or runs_file()
    with LOCK:
        newest = sorted(RUNS.values(), key=lambda r: -r["started"])[:KEEP_RUNS]
        text = json.dumps(newest, default=str, ensure_ascii=False)  # snapshot under the lock; runs change in place
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, json.loads(text))
    return text


def load_runs(path: Path | None = None) -> int:
    """Load saved runs. A run that was still going when the process stopped cannot be resumed: it is marked failed
    (the page shows 'Stopped' and offers to start it again). A missing or unreadable file starts empty."""
    path = path or runs_file()
    try:
        saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        if not isinstance(saved, list):
            raise ValueError("not a list")
    except Exception as e:
        print(f"launcher: ignoring saved runs in {path} ({e})", flush=True)
        return 0
    n = 0
    with LOCK:
        for r in saved[:KEEP_RUNS]:
            if not isinstance(r, dict) or not isinstance(r.get("run_id"), str) or r["run_id"] in RUNS:
                continue
            if r.get("state") in ACTIVE_STATES:
                r.update(state="failed", step="interrupted by a restart",
                         error="The app restarted while this run was in progress. Start it again.")
                r.setdefault("events", []).append({"t": r.get("elapsed", 0.0), "text": "interrupted by a restart"})
            RUNS[r["run_id"]] = r
            n += 1
    return n


def _saver(path: Path) -> None:
    last = None
    while True:
        time.sleep(SAVE_EVERY)
        try:
            with LOCK:
                now = json.dumps(sorted(RUNS.values(), key=lambda r: -r["started"])[:KEEP_RUNS], default=str, ensure_ascii=False)
            if now != last:
                last = save_runs(path)
        except Exception as e:  # a full disk must never stop the launcher
            print(f"launcher: could not save runs ({e})", flush=True)


def model_chain(task="standard") -> list[tuple[int, str]]:
    m1 = os.getenv("MODEL_1") or os.getenv("MODEL_NAME") or ""
    chain = [(i, m) for i, m in ((1, m1), (2, os.getenv("MODEL_2", "")), (3, os.getenv("MODEL_3", ""))) if m.strip()]
    easy = os.getenv("EASY_MODEL", "").strip()
    if easy and task not in ("standard", "email"):  # an email is drafted by the main model, like a letter
        return [(0, easy)] + [(i, m) for i, m in chain if m != easy]
    return chain


def task_for(instruction, policy_id, case_id=""):
    # "email the hospital about …" on a claim gets the email agent, whatever models are configured
    if case_id and not policy_id and routing.email_party(instruction):
        return "email"
    if not os.getenv("EASY_MODEL", "").strip():
        return "standard"
    return routing.task(instruction, policy=bool(policy_id))


AGENT_NAME = "claim-auditor"


def _key(spec) -> dict:
    """The parts of an agent spec that decide what a session can do: model, prompt, tools, gates, step limit."""
    d = spec.model_dump(mode="json") if hasattr(spec, "model_dump") else dict(spec)
    lists = ("enable_tools", "disable_tools", "require_approval_for_tools", "preload_tools")  # missing and [] mean the same
    servers = [{"name": x.get("name"), "preload": bool(x.get("preload")), **{k: sorted(x.get(k) or []) for k in lists}}
               for x in (d.get("mcp_servers") or []) if x]
    params = (d.get("model") or {}).get("params") or {}
    return {"model": (d.get("model") or {}).get("name"), "instructions": (d.get("instructions") or "").replace("\r\n", "\n"),
            "servers": servers, "iteration_limit": (d.get("config") or {}).get("iteration_limit"),
            "parallel_tool_calls": params.get("parallel_tool_calls")}


def registered_agent_matches(tf, spec) -> bool:
    """True when the agent registered in TrueForge as AGENT_NAME has exactly this spec's model, prompt, tools and gates.
    Only then may a session point at it by name (so it is listed under that agent in TrueForge); a stale or missing
    registration falls back to the inline spec, which never runs outdated rules."""
    try:
        found = [a for a in tf.agents.list(agent_name=AGENT_NAME) if a.name == AGENT_NAME]
        return bool(found) and _key(found[0].manifest) == _key(spec)
    except Exception:
        return False


def agent_chooser(tf, connector: str, build):
    """spec_for(model): Model 1 runs as the registered agent (by name) when it is up to date; fallback models and an
    outdated registration use an inline spec built from the code (the inline spec is what lets a fallback change model)."""
    cache: dict = {}

    def spec_for(model: str):
        spec = build(model, connector)
        if model not in cache:
            cache[model] = registered_agent_matches(tf, spec)
        return {"name": AGENT_NAME} if cache[model] else {"spec": spec}
    return spec_for


def replay_saved(run: dict, spec) -> bool:
    """A hit creates neither a TrueForge session nor an approval or filing."""
    k = _cache_key(run, spec)
    if not k:
        return False
    try:
        hit = answer_cache.lookup(k)
        if not hit or not answer_cache.current(run, hit) or k != _cache_key(run, spec):
            cache_backend.record("misses")
            return False
        cache_backend.record_hit(hit)
    except Exception:
        cache_backend.record("errors")
        return False
    with LOCK:
        run.update(state="done", step="answered from a saved answer", cached=True, answer=hit["answer"],
                   model=hit.get("model"), model_label=short_model(hit.get("model") or ""),
                   result_line=next((ln.strip() for ln in reversed(hit["answer"].splitlines()) if ln.strip().startswith("Result")), ""),
                   elapsed=round(time.time() - run["started"], 3),
                   saved={"source": hit["source"], "kind": answer_cache.kind(run), "tokens_in": hit.get("tokens_in") or 0, "tokens_out": hit.get("tokens_out") or 0,
                          "at": hit.get("saved_at"), "tools": hit.get("tools") or []})
        run["events"].append({"t": 0.0, "text": "answered from a saved answer"})
    return True


def start_run(case_id: str, instruction: str, policy_id: str = "", fresh: bool = False) -> dict:
    return _launch(new_run(case_id, instruction, policy_id), fresh)


def _launch(run, fresh):
    _env()
    from scripts.setup_agent import manifest
    from trueforge_sdk import TrueForge
    case_id, instruction, policy_id = run["case_id"], run["instruction"], run["policy_id"]
    kind = run["task"] = task_for(instruction, policy_id, case_id)
    connector = os.getenv("MCP_CONNECTOR_NAME", "claim-auditor-tools")
    if kind == "email":
        from claimaudit import mailtools

        def choose(model):
            return {"spec": routing.email_spec(model, mailtools.connector_name())}
    elif kind != "standard":
        def choose(model):
            return {"spec": routing.simple_spec(model, connector, kind, run)}
    elif policy_id and not case_id:
        # a policy chat gets the five policy tools only: it cannot reach a claim or a gated tool
        def choose(model):
            return {"spec": routing.policy_spec(model, connector)}
    else:
        choose = None
    chain = model_chain(kind)
    if not fresh and chain and answer_cache.eligible(run):
        # Do not contact TrueForge (even to inspect the registered agent) on a hit.
        spec = {"name": AGENT_NAME} if case_id and kind == "standard" else choose(chain[0][1])
        if replay_saved(run, spec):
            return run
    tf = TrueForge(base_url=os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790"), token=os.getenv("TRUEFORGE_TOKEN") or None, timeout=120)
    if kind == "email":
        try:
            mailtools.ensure_connector(tf)  # the email tools' own connector; registering it again changes nothing
        except Exception as e:
            with LOCK:
                run.update(state="failed", step="email tools not reachable",
                           error=f"Couldn't register the email tools with TrueForge ({str(e)[:160]}). Is the tools server running?")
            return run
    if choose is None:
        choose = agent_chooser(tf, connector, manifest)
    threading.Thread(target=run_with_fallback, args=(run, tf, chain, choose), daemon=True).start()
    return run


# ------------------------------------------------------------------------------------------------ HTTP API
def start_or_join(cid, instruction, pid="", fresh=False):
    # Reserve atomically, but do not hold the runs lock during disk or Redis I/O.
    with LOCK:
        for r in reversed(RUNS.values()):
            if (r["case_id"], r.get("policy_id", "")) != (cid, pid):
                continue
            if r["state"] in ("queued", "running", "waiting_approval", "waiting_answer"):
                if not fresh and r["instruction"] == instruction:
                    return 200, _public(r)
                return 409, {"error": "another run is active for this selection", "run": _public(r)}
        run = new_run(cid, instruction, pid)
    try:
        return 200, _public(_launch(run, fresh))
    except Exception:
        with LOCK:
            run.update(state="failed", error="Could not start the run")
        raise


def _public(run: dict) -> dict:
    tf_url = os.getenv("TRUEFORGE_PUBLIC_URL", os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790")).rstrip("/")
    return {**run, "cost_inr": cache_backend.run_cost_inr(run["attempts"]),
            "session_url": f"{tf_url}/sessions/{run['session_id']}" if run.get("session_id") else None,
            "attempts": [{**a, "session_url": f"{tf_url}/sessions/{a['session_id']}" if a.get("session_id") else None} for a in run["attempts"]]}


def case_result(case_id: str) -> dict | None:
    from claimaudit import server
    d = server._case_dir(case_id)
    if not d:
        return None
    a = d / "audit.json"
    out = {"case_id": case_id, "audit": None, "mtime": None, "audited": server._audited(d), "actions": [], "plain": None}
    if a.exists():
        out["audit"], out["mtime"] = json.loads(a.read_text(encoding="utf-8")), a.stat().st_mtime
    box = Path(os.getenv("OUTBOX_DIR", "outbox"))
    for kind in ("insurer", "email", "ombudsman", "bima_bharosa", "mail"):
        for f in sorted((box / kind).glob(f"*-{case_id}-*.json")) if (box / kind).exists() else []:
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if j.get("case_id") == case_id:
                out["actions"].append({"kind": kind, "reference": j.get("reference"), "at": f.stat().st_mtime, "text": j.get("text", ""),
                                       **{k: j[k] for k in ("party", "to", "subject") if isinstance(j.get(k), str)}})
    from claimaudit import webapi
    out["plain"] = webapi.plain_for(case_id, d, out["audit"] if isinstance(out["audit"], dict) else None)
    return out


def allowed_origins() -> set[str]:
    """Local dev/preview pages, plus the deployed HTTPS origin(s) from LAUNCHER_ALLOWED_ORIGINS (comma-separated).
    The deployment's reverse proxy still forwards Host: localhost, so the DNS-rebinding guard below is unchanged."""
    extra = {o.strip().rstrip("/") for o in os.getenv("LAUNCHER_ALLOWED_ORIGINS", "").split(",") if o.strip()}
    return ALLOWED_ORIGINS | extra


LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}


def host_ok(host: str | None) -> bool:
    """DNS rebinding guard: a page on evil.example whose name now resolves to 127.0.0.1 still sends Host: evil.example.
    Only a loopback host name is served (any port: the Vite proxy forwards Host: localhost:3000)."""
    h = (host or "").strip().lower()
    name = h.rsplit(":", 1)[0] if not h.startswith("[") else h.split("]")[0] + "]"
    return name in LOCAL_HOSTS


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _host_refused(self) -> bool:
        if host_ok(self.headers.get("Host")):
            return False
        self.close_connection = True
        self._send(403, {"error": "host not allowed"})
        return True

    def _send(self, code: int, body):
        from claimaudit.webapi import Raw
        raw = isinstance(body, Raw)
        data = body.data if raw else json.dumps(body, default=str, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", body.ctype if raw else "application/json; charset=utf-8")
        for k, v in (body.headers.items() if raw else ()):
            self.send_header(k, v)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        from claimaudit import server, webapi
        if self._host_refused():
            return
        p, _, query = self.path.partition("?")
        p = p.rstrip("/")
        if p == "/api/health":
            return self._send(200, {"ok": True})
        if p == "/api/cache":
            _env()
            return self._send(200, cache_backend.stats())
        if p == "/api/config":
            _env()
            return self._send(200, {"models": [{"slot": s, "name": m, "label": short_model(m)} for s, m in model_chain()],
                                    "easy_model": os.getenv("EASY_MODEL", ""),
                                    "trueforge_url": os.getenv("TRUEFORGE_PUBLIC_URL", os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790")),
                                    "watchdog_seconds": watchdog_seconds()})
        if p == "/api/cases":
            return self._send(200, server.list_cases())
        if p == "/api/runs":
            with LOCK:
                return self._send(200, [_public(r) for r in sorted(RUNS.values(), key=lambda r: -r["started"])][:20])
        m = re.fullmatch(r"/api/runs/([a-f0-9]{10})", p)
        if m:
            with LOCK:
                r = RUNS.get(m.group(1))
                return self._send(200, _public(r)) if r else self._send(404, {"error": "unknown run"})
        m = re.fullmatch(r"/api/result/([A-Za-z0-9_-]{1,64})", p)
        if m:
            res = case_result(m.group(1))
            return self._send(200, res) if res else self._send(404, {"error": "unknown case"})
        out = webapi.route_get(p, query)
        if out:
            return self._send(*out)
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        from claimaudit import server
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.close_connection = True
            return self._send(400, {"error": "bad Content-Length"})
        p = self.path.split("?")[0].rstrip("/")
        from claimaudit import webapi
        # a claim upload carries its files; every other request is a short JSON message
        max_body = webapi.MAX_UPLOAD_BODY if p == "/api/cases" else MAX_BODY
        # Read the body (bounded) before any rejection: replying while it is still unread can make Windows reset the
        # socket before the client sees the status. Bodies over DRAIN_LIMIT are never read; the connection is closed.
        raw = self.rfile.read(size) if 0 < size <= max(max_body, DRAIN_LIMIT) else b""
        if self._host_refused():
            return
        origin = self.headers.get("Origin")
        if origin and origin not in allowed_origins():  # a page on another site may not start runs
            return self._send(403, {"error": "origin not allowed"})
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._send(415, {"error": "send JSON"})
        if size < 0 or size > max_body:
            self.close_connection = True
            return self._send(413, {"error": f"body too large (at most {max_body} bytes)"})
        try:
            body = json.loads(raw or b"{}")
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            return self._send(400, {"error": "bad JSON"})
        if re.fullmatch(r"/api/sessions/[^/]+/approval", p):
            supplied = self.headers.get("X-Approval-Code", "")
            if not supplied.isascii() or not secrets.compare_digest(supplied, self.server.approval_code):
                return self._send(401, {"error": "Enter the local approval code from the launcher terminal"})
        out = webapi.route_post(p, body)
        if out:
            return self._send(*out)
        if not isinstance(body, dict):
            return self._send(400, {"error": "send a JSON object"})
        m = re.fullmatch(r"/api/runs/([a-f0-9]{10})/retry", p)
        if m:
            old = RUNS.get(m.group(1))
            if not old:
                return self._send(404, {"error": "unknown run"})
            return self._send(*start_or_join(old["case_id"], old["instruction"], old.get("policy_id") or "", fresh=True))
        if p == "/api/runs/route":
            _env()
            msg = str(body.get("instruction") or "")
            pid = body.get("policy_id")
            task = task_for(msg, pid, str(body.get("case_id") or ""))
            candidate = dict(instruction=msg, task=task, case_id=str(body.get("case_id") or ""), policy_id=pid)
            return self._send(200, {"task": task, "standalone": answer_cache.standalone(candidate)})
        if p != "/api/runs":
            return self._send(404, {"error": "not found"})
        pid = str(body.get("policy_id") or "")
        if pid and not body.get("case_id"):
            from claimaudit.policy import load_policy
            if not webapi.POLICY.fullmatch(pid) or not load_policy(pid):
                return self._send(400, {"error": f"unknown policy '{pid}'"})
            instruction = " ".join(str(body.get("instruction") or "Give me a short overview of this policy").split())
            if not instruction or len(instruction) > MAX_INSTRUCTION:
                return self._send(400, {"error": f"instruction must be 1-{MAX_INSTRUCTION} characters"})
            return self._send(*start_or_join("", instruction, pid, fresh=body.get("fresh") is True))
        cid = str(body.get("case_id") or "")
        if not server._case_dir(cid):
            return self._send(400, {"error": f"unknown case '{cid}' (put the folder in cases/)"})
        instruction = " ".join(str(body.get("instruction") or f"Audit claim {cid}").split())
        if not instruction or len(instruction) > MAX_INSTRUCTION:
            return self._send(400, {"error": f"instruction must be 1-{MAX_INSTRUCTION} characters"})
        cid, problem = resolve_case(cid, instruction, case_names())
        if problem:
            return self._send(400, {"error": problem})
        return self._send(*start_or_join(cid, instruction, fresh=body.get("fresh") is True))


def serve(port: int | None = None) -> ThreadingHTTPServer | None:
    port = int(os.getenv("LAUNCHER_PORT", "8765") if port is None else port)
    if not port:
        return None
    host = "0.0.0.0" if os.getenv("CLAIMAUDIT_CONTAINER") == "1" else "127.0.0.1"
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.approval_code = secrets.token_urlsafe(16)
    print(f"Local web approval code for this launch: {httpd.approval_code}", flush=True)
    load_runs()
    threading.Thread(target=_saver, args=(runs_file(),), daemon=True).start()
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


if __name__ == "__main__":
    serve()
    print(f"launcher API on http://127.0.0.1:{os.getenv('LAUNCHER_PORT', '8765')}")
    threading.Event().wait()
