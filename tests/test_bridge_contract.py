"""Check the supplied host without opening a connection or reading credentials."""

import tomllib
from inspect import signature
from pathlib import Path

import pytest
from kirabridge import kiros_api, kiros_workspace
from kirabridge.bridge_core.bridge import Bridge
from kirabridge.bridge_core.config import Config, PrincipalConfig
from kirabridge.bridge_core.models import BridgeError, TaskRequest

from kiros import cli, coordinator


def test_bridge_is_supplied_by_host_or_source_environment():
    manifest = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    assert not any(
        dep.lower().startswith("kirabridge") for dep in manifest["project"]["dependencies"]
    )
    assert "kirabridge" in manifest["dependency-groups"]["dev"]


def test_host_adapter_accepts_kiros_calls():
    signature(kiros_api.load_bridge_config).bind()
    signature(kiros_api.load_bridge_config).bind(None)
    signature(kiros_api.local_peer).bind(None, "kiros")
    signature(kiros_api.MCPClientPool).bind(call_timeout=30)
    signature(kiros_api.codex_verified_answer).bind({}, "turn")
    signature(kiros_api.team_role_profiles).bind(None, product="kiros")
    signature(kiros_workspace.prepare).bind(
        "kiros", None, None, "kiros", None, team_id=None, member_id="member", owner="python"
    )


def test_order_task_id_reuses_only_an_identical_core_request(tmp_path):
    principal = "housekeeper"
    task_id = cli.order_task_id("existing-job", principal)
    bridge = Bridge(
        Config(
            data_dir=str(tmp_path / "state"),
            principals={
                principal: PrincipalConfig(
                    capabilities=["agent.execute", "task.read"],
                    roots=[str(tmp_path)],
                )
            },
        )
    )

    def request(text):
        return TaskRequest.model_validate(
            coordinator.turn_request(
                "openrouter", text, cwd=str(tmp_path), timeout=30, task_id=task_id
            )["request"]
        )

    try:
        initial = bridge.prepare(principal, request("review"))
        repeated = bridge.prepare(principal, request("review"))
        assert initial["id"] == repeated["id"] == task_id
        assert initial["created"] == repeated["created"]
        with pytest.raises(BridgeError) as changed:
            bridge.prepare(principal, request("different review"))
        assert changed.value.code == "idempotency_conflict"
        assert len(bridge.list_tasks(principal)["tasks"]) == 1
    finally:
        bridge.store.close()


def test_workspace_launch_uses_host_config(monkeypatch, tmp_path):
    from kiros.host_commands import _prepare

    config = object()
    monkeypatch.setattr(kiros_api, "load_bridge_config", lambda: config)

    async def prepare(cli, model, workspace, bundled, supplied_config, **kwargs):
        assert supplied_config is config
        assert kwargs == {"team_id": "alpha", "member_id": "member", "owner": "python"}
        return {"executable": bundled, "arguments": [], "directory": str(tmp_path)}

    monkeypatch.setattr(kiros_workspace, "prepare", prepare)
    team = {"id": "00000000-0000-0000-0000-000000000001", "bridgeTeamID": "alpha"}
    command, cwd, _, _ = _prepare(team, {"cli": "kiros", "id": "member"}, None)
    assert Path(command[0]).name == "kiros"
    assert cwd == str(tmp_path)
