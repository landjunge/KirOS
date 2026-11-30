"""K1 team channel and MCP: KirOS reuses KiraBridge's daemon MCP path (fake pool)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from kiros import commands, coordinator
from kiros.provider import KirosError


class FakePool:
    calls: list = []
    peers: list = []
    reply: dict = {"ok": True}

    def __init__(self, *, call_timeout):
        assert call_timeout == coordinator.CALL_TIMEOUT

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def connect(self, peer):
        FakePool.peers.append(peer)

    async def call(self, peer_id, tool, arguments):
        assert peer_id == "daemon"
        FakePool.calls.append((tool, arguments))
        return SimpleNamespace(structuredContent=FakePool.reply)

    async def list_tools(self, peer_id):
        return [SimpleNamespace(name="team_messages"), SimpleNamespace(name="bridge_health")]


@pytest.fixture
def daemon(monkeypatch):
    FakePool.calls, FakePool.peers, FakePool.reply = [], [], {"ok": True}
    seen = {}

    def load(path):
        seen["config_path"] = path
        return SimpleNamespace(name="bridge-config")

    def peer(config, principal):
        seen["principal"] = principal
        return SimpleNamespace(id="daemon", principal=principal)

    monkeypatch.setattr(coordinator, "MCPClientPool", FakePool)
    monkeypatch.setattr(coordinator, "load_bridge_config", load)
    monkeypatch.setattr(coordinator, "local_peer", peer)
    return seen


def test_team_send_uses_the_daemon_team_message_tool(daemon, capsys):
    argv = ["send", "core", "coordinator", "--kind", "result", "--", "--done", "now"]
    assert commands.run("team", argv) == 0
    ((tool, arguments),) = FakePool.calls
    assert tool == "team_message_send"
    request = arguments["request"]
    assert request["team_id"] == "core" and request["recipient"] == "coordinator"
    assert request["body"] == "--done now" and request["kind"] == "result"
    assert request["reply_to"] is None and request["idempotency_key"].startswith("kiros-")
    assert daemon == {"config_path": None, "principal": "local"}
    assert json.loads(capsys.readouterr().out) == {"ok": True}


def test_each_send_gets_a_fresh_idempotency_key():
    first = coordinator.send_arguments("t", "a", "x")["request"]["idempotency_key"]
    second = coordinator.send_arguments("t", "a", "x")["request"]["idempotency_key"]
    assert first != second
    with pytest.raises(KirosError) as kind:
        coordinator.send_arguments("t", "a", "x", kind="shell")
    assert kind.value.key == "coord.kind"


def test_inbox_reads_the_one_inbox_or_a_team_log(daemon, capsys):
    FakePool.reply = {
        "messages": [
            {"kind": "note", "sender": "codex", "recipient": "kiros", "body": "hi\x1b[31m\nthere"}
        ]
    }
    assert commands.run("team", ["inbox", "core", "--principal", "kiros"]) == 0
    assert FakePool.calls[-1] == ("team_messages", {"team_id": "core"})
    assert daemon["principal"] == "kiros"
    out = capsys.readouterr().out
    assert out == "[note] codex -> kiros: hi\\u001b[31m there\n"
    FakePool.reply = {"items": []}
    assert commands.run("team", ["inbox"]) == 0
    assert FakePool.calls[-1] == ("team_messages", {})


def test_mcp_tools_and_call_reach_every_granted_daemon_tool(daemon, capsys):
    assert commands.run("mcp", ["tools", "--bridge-config", "/tmp/kb.toml"]) == 0
    assert capsys.readouterr().out == "bridge_health\nteam_messages\n"
    assert daemon["config_path"] == "/tmp/kb.toml"
    work = {"request": {"team_id": "core", "assignee": "kiros", "title": "t", "body": "b"}}
    assert commands.run("mcp", ["call", "team_work_create", json.dumps(work)]) == 0
    assert FakePool.calls[-1] == ("team_work_create", work)
    assert commands.run("mcp", ["call", "team_get", "[1]"]) == 2
    assert "JSON" in capsys.readouterr().err


def test_daemon_refusals_exit_2_without_raw_details(daemon, capsys):
    FakePool.reply = {"error": {"code": "forbidden", "message": "Team access denied"}}
    assert commands.run("team", ["send", "core", "eve", "hello"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "forbidden"


def test_missing_bridge_credentials_and_unreachable_daemon(monkeypatch, capsys):
    class Missing(Exception):
        code = "credentials_missing"

    def peer(config, principal):
        raise Missing("token path /secret/credentials.json")

    monkeypatch.setattr(coordinator, "load_bridge_config", lambda path: object())
    monkeypatch.setattr(coordinator, "local_peer", peer)
    assert commands.run("team", ["inbox"]) == 2
    err = capsys.readouterr().err
    assert "credentials_missing" in err and "/secret" not in err

    class Down(FakePool):
        async def connect(self, peer):
            raise ConnectionRefusedError("connect to 127.0.0.1:8765 refused")

    monkeypatch.setattr(coordinator, "local_peer", lambda config, principal: object())
    monkeypatch.setattr(coordinator, "MCPClientPool", Down)
    assert commands.run("mcp", ["tools"]) == 2
    assert "8765" not in capsys.readouterr().err


def test_repl_send_and_inbox(daemon, capsys):
    assert commands.repl_command("/send", "core coordinator status: all green")
    assert FakePool.calls[-1][1]["request"]["body"] == "status: all green"
    assert commands.repl_command("/inbox", "")
    assert FakePool.calls[-1] == ("team_messages", {})
    assert commands.repl_command("/send", "core") and "/send" in capsys.readouterr().err
    assert not commands.repl_command("/model", "")


def test_rejected_call_shows_the_bounded_error_text():
    rejected = SimpleNamespace(
        structuredContent=None,
        isError=True,
        content=[SimpleNamespace(text="content\n  Field required\x1b[31m" + "x" * 3000)],
    )
    error = coordinator._structured(rejected)["error"]
    assert error["code"] == "tool_error"
    assert error["message"].startswith("content\n  Field required\\u001b[31m")
    assert len(error["message"]) <= coordinator.ERROR_TEXT_LIMIT + 10


def test_response_without_structured_content_stays_invalid():
    response = SimpleNamespace(structuredContent=None, isError=False, content=[])
    assert coordinator._structured(response) == {"error": {"code": "invalid_response"}}
