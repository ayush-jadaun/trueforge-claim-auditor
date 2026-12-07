"""Pre-demo go/no-go: checks TrueForge, the MCP tools server, the model, both agents and their approval config, resets
run state, and runs the offline test set. Usage: python scripts/demo_setup.py   (exit code 0 = GO)"""
import os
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


def reachable(url: str, data: bytes | None = None) -> bool:
    try:
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        urllib.request.urlopen(req, timeout=5)
        return True
    except urllib.error.HTTPError:
        return True  # server answered (e.g. 400 for an empty MCP request)
    except Exception:
        return False


base = os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790")
check("TrueForge reachable", reachable(base), "start it: OUTBOUND_URL_ALLOWED_HOSTS='[\"localhost\",\"127.0.0.1\"]' npx -y @truefoundry/trueforge@0.188.0")
mcp = f"http://127.0.0.1:{os.getenv('MCP_PORT', '8000')}/mcp"
check("MCP tools server reachable", reachable(mcp, b"{}"), "start it: python -m claimaudit.server")

if ok:
    from trueforge_sdk import TrueForge
    tf = TrueForge(base_url=base, token=os.getenv("TRUEFORGE_TOKEN") or None, timeout=30)
    models = [m.name for m in tf.models.list().data]
    model = os.getenv("MODEL_1") or os.getenv("MODEL_NAME", "")
    check(f"model {model} configured", model in models, "run python scripts/setup_models.py or add it in Settings -> Models")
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
    tools = [t["name"] if isinstance(t, dict) else t.name for t in tf.mcp_servers.list_tools(name=os.getenv("MCP_CONNECTOR_NAME", "claim-auditor-tools")).data]
    check(f"TrueForge sees the MCP tools ({len(tools)})", len(tools) >= 19, "is the MCP server the current version? restart it")

print(subprocess.run([sys.executable, str(ROOT / "scripts" / "reset_demo.py")], capture_output=True, text=True).stdout.strip())
score = subprocess.run([sys.executable, "-m", "claimaudit.score"], cwd=ROOT, capture_output=True, text=True)
last = score.stdout.strip().splitlines()[-1] if score.stdout.strip() else score.stderr[-200:]
check(f"offline test set: {last}", score.returncode == 0, "see python -m claimaudit.score")
print("\nReminder: imported policies are kept; run 'Import policy metro-care.pdf' live before 'Audit claim sample-policy-pdf' if it is not imported.")
print("\nGO" if ok else "\nNO-GO — fix the items above")
sys.exit(0 if ok else 1)
