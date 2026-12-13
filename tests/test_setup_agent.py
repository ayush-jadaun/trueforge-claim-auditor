import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import setup_agent  # noqa: E402


class FakeAgents:
    def __init__(self):
        self.items = [SimpleNamespace(id="b", name="claim-auditor-batch"), SimpleNamespace(id="m", name="claim-auditor")]
        self.updated, self.created = [], []

    def list(self, agent_name=None):  # TrueForge's filter matches substrings, like the real server
        return [a for a in self.items if agent_name is None or agent_name in a.name]

    def update(self, agent_id, manifest, description):
        self.updated.append(agent_id)

    def create(self, name, description, manifest):
        self.created.append(name)


def test_upsert_updates_exact_name_only():
    tf = SimpleNamespace(agents=FakeAgents())
    setup_agent.upsert_agent(tf, "claim-auditor", "d", None)
    assert tf.agents.updated == ["m"] and tf.agents.created == []


def test_main_agent_gates_every_consequential_tool():
    spec = setup_agent.manifest("x/y", "c")
    gated = set(spec.mcp_servers[0].require_approval_for_tools) - set(setup_agent.GATE_SELECTORS)
    assert "@destructive" in spec.mcp_servers[0].require_approval_for_tools
    from claimaudit import server
    destructive = {t.name for t in server.mcp._tool_manager.list_tools() if t.annotations.destructive_hint}
    assert destructive == gated == set(setup_agent.GATED)
    batch = setup_agent.manifest("x/y", "c", batch=True)
    assert set(batch.mcp_servers[0].disable_tools) == destructive


def test_step_limit_and_model_chain(monkeypatch):
    assert setup_agent.manifest("x/y", "c").config.iteration_limit == setup_agent.ITERATION_LIMIT == 40
    for k in ("MODEL_1", "MODEL_2", "MODEL_3", "MODEL_NAME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MODEL_NAME", "a/m1")
    monkeypatch.setenv("MODEL_3", "b/m3")
    assert setup_agent.model_chain() == ["a/m1", "b/m3"]  # empty MODEL_2 is skipped; MODEL_NAME counts as MODEL_1


def test_watcher_agent_only_reads_and_files_gated_complaints():
    spec = setup_agent.watcher_manifest("x/y", "c")
    srv = spec.mcp_servers[0]
    assert srv.enable_tools == setup_agent.WATCHER_TOOLS and srv.preload is True
    assert {"file_bima_bharosa_complaint", "file_ombudsman_complaint"} <= set(srv.require_approval_for_tools)
    assert set(setup_agent.GATED) | set(setup_agent.GATE_SELECTORS) == set(srv.require_approval_for_tools)
    assert set(srv.disable_tools) == {"submit_grievance", "send_document_request", "save_extracted_bill", "set_row_category",
                                      "mark_accident", "save_policy_pack"}
    assert spec.config.iteration_limit == 40 and "list_open_grievances" in spec.instructions
    from claimaudit import server
    tools = {t.name: t for t in server.mcp._tool_manager.list_tools()}
    assert set(setup_agent.WATCHER_TOOLS) <= set(tools)  # every enabled tool exists on the MCP server
    destructive = {n for n, t in tools.items() if t.annotations.destructive_hint}
    assert destructive - set(srv.disable_tools) == {"file_bima_bharosa_complaint", "file_ombudsman_complaint"}
    assert tools["list_open_grievances"].annotations.read_only_hint is True


class FakeSchedules:
    def __init__(self, items=()):
        self.items, self.created, self.updated = list(items), [], []

    def list(self):
        return self.items

    def create(self, agent_name, name, manifest):
        self.created.append((agent_name, name, manifest))

    def update(self, schedule_id, manifest, name):
        self.updated.append((schedule_id, name, manifest))


def test_escalation_schedule_is_daily_and_active_inbox_stays_paused():
    tf = SimpleNamespace(schedules=FakeSchedules([SimpleNamespace(id="s1", name="claim-inbox-watcher")]))
    assert setup_agent.upsert_schedule(tf, "claim-escalation-watcher") == "created"
    assert setup_agent.upsert_schedule(tf, "claim-inbox-watcher") == "updated"
    agent, name, m = tf.schedules.created[0]
    assert (agent, name, m.cron, m.timezone, m.task) == ("claim-escalation-watcher", "claim-escalation-watcher", "0 9 * * *",
                                                         "Asia/Kolkata", "Check open grievances and escalate overdue ones")
    assert str(getattr(m.status, "value", m.status)) == "active"
    sid, name, m = tf.schedules.updated[0]
    assert sid == "s1" and name == "claim-inbox-watcher" and str(getattr(m.status, "value", m.status)) == "paused"


def test_schedule_update_matches_exact_name():
    tf = SimpleNamespace(schedules=FakeSchedules([SimpleNamespace(id="s9", name="claim-escalation-watcher-old")]))
    assert setup_agent.upsert_schedule(tf, "claim-escalation-watcher") == "created" and not tf.schedules.updated


def test_main_agent_preloads_gated_tools_and_makes_one_call_per_step(monkeypatch):
    """Approval cards name the real tool (a preloaded tool is not wrapped in call_tool); one tool call per model step,
    so two human answers are never written to the same case file at once (judge 4)."""
    monkeypatch.delenv("PRELOAD_TOOLS", raising=False)
    spec = setup_agent.manifest("m", "claimaudit")
    srv = spec.mcp_servers[0]
    assert set(setup_agent.GATED) <= set(srv.preload_tools) and "audit_claim" in srv.preload_tools and not srv.preload
    assert spec.model.params.parallel_tool_calls is False and spec.model.params.temperature == 0
    for s in (setup_agent.manifest("m", "c", batch=True), setup_agent.watcher_manifest("m", "c")):
        assert s.model.params.parallel_tool_calls is False
