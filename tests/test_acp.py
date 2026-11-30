"""K1 ACP: KirOS drives an ACP agent through KiraBridge's ACPClient (fake agent process)."""

from __future__ import annotations

import io
import json
import sys

import pytest

from kiros import commands
from kiros.acp import AGENTS, ACPSession, command_for
from kiros.provider import KirosError

FAKE_AGENT = r"""
import json, sys
log = open(sys.argv[1], "a")
def send(message):
    sys.stdout.write(json.dumps(message) + "\n"); sys.stdout.flush()
turn = 0
for line in sys.stdin:
    message = json.loads(line)
    log.write(json.dumps(message) + "\n"); log.flush()
    method, ident = message.get("method"), message.get("id")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": ident, "result": {"protocolVersion": 1}})
    elif method == "session/new":
        print("diagnostic line that is not JSON", flush=True)
        send({"jsonrpc": "2.0", "id": ident, "result": {"sessionId": "sess-1"}})
    elif method == "session/prompt":
        turn += 1
        text = message["params"]["prompt"][0]["text"]
        if text == "hang":
            continue
        if text == "ask":
            send({"jsonrpc": "2.0", "id": "perm-1", "method": "session/request_permission",
                  "params": {"sessionId": "sess-1", "options": []}})
        def chunk(index, value):
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": "sess-1", "update": {
                    "sessionUpdate": "agent_message_chunk", "messageId": f"m{turn}",
                    "chunkIndex": index, "content": {"type": "text", "text": value}}}})
        send({"jsonrpc": "2.0", "method": "session/update", "params": {
            "sessionId": "sess-1", "update": {"sessionUpdate": "agent_thought_chunk",
            "content": {"type": "text", "text": "thinking"}}}})
        chunk(0, f"turn {turn}: ")
        chunk(0, f"turn {turn}: ")  # identical redelivery, same identity
        chunk(1, text)
        send({"jsonrpc": "2.0", "id": ident, "result": {"stopReason": "end_turn"}})
"""


@pytest.fixture
def fake_agent(tmp_path):
    script = tmp_path / "fake_acp_agent.py"
    script.write_text(FAKE_AGENT)
    log = tmp_path / "agent.log"
    return [sys.executable, str(script), str(log)], log


def sent(log, method):
    return [m for m in map(json.loads, log.read_text().splitlines()) if m.get("method") == method]


async def test_ten_turn_session_is_stable_without_duplicate_text(fake_agent, tmp_path):
    command, log = fake_agent
    answers = []
    async with ACPSession(command, cwd=tmp_path, timeout=10) as session:
        assert session.session_id == "sess-1"
        for number in range(1, 11):
            answers.append(await session.prompt(f"prompt {number}"))
    assert answers == [(f"turn {n}: prompt {n}", "end_turn") for n in range(1, 11)]
    prompts = sent(log, "session/prompt")
    assert [p["params"]["prompt"][0]["text"] for p in prompts] == [
        f"prompt {n}" for n in range(1, 11)
    ]
    assert len(sent(log, "session/new")) == 1 and len(sent(log, "initialize")) == 1


async def test_permission_requests_are_cancelled(fake_agent, tmp_path):
    command, log = fake_agent
    async with ACPSession(command, cwd=tmp_path, timeout=10) as session:
        assert await session.prompt("ask") == ("turn 1: ask", "end_turn")
    replies = [m for m in map(json.loads, log.read_text().splitlines()) if m.get("id") == "perm-1"]
    assert replies == [
        {"jsonrpc": "2.0", "id": "perm-1", "result": {"outcome": {"outcome": "cancelled"}}}
    ]


async def test_a_timed_out_turn_is_unknown_and_never_resent(fake_agent, tmp_path):
    command, log = fake_agent
    async with ACPSession(command, cwd=tmp_path, timeout=0.5) as session:
        with pytest.raises(Exception) as exc:
            await session.prompt("hang")
        assert getattr(exc.value, "code", None) == "agent_interrupted"
    assert len(sent(log, "session/prompt")) == 1
    assert len(sent(log, "session/cancel")) == 1


def test_cli_runs_one_turn_per_stdin_line(fake_agent, tmp_path, monkeypatch, capsys):
    command, log = fake_agent
    script = tmp_path / "agent"
    script.write_text(f"#!/bin/sh\nexec {' '.join(command)}\n")
    script.chmod(0o700)
    lines = "".join(f"line {n}\n" for n in range(1, 11)) + "/quit\nline after quit\n"
    monkeypatch.setattr(sys, "stdin", io.StringIO(lines))
    assert commands.run("acp", [str(script)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [f"turn {n}: line {n}" for n in range(1, 11)]
    assert len(sent(log, "session/prompt")) == 10


def test_cli_single_prompt(fake_agent, tmp_path, capsys):
    command, _ = fake_agent
    script = tmp_path / "agent"
    script.write_text(f"#!/bin/sh\nexec {' '.join(command)}\n")
    script.chmod(0o700)
    assert commands.run("acp", [str(script), "--", "--hello"]) == 0
    assert capsys.readouterr().out == "turn 1: --hello\n"


def test_agent_names_resolve_only_to_known_launchers(tmp_path, monkeypatch):
    monkeypatch.setattr("kiros.acp.shutil.which", lambda name: f"/opt/bin/{name}")
    assert command_for("qwen") == ["/opt/bin/qwen", "--acp"]
    assert command_for("claude") == ["/opt/bin/claude-agent-acp"]
    assert command_for("codex") == ["/opt/bin/codex-acp"]
    assert set(AGENTS) == {"qwen", "claude", "codex"}
    with pytest.raises(KirosError) as unknown:
        command_for("rm")
    assert unknown.value.key == "acp.unknown"
    with pytest.raises(KirosError) as missing:
        command_for(str(tmp_path / "absent"))
    assert missing.value.key == "acp.not_found"
    monkeypatch.setattr("kiros.acp.shutil.which", lambda name: None)
    with pytest.raises(KirosError) as uninstalled:
        command_for("qwen")
    assert uninstalled.value.key == "acp.not_found"


def test_repl_acp_command_runs_one_turn(fake_agent, tmp_path, capsys):
    command, _ = fake_agent
    script = tmp_path / "agent"
    script.write_text(f"#!/bin/sh\nexec {' '.join(command)}\n")
    script.chmod(0o700)
    assert commands.repl_command("/acp", f"{script} hello there")
    assert capsys.readouterr().out == "turn 1: hello there\n"
    assert commands.repl_command("/acp", "") and "/acp" in capsys.readouterr().err
