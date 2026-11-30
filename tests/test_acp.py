"""K1 ACP: KirOS drives an ACP agent through KiraBridge's ACPClient (fake agent process)."""

from __future__ import annotations

import io
import json
import sys

import pytest

from kiros import acp, commands
from kiros.acp import AGENTS, ACPSession, command_for
from kiros.provider import KirosError
from kiros.tools import Approver

FAKE_AGENT = r"""
import json, os, subprocess, sys, time
log = open(sys.argv[1], "a")
if "--helper" in sys.argv:
    # Like qwen: a helper process inherits our pipes and outlives stdin EOF.
    helper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
    open(sys.argv[1] + ".helper", "w").write(str(helper.pid))
def send(message):
    sys.stdout.write(json.dumps(message) + "\n"); sys.stdout.flush()
ALL = [
    {"optionId": "always-1", "name": "Always", "kind": "allow_always"},
    {"optionId": "once-1", "name": "Once", "kind": "allow_once"},
    {"optionId": "never-1", "name": "Never", "kind": "reject_always"},
    {"optionId": "no-1", "name": "No", "kind": "reject_once"},
]
OPTIONS = {"ask": ALL, "ask-always": ALL[:1], "ask-none": []}
turn = 0
while line := sys.stdin.readline():
    message = json.loads(line)
    log.write(json.dumps(message) + "\n"); log.flush()
    method, ident = message.get("method"), message.get("id")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": ident, "result": {"protocolVersion": 1}})
    elif method == "session/new":
        print("diagnostic line that is not JSON", flush=True)
        result = {"sessionId": "sess-1"}
        if "--modes" in sys.argv:
            current = sys.argv[sys.argv.index("--modes") + 1]
            result["modes"] = {"currentModeId": current, "availableModes": [
                {"id": "default", "name": "Ask"}, {"id": "auto", "name": "Auto"}]}
        send({"jsonrpc": "2.0", "id": ident, "result": result})
    elif method == "session/set_mode":
        send({"jsonrpc": "2.0", "id": ident, "result": {}})
    elif method == "session/prompt":
        turn += 1
        text = message["params"]["prompt"][0]["text"]
        if text == "hang":
            continue
        if text == "big":
            # One JSON line far beyond asyncio's default 64 KiB reader limit.
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": "sess-1", "update": {"sessionUpdate": "agent_thought_chunk",
                "content": {"type": "text", "text": "x" * 200000}}}})
        if text.startswith("ask"):
            options = OPTIONS[text]
            send({"jsonrpc": "2.0", "id": "perm-1", "method": "session/request_permission",
                  "params": {"sessionId": "sess-1", "options": options, "toolCall": {
                      "toolCallId": "call-1", "title": "Write \x1b[31mevil\nKind: read",
                      "kind": "edit", "locations": [{"path": "notes.txt", "line": 3}],
                      "rawInput": {"path": "notes.txt", "content": "hi\x07"}}}})
            reply = json.loads(sys.stdin.readline())
            log.write(json.dumps(reply) + "\n"); log.flush()
            outcome = reply["result"]["outcome"]
            text = outcome.get("optionId", outcome["outcome"])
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
if "--helper" in sys.argv:
    time.sleep(60)  # ignore stdin EOF like a slow agent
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


def replies(log):
    return [m["result"] for m in map(json.loads, log.read_text().splitlines()) if "result" in m]


async def ask(command, tmp_path, prompt="ask", approve=None, lines=None):
    """One turn with a permission request; returns the agent's echo and stderr lines."""
    shown = []
    async with ACPSession(
        command, cwd=tmp_path, timeout=10, approve=approve, agent="qwen", show=shown.append
    ) as session:
        text, stop = await session.prompt(prompt)
    assert stop == "end_turn"
    return text.removeprefix("turn 1: "), shown


