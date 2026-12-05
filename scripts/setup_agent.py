"""Register the MCP connector and create/update the 'claim-auditor' agent in TrueForge.
Usage: python scripts/setup_agent.py      (reads .env; the MCP server must be running)"""
import os
import sys
from pathlib import Path

from trueforge_sdk import TrueForge
from trueforge_sdk import types as T

ROOT = Path(__file__).resolve().parent.parent
GATED = ["save_extracted_bill", "set_row_category", "submit_grievance", "send_document_request"]


def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                if not os.environ.get(k.strip()):  # .env fills unset or empty vars; real env values win
                    os.environ[k.strip()] = v.strip()


def manifest(model: str, connector: str) -> T.AgentSpec:
    return T.AgentSpec(
        model=T.FixedModel(type="fixed", name=model, params={"temperature": 0}),
        instructions=(ROOT / "agent" / "instructions.md").read_text(encoding="utf-8"),
        mcp_servers=[T.McpServer(name=connector, enable_tools=["@all"], require_approval_for_tools=GATED, preload=True)],
    )


def main():
    load_env()
    model, connector = os.getenv("MODEL_NAME"), os.getenv("MCP_CONNECTOR_NAME", "claim-auditor-tools")
    if not model:
        sys.exit("Set MODEL_NAME in .env (a model FQN shown in TrueForge Settings -> Models)")
    tf = TrueForge(base_url=os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790"),
                   token=os.getenv("TRUEFORGE_TOKEN") or None, timeout=60)
    url = f"http://127.0.0.1:{os.getenv('MCP_PORT', '8000')}/mcp"
    tf.settings.mcp_servers.create_or_update(manifest=T.RemoteMcpServerManifest(
        type="remote", name=connector, url=url, description="Health claim audit tools (local)"))
    print(f"connector '{connector}' -> {url}")
    spec = manifest(model, connector)
    existing = [a for a in tf.agents.list(agent_name="claim-auditor")]
    desc = "Audits Indian health-insurance claims against policy wording; grievances need approval."
    if existing:
        tf.agents.update(agent_id=existing[0].id, manifest=spec, description=desc)
        print("updated agent claim-auditor")
    else:
        tf.agents.create(name="claim-auditor", description=desc, manifest=spec)
        print("created agent claim-auditor")
    print("Open http://localhost:8790 -> Agents -> claim-auditor -> Try, then type: Audit claim <case_id>")


if __name__ == "__main__":
    main()
