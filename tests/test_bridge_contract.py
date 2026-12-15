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


@pytest.mark.parametrize("with_speech", [False, True])
async def test_combined_chat_dispatches_two_profiles_through_local_mcp(
    tmp_path, monkeypatch, capsys, with_speech
):
    import asyncio
    import builtins
    import json
    import os
    import shutil
    import socket

    import httpx
    import uvicorn
    from kirabridge.bridge_core.config import AgentConfig, WorkflowControlConfig
    from kirabridge.mcp_gateway.http import create_http_app
    from kirabridge.session_identity import credential_path, issue, write_file

    if with_speech and "openrouter_speech_model" not in AgentConfig.model_fields:
        pytest.skip("The supplied KiraBridge host predates the speech adapter")
    mp3_input = os.environ.get("KIROS_TEST_MP3_INPUT")
    mp3 = Path(mp3_input).read_bytes() if mp3_input else b"ID3synthetic-mp3"
    destination = tmp_path / "report.mp3"
    second_destination = tmp_path / "report-second.mp3"
    speech_model = "fish-audio/s3-pro:free"
    speech_profiles = ("openrouter-speech-a", "openrouter-speech-b") if with_speech else ()
    speech_agents = {}
    for alias in speech_profiles:
        env = f"OPENROUTER_API_KEY_{alias[-1].upper()}"
        monkeypatch.setenv(env, "synthetic-" + alias)
        speech_agents[alias] = AgentConfig(
            kind="openrouter_api",
            openrouter_speech_model=speech_model,
            openrouter_credential_routes={speech_model: {"sources": [{"reference": f"env:{env}"}]}},
        )
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-unscoped-fallback")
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
                "openrouter": AgentConfig(
                    kind="openrouter_api",
                    bridge_tools=True,
                    openrouter_mcp_tools=["read_query"],
                    openrouter_mcp_operations=["file.read"],
                    openrouter_mcp_read_roots=[str(tmp_path)],
                ),
                **speech_agents,
                "groq": AgentConfig(kind="groq_api", model="fixture-model"),
            },
            principals={
                "kiros": PrincipalConfig(
                    token_env="KIROS_CHAIN_TEST_TOKEN",
                    capabilities=["agent.inspect", "agent.execute", "task.read"],
                    approval_mode="automatic",
                    roots=[str(tmp_path)],
                    agents=["openrouter", "groq", *speech_profiles],
                )
            },
        )
        monkeypatch.setattr(coordinator, "load_bridge_config", lambda _: config)
        bridge = Bridge(config)
        if "groq_api" not in bridge.agents.adapters:
            bridge.store.close()
            pytest.skip("The supplied KiraBridge host predates the Groq adapter")
        if with_speech:
            session, key = issue(bridge.store, "kiros", "kiros")
            session_file = credential_path(config.data_dir, session)
            write_file(session_file, session, key)
            monkeypatch.setenv("KIRABRIDGE_SESSION_FILE", str(session_file))
        budget_checks = []

        async def budget_note(alias):
            if with_speech and alias == "groq":
                from kirabridge.agent_manager.tollgate_gate import check_budget

                budget_checks.append(alias)
                if len(budget_checks) == 1:

                    def deny(_):
                        return {
                            "decision": "deny",
                            "limit_source": "user_envelope",
                            "day": {"spent_usd": "1", "limit_usd": "1"},
                        }

                    return await check_budget(lambda: deny, alias)
            return None

        monkeypatch.setattr(bridge.agents, "budget_note", budget_note)
        dispatched = []
        headless_inputs = []
        used_credentials = []
        openrouter = bridge.agents.adapters["openrouter_api"]
        execute_openrouter = openrouter.execute

        def provider(request):
            assert str(request.url) == "https://openrouter.ai/api/v1/audio/speech"
            used_credentials.append(request.headers["authorization"])
            body = json.loads(request.content)
            expected_text = (
                "Teil B prüft Teil A." if len(used_credentials) == 1 else "Zugangsprobe B."
            )
            assert body["model"] == speech_model
            assert body["input"] == expected_text
            return httpx.Response(200, headers={"content-type": "audio/mpeg"}, content=mp3)

        def client(**kwargs):
            return httpx.AsyncClient(transport=httpx.MockTransport(provider), **kwargs)

        monkeypatch.setattr(openrouter, "client_factory", client)

        async def fixture_reply(task, args, config, roots, running, progress, **options):
            if task["id"].startswith("kiros-order-"):
                headless_inputs.append((task["id"], args.prompt, tuple(args.mcp_operations)))
            else:
                dispatched.append((task["id"], args.agent, args.prompt))
                if with_speech:
                    expected_tools = ("file.read",) if args.agent == "openrouter" else ()
                    assert tuple(args.mcp_operations) == expected_tools
            if getattr(args, "output", None) == "speech":
                return await execute_openrouter(task, args, config, roots, running, progress)
            await running({"adapter": config.kind, "event": "fixture_request"})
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
            {"prompt": "Fasse das Projekt zusammen."},
            {"api": "groq", "prompt": "Prüfe die Zusammenfassung.", "tools": False},
        ]
        commands = ["/chain-default text openrouter"]
        if with_speech:
            commands.append(f"/chain-default speech {speech_profiles[0]}")
            steps.extend(
                [
                    {"speech_file": str(destination)},
                    {
                        "api": speech_profiles[1],
                        "prompt": "Zugangsprobe B.",
                        "speech_file": str(second_destination),
                    },
                ]
            )
        tail = ["/chain-resume", "/quit"] if with_speech else ["/quit"]
        lines = iter([*commands, "/chain " + json.dumps(steps), *tail])
        monkeypatch.setattr(builtins, "input", lambda _: next(lines))
        async with bridge:
            serving = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                async with asyncio.timeout(45):
                    await started.wait()
                    if with_speech:
                        (tmp_path / "hausmeister.txt").write_text(
                            "Prüfe auf Widersprüche.", encoding="utf-8"
                        )
                        (tmp_path / "config.toml").write_text(
                            "[order_profiles.hausmeister]\n"
                            'instructions_file = "hausmeister.txt"\n'
                            'allow_tools = ["file.read"]\n',
                            encoding="utf-8",
                        )
                        order = [
                            "--order-id",
                            "hausmeister-fixture",
                            "--principal",
                            "kiros",
                            "--order-profile",
                            "hausmeister",
                            "Projektstand",
                        ]
                        assert await asyncio.to_thread(cli.main, order) == 0
                        receipt = json.loads(capsys.readouterr().out)
                        assert receipt["success"] and receipt["state"] == "completed"
                        assert headless_inputs == [
                            (
                                receipt["task_id"],
                                "Prüfe auf Widersprüche.\n\nProjektstand",
                                ("file.read",),
                            )
                        ]
                        assert bridge.task("kiros", receipt["task_id"])["state"] == "completed"
                    chat = ["--principal", "kiros"]
                    if with_speech:
                        chat.append("--tools")
                    assert await asyncio.to_thread(cli.main, chat) == 0
                assert [agent for _, agent, _ in dispatched] == [
                    "openrouter",
                    "groq",
                    *speech_profiles,
                ]
                assert used_credentials == [
                    f"Bearer synthetic-{alias}" for alias in speech_profiles
                ]
                assert "assistant: Teil A bestätigt." in dispatched[1][2]
                for task_id, _, _ in dispatched:
                    assert bridge.task("kiros", task_id)["state"] == "completed"
                if with_speech:
                    recovered = tmp_path / "recovered.mp3"
                    args = [
                        "--principal",
                        "kiros",
                        "--recover-speech",
                        dispatched[2][0],
                        "--speech-file",
                        str(recovered),
                    ]
                    assert await asyncio.to_thread(cli.main, args) == 0
                    assert recovered.read_bytes() == mp3
                    assert len(used_credentials) == 2
            finally:
                server.should_exit = True
                await serving
    captured = capsys.readouterr()
    assert "Teil A bestätigt." in captured.out
    assert "Teil B prüft Teil A." in captured.out
    if with_speech:
        assert destination.read_bytes() == second_destination.read_bytes() == mp3
        assert "synthetic-" not in captured.out
        assert "synthetic-" not in captured.err
        assert budget_checks == ["groq", "groq"]
        assert "Schritt 2 pausiert" in captured.err
        assert "Sprachausgabe gespeichert unter" in captured.out
        proof = os.environ.get("KIROS_TEST_MP3_OUTPUT")
        if proof:
            shutil.copyfile(destination, proof)
    print(captured.out, end="")
