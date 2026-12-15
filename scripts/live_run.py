"""Run one message through a TrueForge agent, auto-approving gated tools and answering questions with the first option.
Usage: python scripts/live_run.py "<message>" [--agent claim-auditor] [--deny] [--answer "<option prefix>"]"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from claimaudit.launcher import initial_connect_timeout, starts_work  # noqa: E402
from scripts.setup_agent import load_env  # noqa: E402
from trueforge_sdk import TrueForge  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("message")
ap.add_argument("--agent", default="claim-auditor")
ap.add_argument("--deny", action="store_true", help="deny every approval instead of allowing")
ap.add_argument("--deny-first", default="", metavar="REASON", help="deny the first approval with this reason, allow the rest")
ap.add_argument("--answer", default="", help="answer questions with the option starting with this text (default: first option)")
a = ap.parse_args()
sys.stdout.reconfigure(encoding="utf-8")
load_env()
tf = TrueForge(base_url=os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790"), token=os.getenv("TRUEFORGE_TOKEN") or None, timeout=900)
for attempt in range(2):
    started, error = False, ""
    sid = tf.sessions.create(agent={"name": a.agent}).data.id
    inp, turn_id, last_id, sub = [{"type": "user.message", "content": [{"type": "text", "text": a.message}]}], None, None, None
    while True:
        pending, asks, status = [], [], None
        with (tf.sessions.create_turn_stream(session_id=sid, input=inp) if inp else sub) as s:
            for ev in s:
                last_id = ev.id
                started = started or starts_work(ev.type)
                if ev.type == "turn.created":
                    turn_id = ev.turn_id
                if ev.type == "tool.approval_required":
                    pending += [(ev.thread_id, c.id) for c in ev.tool_calls]
                if ev.type == "tool.response_required":
                    asks += [(ev.thread_id, c.id) for c in ev.tool_calls]
                if ev.type in ("turn.update", "turn.done"):
                    status = ev.state.status
                    if status != "running":
                        break
        if status != "paused" or not (pending or asks):
            break
        calls = {}
        for ev in tf.sessions.list_turn_events(session_id=sid, turn_id=turn_id, order="asc"):
            if ev.type == "model.message" and ev.tool_calls:
                calls.update({c.id: c.function for c in ev.tool_calls})
        events = []
        for t, c in pending:
            print(f"APPROVAL {calls[c].name}: {str(calls[c].arguments)[:300]}")
            if a.deny_first:
                decision, a.deny_first = {"status": "deny", "reason": a.deny_first}, ""
                print(f"  -> DENIED with reason: {decision['reason']}")
            else:
                decision = {"status": "deny", "reason": "denied in test"} if a.deny else {"status": "allow"}
            events.append({"type": "user.tool_approval", "thread_id": t, "tool_call_id": c, "approval": decision})
        for t, c in asks:
            q = json.loads(calls[c].arguments or "{}")
            opts = q.get("options") or ["ok"]
            pick = next((o for o in opts if o.lower().startswith(a.answer.lower())), opts[0]) if a.answer else opts[0]
            print(f"QUESTION {q.get('question')} -> {pick}")
            events.append({"type": "user.tool_response", "thread_id": t, "tool_call_id": c, "content": pick})
        sub = tf.sessions.subscribe_to_turn(session_id=sid, turn_id=turn_id, after_event_id=last_id, request_options={"timeout_in_seconds": 900})
        tf.sessions.create_turn_events(session_id=sid, turn_id=turn_id, events=events)
        inp = None
    final, tokens = "", 0
    for t in tf.sessions.list_turns(session_id=sid):
        m = t.state.metrics
        tokens += ((m.total_input_tokens or 0) + (m.total_output_tokens or 0)) if m else 0
        for ev in tf.sessions.list_turn_events(session_id=sid, turn_id=t.id, order="asc"):
            if ev.type == "model.message" and ev.thread_id == "main":
                for c in ev.tool_calls or []:
                    print("CALL", c.function.name)
                if ev.content and not ev.tool_calls:
                    final = str(ev.content)
        if t.state.status == "error":
            error = t.state.message or "model error"
            print("TURN ERROR", error)
    print(f"session={sid} status={status} tokens={tokens}")
    if status == "error" and not attempt and initial_connect_timeout(error, started, tokens):
        print("Provider connection timed out before output. Retrying once in 3 seconds.", flush=True)
        time.sleep(3)
        continue
    print("FINAL:\n" + final)
    if status != "done" or not final.strip():
        sys.exit("No completed final response.")
    break
