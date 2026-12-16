"""Register the MCP connector and create/update the agents in TrueForge: claim-auditor, claim-auditor-batch and
claim-escalation-watcher.
Usage: python scripts/setup_agent.py [--schedule]   (reads .env; the MCP server must be running)
--schedule also creates/updates the schedules: claim-inbox-watcher (hourly, PAUSED) and claim-escalation-watcher
(daily 09:00 IST, ACTIVE; every filing it drafts still waits for a human's approval)."""
import os
import sys
from pathlib import Path

from trueforge_sdk import TrueForge
from trueforge_sdk import types as T

ROOT = Path(__file__).resolve().parent.parent
PRELOAD = os.getenv("PRELOAD_TOOLS", "0") == "1"  # default: deferred tool loading (measured: ~17% fewer tokens)
GATED = ["save_extracted_bill", "set_row_category", "mark_accident", "save_policy_pack", "submit_grievance", "send_document_request",
         "file_bima_bharosa_complaint", "file_ombudsman_complaint"]
# Loaded upfront while every other tool stays deferred: each claim needs these, and a preloaded gated tool appears on the
# approval card under its own name (submit_grievance), not as the generic deferred call_tool.
CORE_TOOLS = ["check_escalation", "get_claim", "audit_claim", "verify_text", "read_bill_pdf"]
GATE_SELECTORS = ["@write", "@destructive"]  # belt and braces: any future tool that is not read-only is gated too
# One tool call per model step: the human answers and approves one row / one letter at a time, and nothing writes the
# same case file twice at once. PARALLEL_TOOL_CALLS=1 drops the setting (for a provider that rejects the parameter).
MODEL_PARAMS = {"temperature": 0} if os.getenv("PARALLEL_TOOL_CALLS") == "1" else {"temperature": 0, "parallel_tool_calls": False}
ITERATION_LIMIT = 40  # a claim audit needs ~6-12 steps; TrueForge's default is 512
# escalation watcher: only what it needs to find overdue grievances and file (gated) complaints. The read-only
# hypothetical / knowledge tools (what_if, compare_policies, room_limits, explain, search_policy) reach the main and batch
# agents through @all and are deliberately not listed here.
WATCHER_TOOLS = ["list_open_grievances", "escalation_picker", "check_escalation", "get_claim", "audit_claim", "verify_text",
                 "file_bima_bharosa_complaint", "file_ombudsman_complaint"]
WATCHER_DISABLED = ["submit_grievance", "send_document_request", "save_extracted_bill", "set_row_category", "mark_accident", "save_policy_pack"]
SCHEDULES = {  # name: (agent, cron, task, status)
    "claim-inbox-watcher": ("claim-auditor-batch", "0 * * * *", "Audit all new claims", "paused"),
    "claim-escalation-watcher": ("claim-escalation-watcher", "0 9 * * *", "Check open grievances and escalate overdue ones", "active"),
}


def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                if os.getenv("CLAIMAUDIT_CONTAINER") == "1" and k.strip() not in {
                    "XAI_API_KEY", "TRUEFOUNDRY_API_KEY", "ANTHROPIC_API_KEY", "AZURE_FOUNDRY_API_KEY",
                    "AZURE_FOUNDRY_ENDPOINT", "AZURE_FOUNDRY_MODEL",
                }:
                    continue  # Compose controls service URLs, ports and the shared connector token.
                if not os.environ.get(k.strip()):  # .env fills unset or empty vars; real env values win
                    os.environ[k.strip()] = v.strip()


def model_chain() -> list[str]:
    """Models in fallback order: MODEL_1 (MODEL_NAME is read as MODEL_1), MODEL_2 (empty = skipped), MODEL_3."""
    m1 = os.getenv("MODEL_1") or os.getenv("MODEL_NAME") or ""
    return [m for m in (m1, os.getenv("MODEL_2", ""), os.getenv("MODEL_3", "")) if m.strip()]