@pytest.mark.parametrize("answer", ["j\n", "y\n", "ja\n"])
async def test_yes_selects_allow_once(fake_agent, tmp_path, monkeypatch, capsys, answer):
    command, log = fake_agent
    monkeypatch.setattr(sys, "stdin", io.StringIO(answer))
    chosen, shown = await ask(command, tmp_path, approve=Approver(interactive=True))
    assert chosen == "once-1"
    assert replies(log) == [{"outcome": {"outcome": "selected", "optionId": "once-1"}}]
    err = capsys.readouterr().err
    assert "ACP-Agent qwen möchte ein Werkzeug nutzen" in err and "[j/N]" in err
    assert "Pfad: notes.txt:3" in err and '"content": "hi\\u0007"' in err
    assert shown == ["» acp qwen Write \\u001b[31mevil\\nKind: read (freigegeben)"]


@pytest.mark.parametrize("answer", ["\n", "n\n", "nein\n", "", "always\n"])
async def test_no_empty_or_eof_selects_reject_once(fake_agent, tmp_path, monkeypatch, answer):
    command, log = fake_agent
    monkeypatch.setattr(sys, "stdin", io.StringIO(answer))
    chosen, shown = await ask(command, tmp_path, approve=Approver(interactive=True))
    assert chosen == "no-1"
    assert shown[0].endswith("(abgelehnt)")


async def test_ctrl_c_at_the_prompt_rejects_and_the_turn_continues(fake_agent, tmp_path):
    command, _ = fake_agent

    def interrupted(_summary):
        raise KeyboardInterrupt

    assert (await ask(command, tmp_path, approve=interrupted))[0] == "no-1"


async def test_without_allow_once_nothing_is_asked_and_never_allow_always(fake_agent, tmp_path):
    command, log = fake_agent
    asked = []
    chosen, shown = await ask(command, tmp_path, "ask-always", approve=asked.append)
    assert chosen == "cancelled" and asked == []
    assert replies(log)[-1] == {"outcome": {"outcome": "cancelled"}}
    chosen, _ = await ask(command, tmp_path, "ask-none", approve=lambda _s: True)
    assert chosen == "cancelled"


async def test_no_approver_rejects(fake_agent, tmp_path):
    command, _ = fake_agent
    assert (await ask(command, tmp_path))[0] == "no-1"


def test_untrusted_request_text_is_escaped_and_bounded():
    session = ACPSession(["/bin/agent\x1b"])
    call = {
        "title": "t\x1b]0;x\x07\u202e" + "a" * 1000,
        "kind": "execute\nPfad: /etc",
        "locations": [{"path": f"f{n}\r"} for n in range(25)],
        "rawInput": {"command": ["rm", "-rf", "x\x1b" * 5000]},
    }
    summary = session._summary(call, acp._field(call["title"]))
    assert not any(ch in summary for ch in "\x1b\x07\r\u202e")
    lines = summary.splitlines()
    assert lines[0].startswith("ACP-Agent agent\\u001b möchte") and len(lines[0]) < 400
    assert lines[1] == "Art: execute\\nPfad: /etc"
    assert lines[2] == "Pfad: f0\\u000d" and "… und 5 weitere Pfade" in lines
    assert "\\u001b" in summary and lines[-1].startswith("… ") and len(summary) < 10_000


def test_malformed_requests_are_rejected_without_asking():
    session = ACPSession(["/bin/agent"], approve=lambda _s: pytest.fail("asked"), show=print)
    for params in (None, [], {"options": "x"}, {"options": [{"kind": ["allow_once"]}]}):
        assert session._permission(params) == {"outcome": "cancelled"}
    weird = {"options": [{"kind": "reject_once", "optionId": "no"}], "toolCall": {"locations": 5}}
    assert session._permission(weird) == {"outcome": "selected", "optionId": "no"}
    weird["options"].append({"kind": "allow_once", "optionId": "yes"})
    weird["toolCall"]["rawInput"] = [1, None]
    asked = ACPSession(["/bin/agent"], approve=lambda summary: "[\n  1," in summary, show=print)
    assert asked._permission(weird) == {"outcome": "selected", "optionId": "yes"}


