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


async def test_combined_chat_dispatches_two_profiles_through_local_mcp(
    tmp_path, monkeypatch, capsys
):
    import asyncio
    import builtins
    import json
    import socket

    import uvicorn
    from kirabridge.bridge_core.config import AgentConfig, WorkflowControlConfig
    from kirabridge.mcp_gateway.http import create_http_app

    monkeypatch.delenv("KIRABRIDGE_SESSION_FILE", raising=False)
    monkeypatch.setenv("KIROS_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("KIROS_CHAIN_TEST_TOKEN", "synthetic-chain-token-" + "0" * 40)
    monkeypatch.chdir(tmp_path)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        config = Config(
            host="127.0.0.1",
            port=listener.getsockname()[1],
            data_dir=str(tmp_path / "bridge"),
            workflow_control=WorkflowControlConfig(budget=False),
            agents={
                "openrouter": AgentConfig(kind="openrouter_api"),
                "groq": AgentConfig(kind="groq_api", model="fixture-model"),
            },
            principals={
                "kiros": PrincipalConfig(
                    token_env="KIROS_CHAIN_TEST_TOKEN",
                    capabilities=["agent.inspect", "agent.execute", "task.read"],
                    approval_mode="automatic",
                    roots=[str(tmp_path)],
                    agents=["openrouter", "groq"],
                )
            },
        )
        monkeypatch.setattr(coordinator, "load_bridge_config", lambda _: config)
        bridge = Bridge(config)
        if "groq_api" not in bridge.agents.adapters:
            bridge.store.close()
            pytest.skip("The supplied KiraBridge host predates the Groq adapter")
        dispatched = []

        async def fixture_reply(task, args, config, roots, running, progress, **options):
            await running({"adapter": config.kind, "event": "fixture_request"})
            dispatched.append((task["id"], args.agent, args.prompt))
            text = "Teil A bestätigt." if args.agent == "openrouter" else "Teil B prüft Teil A."
            return {
                "success": True,
                "text": text,
                "evidence": {
                    "adapter": config.kind,
                    "selected_model": config.model,
                    "provider_request_count": 1,
                    "reported_cost_usd": "0",
                },
            }

        for kind in ("openrouter_api", "groq_api"):
            monkeypatch.setattr(bridge.agents.adapters[kind], "execute", fixture_reply)
        server = uvicorn.Server(uvicorn.Config(create_http_app(bridge), log_level="critical"))
        started = asyncio.Event()
        launch = server.startup

        async def startup(sockets=None):
            await launch(sockets=sockets)
            started.set()

        monkeypatch.setattr(server, "startup", startup)
        steps = [
            {"api": "openrouter", "prompt": "Fasse das Projekt zusammen."},
            {"api": "groq", "prompt": "Prüfe die Zusammenfassung."},
        ]
        lines = iter(["/chain " + json.dumps(steps), "/quit"])
        monkeypatch.setattr(builtins, "input", lambda _: next(lines))
        async with bridge:
            serving = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                async with asyncio.timeout(45):
                    await started.wait()
                    assert await asyncio.to_thread(cli.main, ["--principal", "kiros"]) == 0
                assert [agent for _, agent, _ in dispatched] == ["openrouter", "groq"]
                assert "assistant: Teil A bestätigt." in dispatched[1][2]
                for task_id, _, _ in dispatched:
                    assert bridge.task("kiros", task_id)["state"] == "completed"
            finally:
                server.should_exit = True
                await serving
    captured = capsys.readouterr()
    assert "Teil A bestätigt." in captured.out
    assert "Teil B prüft Teil A." in captured.out
    print(captured.out, end="")
