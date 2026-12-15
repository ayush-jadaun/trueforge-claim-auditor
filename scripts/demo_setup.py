"""Pre-demo go/no-go: checks TrueForge, the MCP tools server (and that it refuses calls without its secret), the launcher
and page, every model in the fallback chain, both agents and their approval config, resets run state, and runs the
offline test set. Usage: python scripts/demo_setup.py [--ping]   (exit code 0 = GO)
--ping also sends one tiny message to each model through TrueForge (a few hundred tokens each) to prove it answers.
The escalation watcher agent and its daily schedule are reported as WARN (never NO-GO) when missing."""
import ipaddress
import json
import os
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
from setup_agent import GATED, load_env  # noqa: E402

load_env()
ok = True


def check(name: str, passed: bool, hint: str = "") -> None:
    global ok
    ok &= passed
    print(f"[{'GO ' if passed else 'NO '}] {name}" + ("" if passed else f"  -> {hint}"))


def status(url: str, data: bytes | None = None, headers: dict | None = None) -> int:
    """HTTP status, or 0 if nothing answered."""
    try:
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json",
                                                               "Accept": "application/json, text/event-stream", **(headers or {})})
        return urllib.request.urlopen(req, timeout=5).status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def reachable(url: str, data: bytes | None = None) -> bool:
    return status(url, data) != 0


def warn(name: str, passed: bool, hint: str = "") -> None:
    print(f"[{'GO ' if passed else 'WARN'}] {name}" + ("" if passed else f"  -> {hint}"))


NAT64 = ipaddress.ip_network("64:ff9b::/96")


def host_problem(host: str) -> str:
    """Why TrueForge's SSRF guard would block this public model host, or '' if it won't."""
    try:
        addrs = {ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, 443)}
    except OSError:
        return "does not resolve (DNS)"
    if any(a.version == 6 and a in NAT64 for a in addrs):
        return "resolves to a NAT64 address (64:ff9b::/96, an IPv6-only network)"
    if any(a.is_private or a.is_loopback or a.is_link_local for a in addrs):
        return "resolves to a private address"
    return ""


def model_hosts(tf, chain: list[str]) -> dict:
    """{host: problem} for the provider of each model in the fallback chain (read from TrueForge's provider settings)."""
    from urllib.parse import urlparse
    providers = {p.name: p for p in tf.settings.model_providers.list().data}
    out = {}
    for model in chain:
        p = providers.get(model.split("/")[0])
        url = getattr(getattr(p, "manifest", None), "base_url", None) if p else None
        host = urlparse(url).hostname if url else None
        if host and host not in ("localhost", "127.0.0.1") and host not in out:
            out[host] = host_problem(host)
    return out


base = os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790")
check("TrueForge reachable", reachable(base), "start it: python -m scripts.start_trueforge")
mcp = f"http://127.0.0.1:{os.getenv('MCP_PORT', '8000')}/mcp"
check("MCP tools server reachable", reachable(mcp, b"{}"), "start it: python -m claimaudit.server")
if reachable(mcp, b"{}"):
    check("MCP server refuses calls without its secret (401)", status(mcp, b"{}") == 401, "restart python -m claimaudit.server (current version)")
launcher = f"http://127.0.0.1:{os.getenv('LAUNCHER_PORT', '8765')}/api/health"
check("launcher API reachable", status(launcher) == 200, "it starts with python -m claimaudit.server (LAUNCHER_PORT must not be 0)")
warn("web app reachable on :3000", status("http://localhost:3000/") == 200, "npm --prefix web install && npm --prefix web run dev")

