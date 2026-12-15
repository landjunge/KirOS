"""Terminal chat: each turn is one KiraBridge agent task (fake coordinator)."""

from __future__ import annotations

import builtins
import json

import pytest

from kiros import cli, coordinator
from kiros.cli import main
from kiros.config import config_path, load_config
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


ENGINE = coordinator.Engine(
    agent="openrouter",
    configured_model="particle-ai/particle-1:free",
    models=(
        coordinator.Model("particle-ai/particle-1:free", paid=False, tools=True),
        coordinator.Model("nvidia/x:free", paid=False, tools=False),
    ),
    tool_operations=("file.read", "file.list", "file.write"),
)


@pytest.fixture
def bridge(monkeypatch):
    calls = []
    replies = []

    async def ask(agent, prompt, **options):
        calls.append({"agent": agent, "prompt": prompt, **options})
        return replies.pop(0) if replies else done()

    async def engine(**options):
        return ENGINE

    monkeypatch.setattr(coordinator, "ask", ask)
    monkeypatch.setattr(coordinator, "engine", engine)
    return calls, replies


def test_macos_config_location_keeps_existing_preferences_and_respects_overrides(
    monkeypatch, tmp_path
):
    from pathlib import Path

    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    current = tmp_path / "Library/Application Support/KiraBridge Family/KirOS/config.toml"
    legacy = tmp_path / ".config/kiros/config.toml"
    assert config_path({}) == current
    assert not current.parent.exists()

    legacy.parent.mkdir(parents=True)
    legacy.write_text("tools = true\n")
    assert config_path({}) == legacy
    assert load_config({}).tools is True

    current.parent.mkdir(parents=True)
    current.write_text("tools = false\n")
    assert config_path({}) == current
    assert load_config({}).tools is False
    assert config_path({"KIROS_CONFIG_HOME": str(tmp_path / "custom")}) == (
        tmp_path / "custom/config.toml"
    )
    assert config_path({"XDG_CONFIG_HOME": str(tmp_path / "xdg")}) == (
        tmp_path / "xdg/kiros/config.toml"
    )


def test_single_prompt_runs_kiros_on_the_bridge_engine(bridge, capsys):
    calls, _ = bridge
    assert main(["Hallo"]) == 0
    (call,) = calls
    assert call["agent"] == "openrouter" and call["prompt"] == "Hallo"
    assert call["model"] is None and call["tools"] == ()
    assert call["principal"] == "local" and call["config_path"] is None
    assert call["timeout"] == cli.TURN_TIMEOUT
    out = capsys.readouterr().out
    assert out.startswith("answer\n")
    assert "KirOS · particle-ai/particle-1:free · Prompt 4 + Antwort 2 Tokens" in out
    assert "$0.000000 USD · TollGate: allow" in out


@pytest.mark.parametrize("override", [None, "explicit-api"])
@pytest.mark.parametrize("order", [False, True])
def test_configured_text_api_and_explicit_override(bridge, monkeypatch, tmp_path, override, order):
    from dataclasses import replace

    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text('[api_defaults]\ntext = "configured-api"\n')

    async def engine(*, agent, **options):
        return replace(ENGINE, agent=agent)

    monkeypatch.setattr(coordinator, "engine", engine)
    args = ["--order-id", "api-default", "--principal", "kiros"] if order else []
    if override is not None:
        args.extend(("--api", override))
    calls, _ = bridge
    assert main([*args, "Auftrag"]) == 0
    assert calls[0]["agent"] == (override or "configured-api")


def test_order_uses_shared_turn_with_stable_identity_and_explicit_tools(bridge, capsys):
    calls, replies = bridge
    task_id = cli.order_task_id("job-1", "hausmeister")
    replies.extend(dict(done(), id=task_id) for _ in range(2))
    order = ["--order-id", "job-1", "--principal", "hausmeister", "--allow-tool", "file.read"]
    for _ in range(2):
        assert main([*order, "Auftrag"]) == 0
        receipt = json.loads(capsys.readouterr().out)
        assert receipt["order_id"] == "job-1"
        assert receipt["task_id"] == task_id
        assert receipt["success"] is True and receipt["text"] == "answer"
        assert receipt["evidence"]["selected_model"] == ENGINE.configured_model
        assert receipt["evidence"]["reported_cost_usd"] == "0"
    first, second = calls
    assert first["agent"] == second["agent"] == ENGINE.agent
    assert first["principal"] == second["principal"] == "hausmeister"
    assert first["prompt"] == second["prompt"] == "Auftrag"
    assert first["task_id"] == second["task_id"]
    assert first["wait_for_approval"] is False
    assert first["tools"] == second["tools"] == ("file.read",)