def acp_script(command, tmp_path):
    script = tmp_path / "agent"
    script.write_text(f"#!/bin/sh\nexec {' '.join(command)}\n")
    script.chmod(0o700)
    return str(script)


def test_cli_piped_input_rejects_without_asking(fake_agent, tmp_path, monkeypatch, capsys):
    command, log = fake_agent
    monkeypatch.setattr(sys, "stdin", io.StringIO("j\n"))
    assert commands.run("acp", [acp_script(command, tmp_path), "--", "ask"]) == 0
    out, err = capsys.readouterr()
    assert out == "turn 1: no-1\n"
    assert "[j/N]" not in err and "» acp agent Write" in err and "(abgelehnt)" in err
    assert sys.stdin.read() == "j\n"  # nothing was read from piped input


def test_cli_auto_approve_selects_allow_once(fake_agent, tmp_path, monkeypatch, capsys):
    command, log = fake_agent
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    script = acp_script(command, tmp_path)
    assert commands.run("acp", ["--auto-approve", script, "--", "ask"]) == 0
    out, err = capsys.readouterr()
    assert out == "turn 1: once-1\n"
    assert "(automatisch freigegeben: --auto-approve)" in err and "(freigegeben)" in err
    assert replies(log) == [{"outcome": {"outcome": "selected", "optionId": "once-1"}}]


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
    assert command_for("qwen") == ["/opt/bin/qwen", "--acp", "--approval-mode", "default"]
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


async def test_lines_longer_than_64_kib_do_not_break_the_turn(fake_agent, tmp_path):
    command, _ = fake_agent
    async with ACPSession(command, cwd=tmp_path, timeout=10) as session:
        assert await session.prompt("big") == ("turn 1: big", "end_turn")


async def test_close_ends_the_agent_and_its_helpers_without_hanging(fake_agent, tmp_path):
    import asyncio
    import os
    import time

    command, log = fake_agent
    started = time.monotonic()
    async with ACPSession([*command, "--helper"], cwd=tmp_path, timeout=10) as session:
        assert await session.prompt("hello") == ("turn 1: hello", "end_turn")
        process = session.process
    assert time.monotonic() - started < 15
    assert process.returncode is not None
    helper = int((tmp_path / (log.name + ".helper")).read_text())
    for _ in range(50):  # the helper is reaped by init shortly after the kill
        try:
            os.kill(helper, 0)
        except ProcessLookupError:
            break
        await asyncio.sleep(0.1)
    else:
        pytest.fail("helper process still running")


def test_qwen_is_started_in_asking_mode_and_options_may_follow_the_agent():
    assert AGENTS["qwen"][-2:] == ("--approval-mode", "default")
    args = commands._parser("acp").parse_intermixed_args(["qwen", "--auto-approve", "do it"])
    assert args.agent == "qwen" and args.auto_approve and args.prompt == ["do it"]


async def test_known_agents_are_switched_to_their_asking_mode(fake_agent, tmp_path):
    command, log = fake_agent
    async with ACPSession([*command, "--modes", "auto"], cwd=tmp_path, ask_mode="default"):
        pass
    assert [m["params"] for m in sent(log, "session/set_mode")] == [
        {"sessionId": "sess-1", "modeId": "default"}
    ]
    log.write_text("")
    async with ACPSession([*command, "--modes", "default"], cwd=tmp_path, ask_mode="default"):
        pass
    assert sent(log, "session/set_mode") == []  # already asking


async def test_an_agent_without_the_asking_mode_is_refused_before_any_prompt(fake_agent, tmp_path):
    command, log = fake_agent
    for extra, mode in (([], "default"), (["--modes", "auto"], "read-only")):
        with pytest.raises(KirosError) as refused:
            async with ACPSession([*command, *extra], cwd=tmp_path, ask_mode=mode):
                pass
        assert refused.value.key == "acp.mode_missing"
    assert sent(log, "session/prompt") == []


def test_asking_modes_cover_every_known_agent():
    assert acp.ASK_MODES == {"qwen": "default", "claude": "default", "codex": "read-only"}
    assert set(acp.ASK_MODES) == set(AGENTS)
