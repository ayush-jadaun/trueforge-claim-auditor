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
    gated = set(spec.mcp_servers[0].require_approval_for_tools)
    from claimaudit import server
    destructive = {t.name for t in server.mcp._tool_manager.list_tools() if t.annotations.destructive_hint}
    assert destructive == gated == set(setup_agent.GATED)
    batch = setup_agent.manifest("x/y", "c", batch=True)
    assert set(batch.mcp_servers[0].disable_tools) == destructive
