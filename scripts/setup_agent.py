"""Register the MCP connector and create/update the 'claim-auditor' agent in TrueForge.
Usage: python scripts/setup_agent.py      (reads .env; the MCP server must be running)"""
import os
import sys
from pathlib import Path

from trueforge_sdk import TrueForge
from trueforge_sdk import types as T

ROOT = Path(__file__).resolve().parent.parent
PRELOAD = os.getenv("PRELOAD_TOOLS", "0") == "1"  # default: deferred tool loading (measured: ~17% fewer tokens)
GATED = ["save_extracted_bill", "set_row_category", "save_policy_pack", "submit_grievance", "send_document_request",
         "file_bima_bharosa_complaint", "file_ombudsman_complaint"]
GATE_SELECTORS = ["@write", "@destructive"]  # belt and braces: any future tool that is not read-only is gated too
ITERATION_LIMIT = 40  # a claim audit needs ~6-12 steps; TrueForge's default is 512


def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                if not os.environ.get(k.strip()):  # .env fills unset or empty vars; real env values win
                    os.environ[k.strip()] = v.strip()


def model_chain() -> list[str]:
    """Models in fallback order: MODEL_1 (MODEL_NAME is read as MODEL_1), MODEL_2 (empty = skipped), MODEL_3."""
    m1 = os.getenv("MODEL_1") or os.getenv("MODEL_NAME") or ""
    return [m for m in (m1, os.getenv("MODEL_2", ""), os.getenv("MODEL_3", "")) if m.strip()]


def manifest(model: str, connector: str, batch: bool = False) -> T.AgentSpec:
    """batch=True: the inbox/batch agent. Every gated tool is disabled, so TrueForge itself guarantees it can only audit."""
    # batch agent stays preloaded, so there is no deferred call_tool path that could route around disable_tools
    server = (T.McpServer(name=connector, enable_tools=["@all"], disable_tools=GATED, preload=True) if batch else
              T.McpServer(name=connector, enable_tools=["@all"], require_approval_for_tools=GATED + GATE_SELECTORS, preload=PRELOAD))
    return T.AgentSpec(
        model=T.FixedModel(type="fixed", name=model, params={"temperature": 0}),
        instructions=(ROOT / "agent" / ("batch_instructions.md" if batch else "instructions.md")).read_text(encoding="utf-8"),
        mcp_servers=[server],
        config=T.RuntimeConfig(iteration_limit=80 if batch else ITERATION_LIMIT),
    )


def upsert_agent(tf, name: str, desc: str, spec) -> None:
    existing = [a for a in tf.agents.list(agent_name=name) if a.name == name]  # the server filter matches substrings
    if existing:
        tf.agents.update(agent_id=existing[0].id, manifest=spec, description=desc)
        print(f"updated agent {name}")
    else:
        tf.agents.create(name=name, description=desc, manifest=spec)
        print(f"created agent {name}")


def main():
    load_env()
    chain, connector = model_chain(), os.getenv("MCP_CONNECTOR_NAME", "claim-auditor-tools")
    if not chain:
        sys.exit("Set MODEL_1 in .env (a model FQN shown in TrueForge Settings -> Models)")
    model = chain[0]
    tf = TrueForge(base_url=os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790"),
                   token=os.getenv("TRUEFORGE_TOKEN") or None, timeout=60)
    url = f"http://127.0.0.1:{os.getenv('MCP_PORT', '8000')}/mcp"
    sys.path.insert(0, str(ROOT))
    from claimaudit.security import HEADER, get_or_create_token  # the MCP server refuses requests without this secret
    tf.settings.mcp_servers.create_or_update(manifest=T.RemoteMcpServerManifest(
        type="remote", name=connector, url=url, description="Health claim audit tools (local)",
        auth=T.McpServerHeaderAuth(type="header", headers={HEADER: get_or_create_token()})))
    print(f"connector '{connector}' -> {url}")
    upsert_agent(tf, "claim-auditor", "Audits Indian health-insurance claims against policy wording; grievances need approval.",
                 manifest(model, connector))
    upsert_agent(tf, "claim-auditor-batch", "Audits all new claims in parallel (sub-agents); cannot take actions.",
                 manifest(model, connector, batch=True))
    if "--schedule" in sys.argv:
        sched = [x for x in tf.schedules.list() if x.name == "claim-inbox-watcher"]
        m = T.ScheduleManifest(cron="0 * * * *", task="Audit all new claims", timezone="Asia/Kolkata", status="paused")
        if sched:
            tf.schedules.update(schedule_id=sched[0].id, manifest=m, name="claim-inbox-watcher")
        else:
            tf.schedules.create(agent_name="claim-auditor-batch", name="claim-inbox-watcher", manifest=m)
        print("schedule claim-inbox-watcher (hourly, created PAUSED: use 'Run now' or resume it in Schedules)")
    print("Open http://localhost:8790 -> Agents -> claim-auditor -> Try, then type: Audit claim <case_id>")


if __name__ == "__main__":
    main()
