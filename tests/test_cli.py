"""Terminal chat: each turn is one KiraBridge agent task (fake coordinator)."""

from __future__ import annotations

import builtins

import pytest

from kiros import cli, coordinator
from kiros.cli import main
from kiros.config import load_config
from kiros.errors import KirosError


def done(text="answer", **evidence):
    evidence = {
        "selected_model": "particle-ai/particle-1:free",
        "prompt_tokens": 4,
        "completion_tokens": 2,
        "reported_cost_usd": "0",
        "tollgate": {"decision": "allow"},
        **evidence,
    }
    return {"id": "kiros-1", "state": "completed", "result": {"text": text, "evidence": evidence}}


@pytest.fixture
def bridge(monkeypatch):
    calls = []
    replies = []

    async def ask(agent, prompt, **options):
        calls.append({"agent": agent, "prompt": prompt, **options})
        return replies.pop(0) if replies else done()

    async def agents(**options):
        return [
            ("openrouter", "openrouter_api", True),
            ("qwen", "qwen_acp", True),
            ("grok", "grok_acp", False),
        ]

    monkeypatch.setattr(coordinator, "ask", ask)
    monkeypatch.setattr(coordinator, "agents", agents)
    return calls, replies


def test_single_prompt_goes_to_the_default_agent(bridge, capsys):
    calls, _ = bridge
    assert main(["Hallo"]) == 0
    (call,) = calls
    assert call["agent"] == "openrouter" and call["prompt"] == "Hallo"
    assert call["principal"] == "local" and call["config_path"] is None
    assert call["timeout"] == cli.TURN_TIMEOUT
    out = capsys.readouterr().out
    assert out.startswith("answer\n")
    assert "openrouter · particle-ai/particle-1:free · Prompt 4 + Antwort 2 Tokens" in out
    assert "$0.000000 USD · TollGate: allow" in out


def test_agent_flag_and_config(bridge, tmp_path):
    calls, _ = bridge
    assert main(["--agent", "qwen", "x"]) == 0
    path = tmp_path / "config" / "config.toml"
    path.parent.mkdir()
    path.write_text('agent = "claude"\nlanguage = "en"\n')
    path.chmod(0o600)
    assert load_config().agent == "claude"
    assert main(["y"]) == 0
    assert [c["agent"] for c in calls] == ["qwen", "claude"]
    assert main(["--agent", "Bad Name", "z"]) == 2


@pytest.mark.parametrize(
    "body",
    ["bogus = 1", 'agent = ""', 'agent = "Bad"', 'language = "fr"', "max_cost = 1", "not toml ["],
)
def test_bad_config_exits_2(tmp_path, body, capsys):
    path = tmp_path / "config" / "config.toml"
    path.parent.mkdir()
    path.write_text(body)
    path.chmod(0o600)
    assert main(["x"]) == 2
    assert "Konfiguration" in capsys.readouterr().err


def test_failed_task_and_empty_text_exit_2(bridge, capsys):
    _, replies = bridge
    replies.append({"id": "t", "state": "failed", "error": {"code": "agent_denied"}})
    assert main(["x"]) == 2
    assert "agent_denied" in capsys.readouterr().err
    replies.append({"id": "t", "state": "failed", "error": {"code": "a b; rm"}})
    assert main(["x"]) == 2
    assert "(unknown)" in capsys.readouterr().err
    replies.append(done(text="  "))
    assert main(["x"]) == 2
    assert "keinen Text" in capsys.readouterr().err


def test_bridge_error_is_one_line(monkeypatch, capsys):
    async def down(*_a, **_k):
        raise KirosError("coord.unreachable")

    monkeypatch.setattr(coordinator, "ask", down)
    assert main(["x"]) == 2
    assert capsys.readouterr().err.strip()


def test_answer_control_characters_are_escaped(bridge, capsys):
    _, replies = bridge
    replies.append(done(text="ok\x1b[31m"))
    assert main(["x"]) == 0
    assert "ok\\u001b[31m" in capsys.readouterr().out


def test_repl_keeps_context_switches_agent_and_counts_usage(bridge, monkeypatch, capsys):
    calls, replies = bridge
    replies.extend([done("eins"), done("zwei", reported_cost_usd="0.000010"), done("drei")])
    lines = iter(
        [
            "erste",
            "zweite",
            "/cost",
            "/agent",
            "/agent grok",
            "/agent qwen",
            "dritte",
            "/new",
            "/help",
            "/bogus",
            "/quit",
        ]
    )
    monkeypatch.setattr(builtins, "input", lambda _p: next(lines))
    assert main([]) == 0
    assert calls[0]["prompt"] == "erste"
    assert "user: erste" in calls[1]["prompt"] and "assistant: eins" in calls[1]["prompt"]
    assert calls[2]["agent"] == "qwen" and calls[2]["prompt"] == "dritte"  # switch clears context
    cap = capsys.readouterr()
    assert "Prompt 8 + Antwort 4 Tokens, gemeldete Kosten $0.000010 USD" in cap.out
    assert "Agent: openrouter" in cap.out and "Agent: qwen" in cap.out
    assert "grok ist in KiraBridge nicht freigegeben" in cap.err
    for command in ("/agent", "/cost", "/new", "/send", "/inbox", "/help", "/quit"):
        assert command in cap.out
    assert "/help" in cap.err


def test_ctrl_c_stops_waiting_without_resend(monkeypatch, capsys):
    calls = []

    async def ask(*_a, **_k):
        calls.append(1)
        raise KeyboardInterrupt

    monkeypatch.setattr(coordinator, "ask", ask)
    assert main(["x"]) == 130
    assert calls == [1] and "Abgebrochen" in capsys.readouterr().err


def test_agents_lists_permission(bridge, capsys):
    assert main(["agents"]) == 0
    out = capsys.readouterr().out
    assert "openrouter (openrouter_api)\n" in out and "grok (grok_acp) (nicht freigegeben)" in out


def test_english_and_help(bridge, capsys):
    assert main(["--lang", "en", "x"]) == 0
    assert "prompt 4 + answer 2 tokens" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert "--agent" in out and "agents, team, mcp" in out
    for gone in ("--model", "--max-cost", "--allow-paid", "--tools"):
        assert gone not in out


def test_catalogs_have_the_same_keys():
    from kiros.i18n import _CATALOG

    assert set(_CATALOG["de"]) == set(_CATALOG["en"])