@pytest.mark.parametrize(
    "flags",
    [[], ["--tools"], ["--allow-tool", "not.granted"]],
)
def test_order_rejects_missing_principal_or_broader_tool_scope(bridge, capsys, flags):
    calls, _ = bridge
    principal = ["--principal", "hausmeister"] if flags else []
    assert main(["--order-id", "job-1", *principal, *flags, "Auftrag"]) == 2
    assert calls == []
    if flags[:1] == ["--allow-tool"]:
        result = json.loads(capsys.readouterr().out)
        assert result["error"] == "order.tool_unavailable"
        assert result["success"] is False


def test_order_without_tool_flags_does_not_inherit_chat_tool_setting(bridge, tmp_path, capsys):
    calls, _ = bridge
    path = tmp_path / "config" / "config.toml"
    path.parent.mkdir()
    path.write_text("tools = true\n")
    path.chmod(0o600)
    assert main(["--order-id", "job-1", "--principal", "hausmeister", "Auftrag"]) == 0
    assert calls[0]["tools"] == ()
    assert json.loads(capsys.readouterr().out)["success"] is True


def test_order_profile_reuses_saved_instructions_and_tool_policy(bridge, tmp_path, capsys):
    calls, _ = bridge
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text(
        '[order_profiles.hausmeister]\ninstructions_file = "hausmeister.txt"\n'
        'allow_tools = ["file.read"]\n'
    )
    (config_dir / "hausmeister.txt").write_text("Prüfe auf Widersprüche.", encoding="utf-8")
    arguments = [
        "--order-id",
        "profile-1",
        "--principal",
        "kiros",
        "--order-profile",
        "hausmeister",
    ]
    assert main([*arguments, "Projekt Zeder"]) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["success"]
    assert calls[0]["prompt"] == "Prüfe auf Widersprüche.\n\nProjekt Zeder"
    assert calls[0]["tools"] == ("file.read",)
    calls.clear()
    assert main([*arguments, "--allow-tool", "file.not_granted", "Projekt Zeder"]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "order.tool_unavailable"
    assert calls == []


def test_model_and_tools_flags_and_config(bridge, tmp_path, capsys):
    calls, _ = bridge
    assert main(["--model", "nvidia/x:free", "x"]) == 0
    assert calls[-1]["model"] == "nvidia/x:free"
    assert main(["--tools", "x"]) == 0
    assert calls[-1]["tools"] == ENGINE.tool_operations
    # Tools with a model that cannot call them are refused before anything is sent.
    assert main(["--tools", "--model", "nvidia/x:free", "x"]) == 2
    assert "kann keine Werkzeuge" in capsys.readouterr().err
    assert main(["--model", "openai/unknown", "x"]) == 2
    assert "nicht auf der KiraBridge-Liste" in capsys.readouterr().err
    assert len(calls) == 2
    path = tmp_path / "config" / "config.toml"
    path.parent.mkdir()
    path.write_text('model = "nvidia/x:free"\nlanguage = "en"\n')
    path.chmod(0o600)
    assert load_config().model == "nvidia/x:free"
    assert main(["y"]) == 0
    assert calls[-1]["model"] == "nvidia/x:free"


@pytest.mark.parametrize(
    "body",
    [
        "bogus = 1",
        'agent = "qwen"',
        'model = "Bad Name"',
        "tools = 1",
        'language = "fr"',
        "not toml [",
    ],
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


def test_bridge_error_is_one_line(bridge, monkeypatch, capsys):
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


def test_repl_keeps_context_switches_model_and_tools_and_counts_usage(bridge, monkeypatch, capsys):
    calls, replies = bridge
    replies.extend(
        [done("eins"), done("zwei", reported_cost_usd="0.000010", tool_call_count=2), done("drei")]
    )
    lines = iter(
        [
            "erste",
            "/tools on",
            "zweite",
            "/cost",
            "/model",
            "/model openai/unknown",
            "/model nvidia/x:free",
            "/tools off",
            "/model nvidia/x:free",
            "dritte",
            "/tools maybe",
            "/new",
            "/help",
            "/bogus",
            "/quit",
        ]
    )
    monkeypatch.setattr(builtins, "input", lambda _p: next(lines))
    assert main([]) == 0
    assert calls[0]["prompt"] == "erste" and calls[0]["tools"] == ()
    assert "user: erste" in calls[1]["prompt"] and "assistant: eins" in calls[1]["prompt"]
    assert calls[1]["tools"] == ENGINE.tool_operations
    assert calls[2]["model"] == "nvidia/x:free" and calls[2]["tools"] == ()
    cap = capsys.readouterr()
    assert "Werkzeuge: 2" in cap.out
    assert "Prompt 8 + Antwort 4 Tokens, gemeldete Kosten $0.000010 USD" in cap.out
    assert "* particle-ai/particle-1:free (kostenlos, Werkzeuge)" in cap.out
    assert "  nvidia/x:free (kostenlos)" in cap.out
    assert "Modell: nvidia/x:free" in cap.out and "Werkzeuge an." in cap.out
    assert "nicht auf der KiraBridge-Liste" in cap.err
    assert "kann keine Werkzeuge" in cap.err  # /model nvidia while tools were on
    assert "Verwendung: /tools" in cap.err
    for command in ("/model", "/tools", "/cost", "/new", "/send", "/inbox", "/help", "/quit"):
        assert command in cap.out
    assert "/agent" not in cap.out


def test_ctrl_c_stops_waiting_without_resend(bridge, monkeypatch, capsys):
    calls = []

    async def ask(*_a, **_k):
        calls.append(1)
        raise KeyboardInterrupt

    monkeypatch.setattr(coordinator, "ask", ask)
    assert main(["x"]) == 130
    assert calls == [1] and "Abgebrochen" in capsys.readouterr().err


def test_kiros_forwards_to_no_other_agent(bridge, capsys):
    with pytest.raises(SystemExit):
        main(["--agent", "qwen", "x"])
    assert main(["agents"]) == 0  # no subcommand: a one-word prompt for KirOS itself
    calls, _ = bridge
    assert calls[-1]["agent"] == "openrouter" and calls[-1]["prompt"] == "agents"


def test_english_and_help(bridge, capsys):
    assert main(["--lang", "en", "x"]) == 0
    assert "prompt 4 + answer 2 tokens" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert "--model" in out and "--tools" in out and "team, mcp" in out
    for gone in ("--agent", "--max-cost", "--allow-paid"):
        assert gone not in out


def test_catalogs_have_the_same_keys():
    from kiros.i18n import _CATALOG

    assert set(_CATALOG["de"]) == set(_CATALOG["en"])


def test_tools_never_run_in_the_home_folder(bridge, monkeypatch, tmp_path, capsys):
    calls, _ = bridge
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    assert main(["--tools", "x"]) == 2
    assert "Projektordner" in capsys.readouterr().err and not calls
    project = tmp_path / "projekt"
    project.mkdir()
    monkeypatch.chdir(project)
    assert main(["--tools", "x"]) == 0 and calls


def test_repl_answers_the_sender_whose_request_kirabridge_typed(bridge, monkeypatch, capsys):
    calls, replies = bridge
    failed = {"id": "k", "state": "failed", "error": {"code": "x"}}
    replies.extend([done("Zusammenfassung"), done("eigene Antwort"), failed])
    message = {"id": "m1", "sender": "local", "body": "Auftrag"}
    answered = []

    async def addressed(text, **options):
        return message if text == "Auftrag" else None

    async def answer(found, text, **options):
        answered.append((found["id"], text))
        return {"ok": True}

    monkeypatch.setattr(coordinator, "addressed", addressed)
    monkeypatch.setattr(coordinator, "answer", answer)
    lines = iter(["Auftrag", "selbst getippt", "Auftrag", "/quit"])
    monkeypatch.setattr(builtins, "input", lambda _p: next(lines))
    assert main([]) == 0
    assert [call["prompt"].splitlines()[-1] for call in calls][0] == "Auftrag"
    assert answered[0] == ("m1", "Zusammenfassung")
    assert answered[1][0] == "m1" and "nicht ausführen" in answered[1][1]
    assert len(answered) == 2
    out = capsys.readouterr().out
    assert out.count("⋯ KirOS arbeitet (Strg+C bricht ab)") == 3
    assert out.count("↳ Antwort an local gesendet.") == 2
    assert out.index("⋯ KirOS arbeitet") < out.index("Zusammenfassung")


def test_repl_working_row_matches_the_kirabridge_reader():
    from kiros.i18n import set_language, t

    rows = []
    for language in ("de", "en"):
        set_language(language)
        rows.append(t("repl.working"))
    set_language("de")
    assert rows == ["⋯ KirOS arbeitet (Strg+C bricht ab)", "⋯ KirOS is working (Ctrl+C cancels)"]


def test_a_team_delivery_gives_the_model_the_request_without_the_routing_note(
    bridge, monkeypatch, capsys
):
    calls, _ = bridge
    line = "Frage [Team t, Nachricht tm-1; Antwort mit: team send]"

    async def addressed(text, **options):
        return {"id": "tm-1", "sender": "codex", "team_id": "t", "source": "team", "body": "Frage"}

    async def answer(found, text, **options):
        return {"ok": True}

    monkeypatch.setattr(coordinator, "addressed", addressed)
    monkeypatch.setattr(coordinator, "answer", answer)
    lines = iter([line, "/quit"])
    monkeypatch.setattr(builtins, "input", lambda _p: next(lines))
    assert main([]) == 0
    assert calls[0]["prompt"] == "Frage"
    assert "↳ Antwort an codex gesendet." in capsys.readouterr().out


def test_version_answers_without_loading_kirabridge(capsys):
    import subprocess
    import sys as system

    code = (
        "import sys;from kiros.launcher import main;rc=main(['--version']);"
        "assert 'kirabridge' not in sys.modules and 'kiros.cli' not in sys.modules;sys.exit(rc)"
    )
    result = subprocess.run([system.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout.strip().startswith("kiros ")


def test_launcher_passes_everything_else_to_the_cli(bridge, capsys):
    from kiros.launcher import main as launch

    calls, _ = bridge
    assert launch(["Hallo"]) == 0
    assert calls[0]["prompt"] == "Hallo"


def test_workdir_sets_the_session_folder(bridge, tmp_path, monkeypatch, capsys):
    calls, _ = bridge
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "arbeit"
    folder.mkdir()
    assert main(["--workdir", str(folder), "Hallo"]) == 0
    assert calls[0]["cwd"] == str(folder.resolve())
    assert main(["--workdir", str(tmp_path / "fehlt"), "Hallo"]) == 2
    assert "Arbeitsordner nicht gefunden" in capsys.readouterr().err


def test_rate_limit_is_explained_in_plain_words(bridge, capsys):
    _, replies = bridge
    replies.append(
        {
            "id": "k",
            "state": "unknown",
            "error": {"code": "provider_rejected"},
            "evidence": {"provider_error": {"category": "rate_limit", "http_status": 429}},
        }
    )
    assert main(["x"]) == 2
    err = capsys.readouterr().err
    assert "provider_rejected" in err and "Rate-Limit" in err and "Arbeitsordner" in err


@pytest.mark.parametrize("inherited", [None, "parent.json", ""])
def test_session_file_makes_kiros_speak_as_its_own_session(
    bridge, tmp_path, monkeypatch, capsys, inherited
):
    import json
    import os

    key = "KIRABRIDGE_SESSION_FILE"
    if inherited is not None:
        monkeypatch.setenv(key, inherited)
    assert os.environ.get(key) == inherited
    path = tmp_path / "kiros-2.json"
    path.write_text(json.dumps({"session": "kiros#2", "key": "geheim" * 8}))
    argv = ["--session-file", str(path)]

    def quit_repl(_prompt):
        assert os.environ[key] == str(path)
        return "/quit"

    monkeypatch.setattr(builtins, "input", quit_repl)
    assert main(argv) == 0
    assert os.environ.get(key) == inherited
    out = capsys.readouterr().out
    assert "Sitzung kiros#2" in out and "geheim" not in out
    assert main([*argv, "--workdir", str(tmp_path / "missing")]) == 2
    assert os.environ.get(key) == inherited
    assert main(["--session-file", str(tmp_path / "fehlt.json"), "x"]) == 2
    assert os.environ.get(key) == inherited

    def interrupt(_prompt):
        assert os.environ[key] == str(path)
        raise RuntimeError("interrupted")

    monkeypatch.setattr(builtins, "input", interrupt)
    with pytest.raises(RuntimeError, match="interrupted"):
        main(argv)
    assert os.environ.get(key) == inherited


def test_repl_switches_between_authorized_api_profiles(bridge, monkeypatch, capsys):
    from dataclasses import replace

    calls, _ = bridge
    key_profile = replace(ENGINE, agent="openrouter-project")
    groq = coordinator.Engine("groq", "groq-model", (), (), "groq_api")

    async def engines(**_):
        return ENGINE, key_profile, groq

    monkeypatch.setattr(coordinator, "engines", engines)
    lines = iter(
        [
            "/api",
            "/model nvidia/x:free",
            "first",
            "/api openrouter-project",
            "second",
            "/api unknown",
            "third",
            "/api groq",
            "/model",
            "fourth",
            "/quit",
        ]
    )
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(lines))
    assert main([]) == 0
    assert [turn["agent"] for turn in calls] == [
        "openrouter",
        "openrouter-project",
        "openrouter-project",
        "groq",
    ]
    assert [turn["model"] for turn in calls] == ["nvidia/x:free", None, None, None]
    assert "user: first" in calls[1]["prompt"]
    assert "user: third" in calls[3]["prompt"]
    out = capsys.readouterr()
    assert "* openrouter (openrouter_api)" in out.out
    assert "groq (groq_api)" in out.out and "konfigurierte Modell groq-model" in out.out
    assert "API-Profil nicht verfügbar" in out.err and "unknown" not in out.err


def test_headless_order_can_pin_an_api_profile(bridge, monkeypatch, capsys):
    calls, _ = bridge
    groq = coordinator.Engine("groq", "groq-model", (), (), "groq_api")

    async def engine(*, agent, **_):
        assert agent == groq.agent
        return groq

    monkeypatch.setattr(coordinator, "engine", engine)
    task_id = cli.order_task_id("groq-job", "hausmeister")
    bridge[1].append(dict(done(), id=task_id))
    assert main(["--order-id", "groq-job", "--principal", "hausmeister", "--api", "groq", "x"]) == 0
    assert calls[0]["agent"] == "groq" and calls[0]["task_id"] == task_id
    assert calls[0]["tools"] == () and calls[0]["model"] is None
    assert json.loads(capsys.readouterr().out)["task_id"] == task_id


@pytest.mark.parametrize("prompt", ["", "Prüfe die Liste"])
def test_order_uses_saved_instructions_and_stable_task_id(bridge, tmp_path, capsys, prompt):
    path = tmp_path / "SKILL.md"
    path.write_text("Ordne die Einträge.\nSchreibrechte gelten wie vorgegeben.", encoding="utf-8")
    calls, replies = bridge
    task_id = cli.order_task_id("saved-1", "hausmeister")
    args = [
        "--order-id",
        "saved-1",
        "--principal",
        "hausmeister",
        "--instructions-file",
        str(path),
        "--allow-tool",
        "file.read",
        *([prompt] if prompt else []),
    ]
    replies.extend(dict(done(), id=task_id) for _ in range(2))
    for _ in range(2):
        assert main(args) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["task_id"] == task_id and result["success"]
    expected = path.read_text(encoding="utf-8") + ("\n\n" + prompt if prompt else "")
    assert [turn["prompt"] for turn in calls] == [expected, expected]
    assert [turn["tools"] for turn in calls] == [("file.read",), ("file.read",)]


@pytest.mark.parametrize(
    ("body", "error"),
    [
        (None, "order.instructions_unreadable"),
        (b"\xff", "order.instructions_not_text"),
        (b"\x00 unsafe", "order.instructions_not_text"),
        (b"  \n", "order.instructions_not_text"),
        (b"a" * (cli.MAX_PROMPT_BYTES + 1), "err.prompt_too_big"),
        (b"a" * cli.MAX_PROMPT_BYTES, "failed"),
    ],
)
def test_invalid_or_oversized_saved_instructions_stop_before_dispatch(
    bridge, tmp_path, capsys, body, error
):
    path = tmp_path / "instructions.txt"
    if body is not None:
        path.write_bytes(body)
    assert (
        main(
            [
                "--order-id",
                "saved-1",
                "--principal",
                "hausmeister",
                "--instructions-file",
                str(path),
                "Arbeit",
            ]
        )
        == 2
    )
    assert bridge[0] == []
    receipt = json.loads(capsys.readouterr().out)
    assert not receipt["success"] and receipt["error"] == error


def test_instructions_file_requires_order(bridge, tmp_path, capsys):
    path = tmp_path / "unneeded.txt"
    assert main(["--instructions-file", str(path), "x"]) == 2
    assert bridge[0] == []
    assert "--instructions-file" in capsys.readouterr().err


def test_order_rejects_nonregular_instructions_without_waiting(bridge, tmp_path, capsys):
    import os

    path = tmp_path / "instructions"
    os.mkfifo(path)
    assert (
        main(
            [
                "--order-id",
                "saved-1",
                "--principal",
                "hausmeister",
                "--instructions-file",
                str(path),
            ]
        )
        == 2
    )
    assert bridge[0] == []
    assert json.loads(capsys.readouterr().out)["error"] == "order.instructions_unreadable"


def test_headless_order_reports_public_provider_failure_evidence(bridge, capsys):
    _, replies = bridge
    replies.append(
        {
            "state": "unknown",
            "error": {"code": "provider_rejected"},
            "evidence": {
                "provider_error": {
                    "provider": "openrouter",
                    "http_status": 401,
                    "category": "authentication",
                    "message": "secret provider detail",
                }
            },
        }
    )
    assert main(["--order-id", "failed-1", "--principal", "kiros", "Auftrag"]) == 2
    output = capsys.readouterr().out
    assert "secret provider detail" not in output
    receipt = json.loads(output)
    assert receipt["state"] == "unknown"
    assert receipt["evidence"]["provider_error"] == {
        "provider": "openrouter",
        "http_status": 401,
        "category": "authentication",
    }


@pytest.mark.parametrize("second_profile", ["groq", "unapproved"])
def test_chain_uses_explicit_api_profiles_and_reuses_completed_outputs(
    bridge, monkeypatch, capsys, second_profile
):
    calls, replies = bridge
    groq = coordinator.Engine("groq", "groq-model", (), (), "groq_api")

    async def engines(**_):
        return ENGINE, groq

    monkeypatch.setattr(coordinator, "engines", engines)
    replies.extend([done(text="Ergebnis A"), done(text="Ergebnis B")])
    steps = [
        {"prompt": "Fasse das Projekt zusammen."},
        {"api": second_profile, "prompt": "Prüfe die Zusammenfassung."},
    ]
    lines = iter([f"/chain-default text {ENGINE.agent}", "/chain " + json.dumps(steps), "/quit"])
    monkeypatch.setattr(builtins, "input", lambda _: next(lines))
    assert main([]) == 0
    captured = capsys.readouterr()
    if second_profile == "unapproved":
        assert not calls
        return
    assert [turn["agent"] for turn in calls] == [ENGINE.agent, "groq"]
    assert calls[0]["prompt"] == steps[0]["prompt"]
    assert "assistant: Ergebnis A" in calls[1]["prompt"]
    assert calls[1]["prompt"].endswith("user: Prüfe die Zusammenfassung.\nassistant:")
    assert "Ergebnis A" in captured.out
    assert "Ergebnis B" in captured.out


@pytest.mark.parametrize("budget_pause", [False, True])
def test_chain_resumes_only_a_predispatch_budget_stop(bridge, monkeypatch, capsys, budget_pause):
    calls, replies = bridge
    groq = coordinator.Engine("groq", "groq-model", (), (), "groq_api")

    async def engines(**_):
        return ENGINE, groq

    monkeypatch.setattr(coordinator, "engines", engines)
    replies.extend(
        [
            done(text="Fertiger Teil"),
            (
                {"state": "failed", "error": {"code": "tollgate_budget_reached"}}
                if budget_pause
                else {"state": "unknown", "error": {"code": "provider_unknown"}}
            ),
            done(text="Fortsetzung"),
        ]
    )
    steps = [
        {"api": ENGINE.agent, "prompt": "Erster"},
        {"api": "groq", "prompt": "Zweiter"},
        {"api": ENGINE.agent, "prompt": "Dritter"},
    ]
    tail = [] if budget_pause else ["Führe den fertigen Teil aus."]
    lines = iter(["/chain " + json.dumps(steps), "/chain-resume", *tail, "/quit"])
    monkeypatch.setattr(builtins, "input", lambda _: next(lines))
    assert main([]) == 0
    if budget_pause:
        assert [turn["agent"] for turn in calls] == [ENGINE.agent, "groq", "groq", ENGINE.agent]
        assert calls[1]["prompt"] == calls[2]["prompt"]
        assert "assistant: Fertiger Teil" in calls[2]["prompt"]
        assert calls[-1]["prompt"].endswith("user: Dritter\nassistant:")
        assert "Schritt 2 pausiert" in capsys.readouterr().err
        return
    assert [turn["agent"] for turn in calls] == [ENGINE.agent, "groq", ENGINE.agent]
    assert [turn["prompt"].split("user: ")[-1] for turn in calls] == [
        "Erster",
        "Zweiter\nassistant:",
        "Führe den fertigen Teil aus.\nassistant:",
    ]
    assert "assistant: Fertiger Teil" in calls[-1]["prompt"]
    assert "angehalten" in capsys.readouterr().err


def test_chain_saves_speech_for_only_the_previous_answer(bridge, monkeypatch, tmp_path, capsys):
    from base64 import b64encode
    from dataclasses import replace
    from hashlib import sha256

    calls, replies = bridge
    api = replace(ENGINE, agent="openrouter-speech", speech_model="fish-audio/s3-pro:free")

    async def engines(**_):
        return ENGINE, api

    monkeypatch.setattr(coordinator, "engines", engines)
    audio = b"ID3synthetic-mp3"
    ready = done(
        "Audio bereit",
        mime_type="audio/mpeg",
        audio_bytes=len(audio),
        audio_sha256=sha256(audio).hexdigest(),
    )
    ready["result"]["audio_b64"] = b64encode(audio).decode("ascii")
    replies.extend((done("Sprich diesen Satz."), ready))
    target = tmp_path / "output.mp3"
    steps = [
        {"api": ENGINE.agent, "prompt": "Gib einen Satz aus."},
        {"speech_file": str(target)},
    ]
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text(f'[api_defaults]\nspeech = "{api.agent}"\n')
    lines = iter(["/chain " + json.dumps(steps), "/quit"])
    monkeypatch.setattr(builtins, "input", lambda _: next(lines))
    assert main(["--tools"]) == 0
    assert target.read_bytes() == audio
    assert calls[1]["prompt"] == "Sprich diesen Satz."
    assert calls[1]["output"] == "speech"
    assert calls[0]["tools"] == ENGINE.tool_operations
    assert calls[1]["tools"] == ()
    assert "Sprachausgabe gespeichert unter" in capsys.readouterr().out


def test_speech_order_preserves_an_existing_file(bridge, tmp_path, capsys):
    calls, _ = bridge
    target = tmp_path / "report.mp3"
    target.write_bytes(b"existing file")
    assert (
        main(
            ["--order-id", "speech-1", "--principal", "kiros", "--speech-file", str(target), "Text"]
        )
        == 2
    )
    assert target.read_bytes() == b"existing file"
    assert calls == []
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["error"] == "speech.destination"
