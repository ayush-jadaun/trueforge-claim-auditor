"""Measure the batch agent's fan-out: the same named cases audited sequentially (sub-agents turned off) and in parallel
(one dynamic sub-agent per case), through TrueForge. Records wall-clock seconds, model calls ("turns"), sub-agents
and tokens for each, then writes docs/fanout.json and the fan-out table in docs/results.md.

Usage: python scripts/measure_fanout.py --cases c18-letter-agrees,c19-letter-overdeducts-pdf,c25-letter-pharmacy-proportionate [--runs 1]
       [--model <fqn>] [--dry-run]
This COSTS MODEL CALLS (2 x runs sessions). The batch agent has every gated tool disabled, so nothing is ever sent; it
only refreshes each case's audit.json. Reads .env (TRUEFORGE_BASE_URL, MODEL_1, MCP_CONNECTOR_NAME). The MCP server
(python -m claimaudit.server) and TrueForge must be running.
"""
import argparse
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import setup_agent  # noqa: E402

CASE = re.compile(r"[A-Za-z0-9_-]{1,64}")
OUT = ROOT / "docs" / "fanout.json"
RESULTS = ROOT / "docs" / "results.md"
START, END = "<!-- fanout:start -->", "<!-- fanout:end -->"
MODES = ("sequential", "fanout")
DONE = ("done", "error", "cancelled", "failed")


def parse_cases(text: str, cases_dir: Path) -> list[str]:
    ids = [c.strip() for c in (text or "").split(",") if c.strip()]
    if len(ids) < 2:
        raise SystemExit("--cases needs at least 2 case ids (comma-separated)")
    bad = [c for c in ids if not CASE.fullmatch(c) or not (cases_dir / c).is_dir()]
    if bad:
        raise SystemExit(f"unknown case(s): {', '.join(bad)} (folders in {cases_dir})")
    if len(set(ids)) != len(ids):
        raise SystemExit("--cases lists a case twice")
    return ids


def instruction(mode: str, cases: list[str]) -> str:
    ids = ", ".join(cases)
    if mode == "sequential":
        return f"Audit only these claims, one by one, yourself: {ids}"
    return f"Audit only these claims: {ids}"


def spec_for(mode: str, model: str, connector: str):
    return setup_agent.manifest(model, connector, batch=True, sub_agents=(mode == "fanout"))


def _g(o, k, default=None):
    v = o.get(k, default) if isinstance(o, dict) else getattr(o, k, default)
    return default if v is None else v


def _status(ev) -> str:
    st = _g(_g(ev, "state"), "status")
    return str(getattr(st, "value", st))


def measure_once(tf, spec, text: str, label: str, clock=time.monotonic) -> dict:
    """One fresh session, one turn. Never answers an approval or a question: if the turn pauses, it is cancelled."""
    sid = tf.sessions.create(agent={"spec": spec}, metadata={"launcher": "measure_fanout", "mode": label}).data.id
    try:
        tf.sessions.update(session_id=sid, title=f"Fan-out measure · {label}"[:50])
    except Exception:
        pass  # the title is cosmetic
    inp = [{"type": "user.message", "content": [{"type": "text", "text": text}]}]
    turn_id, status, metrics = None, None, None
    t0 = clock()
    with tf.sessions.create_turn_stream(session_id=sid, input=inp) as stream:
        for ev in stream:
            t = _g(ev, "type")
            if t == "turn.created":
                turn_id = _g(ev, "turn_id")
            elif t in ("tool.approval_required", "tool.response_required"):
                status = "paused"
                break
            elif t in ("turn.update", "turn.done"):
                metrics = _g(_g(ev, "state"), "metrics", metrics)
                s = _status(ev)
                if s in DONE or s == "paused":
                    status = s
                    break
    seconds = round(clock() - t0, 1)
    if status != "done":
        try:
            tf.sessions.cancel(session_id=sid)
        except Exception:
            pass
    calls, threads = 0, set()
    if turn_id:
        for ev in tf.sessions.list_turn_events(session_id=sid, turn_id=turn_id, order="asc"):
            if _g(ev, "type") == "model.message":
                calls += 1
                threads.add(_g(ev, "thread_id", "main"))
    return {"session_id": sid, "status": status or "unknown", "seconds": seconds, "turns": calls,
            "sub_agents": len(threads - {"main"}), "tokens_in": _g(metrics, "total_input_tokens", 0) or 0,
            "tokens_out": _g(metrics, "total_output_tokens", 0) or 0}