if ok:
    from trueforge_sdk import TrueForge
    tf = TrueForge(base_url=base, token=os.getenv("TRUEFORGE_TOKEN") or None, timeout=30)
    models = [m.name for m in tf.models.list().data]
    from setup_agent import manifest, model_chain
    chain = model_chain()
    check("MODEL_1 set", bool(chain), "set MODEL_1 in .env")
    easy = os.getenv("EASY_MODEL", "").strip()
    if easy and easy not in chain:
        chain.append(easy)
    hosts = model_hosts(tf, chain)
    need = sorted(h for h, why in hosts.items() if why)
    for h, why in hosts.items():
        warn(f"model host {h} reachable through TrueForge's outbound guard", not why,
             f"{why}: TrueForge blocks it unless it is allow-listed")
    if need:
        line = json.dumps(["localhost", "127.0.0.1", *need]).replace(" ", "")
        print(f"       start TrueForge with:  OUTBOUND_URL_ALLOWED_HOSTS='{line}' npx -y @truefoundry/trueforge@0.188.0")
    for i, model in enumerate(chain, 1):
        label = "EASY_MODEL" if model == easy else f"model {i}"
        check(f"{label} {model} configured in TrueForge", model in models,
              "run python scripts/setup_models.py or add it in Settings -> Models")
        if "--ping" in sys.argv and model in models:
            reply, err = "", ""
            try:
                spec = manifest(model, os.getenv("MCP_CONNECTOR_NAME", "claim-auditor-tools"))
                spec.mcp_servers = []
                sid = tf.sessions.create(agent={"spec": spec}, metadata={"purpose": "health-check"}).data.id
                with tf.sessions.create_turn_stream(session_id=sid, input=[{"type": "user.message", "content": [
                        {"type": "text", "text": "Health check: reply with the single word OK."}]}]) as st:
                    for ev in st:
                        if ev.type == "turn.done":
                            err = "" if ev.state.status == "done" else (getattr(ev.state, "message", "") or ev.state.status)
                for t in tf.sessions.list_turns(session_id=sid):  # the streamed text comes in deltas; read the stored message
                    for e in tf.sessions.list_turn_events(session_id=sid, turn_id=t.id, order="asc"):
                        if e.type == "model.message" and e.content:
                            reply = e.content if isinstance(e.content, str) else " ".join(
                                getattr(c, "text", "") or "" for c in e.content)
                tf.sessions.delete(session_id=sid)
            except Exception as e:
                err = str(e)
            hint = ("model host blocked? add it to OUTBOUND_URL_ALLOWED_HOSTS and restart TrueForge (see docs/dry-run.md)"
                    if "allowed" in err.lower() or "ssrf" in err.lower() or "connect" in err.lower() else err[:160])
            check(f"{label} answers ({reply.strip()[:20] or 'no reply'})", bool(reply.strip()) and not err, hint)
    subprocess.run([sys.executable, str(ROOT / "scripts" / "setup_agent.py")], check=False, capture_output=True)
    agents = {a.name: a for a in tf.agents.list()}
    for name in ("claim-auditor", "claim-auditor-batch"):
        check(f"agent {name} exists", name in agents, "run python scripts/setup_agent.py")
    if "claim-auditor" in agents:
        srv = tf.agents.get(agent_id=agents["claim-auditor"].id).data.manifest.mcp_servers[0]
        check(f"all {len(GATED)} action tools need approval", set(GATED) <= set(srv.require_approval_for_tools or []), "re-run setup_agent.py")
    if "claim-auditor-batch" in agents:
        srv = tf.agents.get(agent_id=agents["claim-auditor-batch"].id).data.manifest.mcp_servers[0]
        check("batch agent cannot act", set(srv.disable_tools or []) == set(GATED), "re-run setup_agent.py")
    # the escalation watcher is optional for the demo: WARN, never NO-GO
    warn("agent claim-escalation-watcher exists", "claim-escalation-watcher" in agents, "run python scripts/setup_agent.py")
    try:
        sched = {x.name: x for x in tf.schedules.list()}
    except Exception:
        sched = {}
    w = sched.get("claim-escalation-watcher")
    w_status = str(getattr(getattr(getattr(w, "manifest", None), "status", None), "value", "") or "") if w else ""
    warn("schedule claim-escalation-watcher exists and is active", bool(w) and w_status == "active",
         "run python scripts/setup_agent.py --schedule" if not w else f"it is {w_status or 'not active'}: resume it in Schedules")
    tools = [t["name"] if isinstance(t, dict) else t.name for t in tf.mcp_servers.list_tools(name=os.getenv("MCP_CONNECTOR_NAME", "claim-auditor-tools")).data]
    check(f"TrueForge sees the MCP tools ({len(tools)})", len(tools) >= 19, "is the MCP server the current version? restart it")

print(subprocess.run([sys.executable, str(ROOT / "scripts" / "reset_demo.py")], capture_output=True, text=True).stdout.strip())
score = subprocess.run([sys.executable, "-m", "claimaudit.score"], cwd=ROOT, capture_output=True, text=True)
last = score.stdout.strip().splitlines()[-1] if score.stdout.strip() else score.stderr[-200:]
check(f"offline test set: {last}", score.returncode == 0, "see python -m claimaudit.score")
print("\nReminder: imported policies are kept; run 'Import policy metro-care.pdf' live before 'Audit claim sample-policy-pdf' if it is not imported.")
print("\nGO" if ok else "\nNO-GO — fix the items above")
sys.exit(0 if ok else 1)