def manifest(model: str, connector: str, batch: bool = False, sub_agents: bool = True) -> T.AgentSpec:
    """batch=True: the inbox/batch agent. Every gated tool is disabled, so TrueForge itself guarantees it can only audit.
    sub_agents=False (batch only): the same agent with dynamic sub-agents turned off, so it audits the cases one by one
    (the sequential side of scripts/measure_fanout.py). No spec here sets response_format: the main agent must answer in
    markdown + the card, and TrueForge 0.188 has no response_format for dynamic sub-agents (see audit_row)."""
    # batch agent stays preloaded, so there is no deferred call_tool path that could route around disable_tools
    server = (T.McpServer(name=connector, enable_tools=["@all"], disable_tools=GATED, preload=True) if batch else
              T.McpServer(name=connector, enable_tools=["@all"], require_approval_for_tools=GATED + GATE_SELECTORS, preload=True) if PRELOAD
              else T.McpServer(name=connector, enable_tools=["@all"], require_approval_for_tools=GATED + GATE_SELECTORS,
                               preload_tools=CORE_TOOLS + GATED))
    return T.AgentSpec(
        model=T.FixedModel(type="fixed", name=model, params=dict(MODEL_PARAMS)),
        instructions=(ROOT / "agent" / ("batch_instructions.md" if batch else "instructions.md")).read_text(encoding="utf-8"),
        mcp_servers=[server],
        # memory off: a chat knows only its own session. Nothing learned in one chat can surface in another.
        config=T.RuntimeConfig(iteration_limit=80 if batch else ITERATION_LIMIT, memory=T.MemoryConfig(enabled=False),
                               **({} if sub_agents or not batch else {"dynamic_sub_agents": T.DynamicSubAgentsConfig(enabled=False)})),
    )


def watcher_manifest(model: str, connector: str) -> T.AgentSpec:
    """The escalation watcher: runs unattended on a schedule, so every filing tool stays gated (TrueForge pauses the run
    for a human) and every other action tool is disabled."""
    server = T.McpServer(name=connector, enable_tools=WATCHER_TOOLS, disable_tools=WATCHER_DISABLED,
                         require_approval_for_tools=GATED + GATE_SELECTORS, preload=True)
    return T.AgentSpec(
        model=T.FixedModel(type="fixed", name=model, params=dict(MODEL_PARAMS)),
        instructions=(ROOT / "agent" / "escalation_instructions.md").read_text(encoding="utf-8"),
        mcp_servers=[server],
        config=T.RuntimeConfig(iteration_limit=ITERATION_LIMIT, memory=T.MemoryConfig(enabled=False)),
    )


def upsert_schedule(tf, name: str) -> str:
    """Create or update one of SCHEDULES by exact name. Returns 'created' or 'updated'."""
    agent, cron, task, status = SCHEDULES[name]
    m = T.ScheduleManifest(cron=cron, task=task, timezone="Asia/Kolkata", status=status)
    found = [x for x in tf.schedules.list() if x.name == name]
    if found:
        tf.schedules.update(schedule_id=found[0].id, manifest=m, name=name)
        return "updated"
    tf.schedules.create(agent_name=agent, name=name, manifest=m)
    return "created"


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
    host = "mcp" if os.getenv("CLAIMAUDIT_CONTAINER") == "1" else "127.0.0.1"
    url = f"http://{host}:{os.getenv('MCP_PORT', '8000')}/mcp"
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
    upsert_agent(tf, "claim-escalation-watcher", "Daily: finds overdue grievances and drafts Bima Bharosa / Ombudsman "
                 "complaints; every filing waits for approval.", watcher_manifest(model, connector))
    if "--schedule-paused" in sys.argv:
        existing = {s.name for s in tf.schedules.list()}
        for name, (agent, cron, task, _) in SCHEDULES.items():
            if name not in existing:
                schedule = T.ScheduleManifest(cron=cron, task=task, timezone="Asia/Kolkata", status="paused")
                tf.schedules.create(agent_name=agent, name=name, manifest=schedule)
                print(f"created paused schedule {name}")
    elif "--schedule" in sys.argv:
        print(f"schedule claim-inbox-watcher {upsert_schedule(tf, 'claim-inbox-watcher')} "
              "(hourly, PAUSED: use 'Run now' or resume it in Schedules)")
        print(f"schedule claim-escalation-watcher {upsert_schedule(tf, 'claim-escalation-watcher')} "
              "(daily 09:00 Asia/Kolkata, ACTIVE: each run pauses for your approval before anything is filed)")
    public = os.getenv("TRUEFORGE_PUBLIC_URL", "http://localhost:8790")
    print(f"Open {public} -> Agents -> claim-auditor -> Try, then type: Audit claim <case_id>")


if __name__ == "__main__":
    main()