def _summary(runs: list[dict]) -> dict:
    ok = [r for r in runs if r["status"] == "done"] or runs
    med = lambda k: round(statistics.median(r[k] for r in ok), 1) if ok else None  # noqa: E731
    return {"seconds": med("seconds"), "turns": med("turns"), "sub_agents": med("sub_agents"), "tokens_in": med("tokens_in"),
            "tokens_out": med("tokens_out"), "all_done": all(r["status"] == "done" for r in runs), "runs": runs}


def measure(tf, cases: list[str], model: str, connector: str, runs: int = 1, clock=time.monotonic, log=print) -> dict:
    out = {m: [] for m in MODES}
    for i in range(runs):
        for mode in MODES:
            log(f"run {i + 1}/{runs} {mode}: {len(cases)} cases ...")
            r = measure_once(tf, spec_for(mode, model, connector), instruction(mode, cases), mode, clock)
            log(f"  {r['status']} in {r['seconds']} s, {r['turns']} model calls, {r['sub_agents']} sub-agents, "
                f"{r['tokens_in']}+{r['tokens_out']} tokens")
            out[mode].append(r)
    seq, fan = _summary(out["sequential"]), _summary(out["fanout"])
    speedup = round(seq["seconds"] / fan["seconds"], 2) if seq["seconds"] and fan["seconds"] else None
    return {"measured_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"), "model": model,
            "cases": cases, "runs": runs, "sequential": seq, "fanout": fan, "speedup": speedup,
            "valid": seq["all_done"] and fan["all_done"]}


def table(r: dict) -> str:
    s, f = r["sequential"], r["fanout"]
    lines = [START, "## Batch fan-out (measured)", "",
             f"{len(r['cases'])} claims ({', '.join(r['cases'])}), model `{r['model']}`, {r['runs']} run(s) each, "
             f"measured {r['measured_at']} by `scripts/measure_fanout.py` (median of runs)." +
             ("" if r["valid"] else " **Not every run finished: treat these numbers as incomplete.**"), "",
             "| Mode | Wall clock (s) | Model calls | Sub-agents | Tokens in | Tokens out |", "|---|---|---|---|---|---|",
             f"| Sequential (sub-agents off) | {s['seconds']} | {s['turns']} | {s['sub_agents']} | {s['tokens_in']} | {s['tokens_out']} |",
             f"| Fan-out (one sub-agent per claim) | {f['seconds']} | {f['turns']} | {f['sub_agents']} | {f['tokens_in']} | {f['tokens_out']} |",
             "", f"Speed-up: **{r['speedup']}x**" if r["speedup"] else "Speed-up: not available", END]
    return "\n".join(lines)


def write(r: dict, out: Path = OUT, results: Path = RESULTS) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(r, indent=2), encoding="utf-8")
    md = results.read_text(encoding="utf-8") if results.exists() else "# Results\n"
    block = table(r)
    if START in md and END in md:
        md = md[:md.index(START)] + block + md[md.index(END) + len(END):]
    else:
        md = md.rstrip() + "\n\n" + block + "\n"
    results.write_text(md, encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cases", required=True, help="comma-separated case ids (at least 2)")
    ap.add_argument("--runs", type=int, default=1, help="runs per mode (default 1)")
    ap.add_argument("--model", default="", help="model FQN (default MODEL_1 from .env)")
    ap.add_argument("--dry-run", action="store_true", help="print what would run; make no TrueForge calls")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    setup_agent.load_env()
    if not 1 <= a.runs <= 5:
        raise SystemExit("--runs must be 1-5")
    cases = parse_cases(a.cases, Path(os.getenv("CASES_DIR", str(ROOT / "cases"))))
    model = a.model or (setup_agent.model_chain() or [""])[0]
    if not model:
        raise SystemExit("Set MODEL_1 in .env or pass --model")
    connector = os.getenv("MCP_CONNECTOR_NAME", "claim-auditor-tools")
    if a.dry_run:
        for mode in MODES:
            print(f"{mode}: {a.runs} session(s) on {model}: {instruction(mode, cases)!r}")
        return
    from trueforge_sdk import TrueForge
    tf = TrueForge(base_url=os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790"), token=os.getenv("TRUEFORGE_TOKEN") or None,
                   timeout=900)
    r = measure(tf, cases, model, connector, a.runs)
    write(r)
    print(f"Sequential {r['sequential']['seconds']} s · Parallel {r['fanout']['seconds']} s · {r['speedup']}x faster"
          f"{'' if r['valid'] else ' (some runs did not finish)'}")
    print(f"wrote {OUT.relative_to(ROOT)} and the table in {RESULTS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
