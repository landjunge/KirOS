"""K1 acceptance (SPEC 7): an isolated in-process KiraBridge registers KirOS as worker,
dispatches one task to a real ``kiros worker`` process (mocked OpenRouter), and the
result is written to a ThreadDesk board, confirmed by read-back and read again here.

No daemon, launchd service, live board or provider is touched: KiraBridge state, HOME,
the ThreadDesk workspace and the KirOS config live under ``tmp_path``.
"""

from __future__ import annotations

import json
import sys
from contextlib import asynccontextmanager
from types import SimpleNamespace

from kirabridge.bridge_core.bridge import INPUTS, Bridge
from kirabridge.bridge_core.config import AgentConfig, Config, PrincipalConfig
from kirabridge.bridge_core.models import TaskRequest
from kirabridge.whiteboard_read import read_whiteboard
from test_worker import BOARD, workspace

WRAPPER = '''#!{python}
"""Real kiros CLI; only the OpenRouter transport and the key are synthetic."""
import json, sys
from functools import partial
import httpx
from kirabridge.kiros_api import OpenRouterAdapter
from kiros import cli, provider, worker
from kiros.keys import Credential

def handler(request):
    body = json.loads(request.content)
    content = body["messages"][-1]["content"]
    team_turn = "KiraBridge team turn" in content
    answer = "KIROS_TEAM_DONE" if team_turn else "KIROS_K1_OK: " + content
    return httpx.Response(200, json={{
        "id": "req", "model": body["models"][0],
        "choices": [{{"message": {{"role": "assistant", "content": answer}},
                      "finish_reason": "stop"}}],
        "usage": {{"prompt_tokens": 4, "completion_tokens": 3, "cost": 0}}}})

def adapter(**kwargs):
    return OpenRouterAdapter(
        client_factory=lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler), **kw),
        **kwargs)

worker.execute_prompt = partial(provider.execute_prompt, adapter_factory=adapter)
worker.resolve_credential = lambda: Credential("synthetic-key", "test")
sys.exit(cli.main(sys.argv[1:] + {extra!r}))
'''


async def test_kiros_is_a_kirabridge_worker_and_its_result_is_read_back(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    root, order = workspace(tmp_path)
    cwd = tmp_path / "work"
    cwd.mkdir()
    executable = tmp_path / "kiros"
    executable.write_text(
        WRAPPER.format(
            python=sys.executable,
            extra=[
                *("--board", BOARD, "--order-entry", order, "--task-id", "k1-acceptance"),
                *("--workspace", str(root)),
            ],
        )
    )
    executable.chmod(0o700)

    policy = PrincipalConfig(
        capabilities=[*INPUTS, "bridge.health", "task.read", "agent.inspect"],
        roots=[str(cwd)],
        executables=[str(executable)],
        agents=["kiros"],
    )
    config = Config(data_dir=str(tmp_path / "state"), concurrency=1, principals={"local": policy})
    config.agents["kiros"] = AgentConfig(
        kind="kiros", executable=str(executable), model="nvidia/nemotron-3-ultra-550b-a55b:free"
    )
    assert config.visible_handoffs.enabled  # the production default stays on
    bridge = Bridge(config)

    @asynccontextmanager
    async def isolated_clipboard(_text):
        yield SimpleNamespace(generation=1, restore_status="restored")

    bridge.sessions.terminal_app.clipboard_owner = isolated_clipboard
    try:
        assert bridge.agents.inventory(["kiros"])["agents"][0]["adapter_available"]
        value = TaskRequest(
            task_id="k1-acceptance",
            idempotency_key="k1-acceptance",
            operation="agent.execute",
            arguments={"agent": "kiros", "prompt": "Report K1", "cwd": str(cwd), "timeout": 60},
        )
        async with bridge:
            # Submitted after start, as a fresh approval (production keeps the
            # visible-handoff lane on; "kiros" must still run headless).
            bridge.submit("local", value, bridge.security.grant("local", value))
            final = await bridge.tasks.wait("local", value.task_id)
    finally:
        bridge.store.close()

    assert final["state"] == "completed", final.get("error")
    assert final["result"]["text"] == "KIROS_K1_OK: Report K1"
    evidence = final["result"]["evidence"]
    assert evidence["adapter"] == "kiros" and evidence["reported_cost_usd"] == "0"
    assert evidence["local_tools_enabled"] is False

    entries = read_whiteboard(str(root), BOARD, include_content=True)["entries"]
    results = [entry for entry in entries if entry["entry_type"] == "result"]
    assert len(results) == 1
    content = results[0]["content"]
    assert "task_id: k1-acceptance" in content and "status: completed" in content
    assert "summary: KIROS_K1_OK: Report K1" in content
    assert "synthetic-key" not in json.dumps(final) and "synthetic-key" not in content


def _bridge_config(tmp_path, port, executable, cwd, monkeypatch):
    """A private KiraBridge config file, loaded by KiraBridge and by KirOS alike."""
    tokens = {"local": "local-k1-" + "a" * 40, "kiros": "kiros-k1-" + "b" * 40}
    for name, token in tokens.items():
        # What ``kirabridge serve`` does with load_service_credentials().
        monkeypatch.setenv(f"KIROS_K1_{name.upper()}_TOKEN", token)
    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps(tokens))
    credentials.chmod(0o600)
    capabilities = [*INPUTS, "bridge.health", "task.read", "agent.inspect"]
    capabilities += ["team.manage", "team.read", "team.write"]
    principal = (
        'token_env = "KIROS_K1_{name}_TOKEN"\n'
        f"capabilities = {json.dumps(capabilities)}\nroots = {json.dumps([str(cwd)])}\n"
        f"executables = {json.dumps([str(executable)])}\n"
        'agents = ["kiros"]\napproval_mode = "automatic"\n'
    )
    path = tmp_path / "kirabridge.toml"
    path.write_text(
        f"data_dir = {json.dumps(str(tmp_path / 'state'))}\n"
        f"credentials_file = {json.dumps(str(credentials))}\n"
        f'host = "127.0.0.1"\nport = {port}\nconcurrency = 2\n\n'
        f"[principals.local]\n{principal.format(name='LOCAL')}\n"
        f"[principals.kiros]\n{principal.format(name='KIROS')}\n"
        "[team]\nenabled = true\n\n[team.workers.local]\n\n"
        f'[team.workers.kiros]\nagent = "kiros"\ncwd = {json.dumps(str(cwd))}\n'
        'execution_scope = "separate_managed_session"\ntimeout = 60\n\n'
        f'[agents.kiros]\nkind = "kiros"\nexecutable = {json.dumps(str(executable))}\n'
        'model = "nvidia/nemotron-3-ultra-550b-a55b:free"\n'
    )
    path.chmod(0o600)
    return str(path)


