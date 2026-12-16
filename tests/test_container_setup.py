"""Deployment contracts that do not require a running Docker engine."""
from pathlib import Path

import yaml

from scripts import setup_agent


def test_container_registration_keeps_the_internal_service_addresses(tmp_path, monkeypatch):
    monkeypatch.setattr(setup_agent, "ROOT", tmp_path)
    monkeypatch.setenv("CLAIMAUDIT_CONTAINER", "1")
    monkeypatch.setenv("TRUEFORGE_BASE_URL", "http://trueforge:8790")
    monkeypatch.delenv("MCP_TOKEN", raising=False)
    monkeypatch.delenv("AZURE_FOUNDRY_MODEL", raising=False)
    (tmp_path / ".env").write_text(
        "TRUEFORGE_BASE_URL=http://localhost:8790\nMCP_TOKEN=host-only\nAZURE_FOUNDRY_MODEL=example\n"
    )
    setup_agent.load_env()
    assert setup_agent.os.environ["TRUEFORGE_BASE_URL"] == "http://trueforge:8790"
    assert "MCP_TOKEN" not in setup_agent.os.environ
    assert setup_agent.os.environ["AZURE_FOUNDRY_MODEL"] == "example"


def test_compose_keeps_internal_services_private_and_shares_state():
    services = yaml.safe_load(Path("compose.yaml").read_text(encoding="utf8"))["services"]
    assert {k for k, v in services.items() if "ports" in v} == {"web", "trueforge"}
    for service in services.values():
        assert all(p.startswith("127.0.0.1:") for p in service.get("ports", []))
    for name in ("mcp", "launcher"):
        env = services[name]["environment"]
        assert env["REDIS_URL"] == "redis://redis:6379/0"
        assert env["MCP_TOKEN_FILE"] == services["setup"]["environment"]["MCP_TOKEN_FILE"]
        assert env["TRUEFORGE_BASE_URL"] == "http://trueforge:8790"
    assert services["mcp"]["volumes"] == services["launcher"]["volumes"]
    assert services["launcher"]["depends_on"]["setup"]["condition"] == "service_completed_successfully"