async def test_kiros_coordinates_a_kiros_worker_over_the_real_team_channel(tmp_path, monkeypatch):
    """KirOS (principal local) uses KiraBridge's MCP tools over real HTTP: creates a team,
    messages the KirOS worker, assigns work; KiraBridge's dispatcher runs ``kiros worker``
    and the worker principal reads its inbox through the same channel."""
    import asyncio
    import socket

    import uvicorn
    from kirabridge.kiros_api import load_bridge_config
    from kirabridge.mcp_gateway.http import create_http_app

    from kiros import coordinator

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    cwd = tmp_path / "work"
    cwd.mkdir()
    executable = tmp_path / "kiros"
    executable.write_text(WRAPPER.format(python=sys.executable, extra=[]))
    executable.chmod(0o700)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(64)
    path = _bridge_config(tmp_path, sock.getsockname()[1], executable, cwd, monkeypatch)
    bridge = Bridge(load_bridge_config(path))
    server = uvicorn.Server(
        uvicorn.Config(create_http_app(bridge), log_level="critical", access_log=False)
    )
    as_local = {"principal": "local", "config_path": path}
    as_worker = {"principal": "kiros", "config_path": path}
    try:
        async with bridge:
            serving = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(10):
                    while not server.started:  # noqa: ASYNC110 - uvicorn exposes a flag only
                        await asyncio.sleep(0.01)
                tools = await coordinator.list_tools(**as_local)
                assert {"team_message_send", "team_messages", "team_work_create"} <= set(tools)
                team = {
                    "team_id": "k1",
                    "name": "KirOS K1",
                    "coordinator": "local",
                    "members": {"local": "coordinator", "kiros": "worker"},
                    "idempotency_key": "k1-team",
                }
                made = await coordinator.call("team_create", {"request": team}, **as_local)
                assert not made.get("error"), made
                sent = await coordinator.send("k1", "kiros", "Hello worker", **as_local)
                assert not sent.get("error"), sent
                inbox = await coordinator.inbox("k1", **as_worker)
                assert any(
                    line.endswith("local -> kiros: Hello worker")
                    for line in coordinator.format_messages(inbox)
                ), inbox
                work = {
                    "team_id": "k1",
                    "assignee": "kiros",
                    "title": "K1",
                    "body": "Report the K1 status.",
                    "idempotency_key": "k1-work",
                }
                created = await coordinator.call("team_work_create", {"request": work}, **as_local)
                assert not created.get("error"), created
                async with asyncio.timeout(60):
                    while True:
                        listed = await coordinator.call(
                            "team_work_get", {"team_id": "k1", "work_id": created["id"]}, **as_local
                        )
                        row = listed.get("work", listed)
                        if row.get("state") in {"completed", "failed", "unknown"}:
                            break
                        await asyncio.sleep(0.1)
                assert row["state"] == "completed", row
                assert row["result"] == "KIROS_TEAM_DONE"
                assert bridge.store.get(row["core_task_id"])["principal"] == "kiros"
            finally:
                server.should_exit = True
                await asyncio.wait_for(serving, 10)
                sock.close()
    finally:
        bridge.store.close()
