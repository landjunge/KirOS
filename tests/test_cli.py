"""Terminal chat: each turn is one KiraBridge agent task (fake coordinator)."""

from __future__ import annotations

import builtins
import json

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
        assert receipt["evidence"]["tollgate_catalog_revision"] is None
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


def test_tollgate_budget_denial_is_distinct_from_provider_refusal(bridge, capsys):
    calls, replies = bridge
    replies.append({"id": "k", "state": "failed", "error": {"code": "tollgate_budget_denied"}})
    assert main(["x"]) == 2
    err = capsys.readouterr().err
    assert "vor dem Anbieter gestoppt" in err
    assert "Budget und Freigabe in TollGate" in err
    assert "Arbeitsordner" in err
    assert len(calls) == 1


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
    assert calls[1]["prompt"] == "second"
    assert "user: second" in calls[2]["prompt"]
    assert "user: first" not in calls[2]["prompt"]
    assert calls[3]["prompt"] == "fourth"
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


def test_workspace_model_switch_applies_next_turn_without_resetting_conversation(
    bridge, monkeypatch, tmp_path, capsys
):
    import os

    from kiros import host, host_session

    calls, _ = bridge
    inventory_reads = []

    async def scoped_engine(**options):
        model = member["model"]
        inventory_reads.append(model)
        return coordinator.Engine(
            agent="openrouter",
            configured_model=model,
            models=tuple(row for row in ENGINE.models if row.id == model),
            tool_operations=ENGINE.tool_operations,
        )

    monkeypatch.setattr(coordinator, "engine", scoped_engine)
    credential = tmp_path / "session.json"
    credential.write_text(json.dumps({"session": "kiros#7"}))
    member = {"id": "member", "cli": "kiros", "model": ENGINE.models[0].id}
    team = {"id": "team", "members": [member]}
    row = {
        "id": "kiros#7",
        "bridge_session": "kiros#7",
        "pid": os.getpid(),
        "team_id": "team",
        "member_id": "member",
        "cli": "kiros",
        "state": "running",
    }
    registry = [row]
    monkeypatch.setattr(host, "load", lambda: {"teams": [team]})
    monkeypatch.setattr(host_session, "read_registry", lambda: registry)

    def inputs():
        yield "First message"
        member["model"] = ENGINE.models[1].id
        yield "Next message"
        registry.clear()
        yield "Do not send after the binding disappears"
        yield "/quit"

    lines = inputs()
    monkeypatch.setattr(builtins, "input", lambda _: next(lines))
    assert main(["--session-file", str(credential), "--model", ENGINE.models[0].id]) == 0
    assert [turn["model"] for turn in calls] == [item.id for item in ENGINE.models]
    assert inventory_reads == [row.id for row in ENGINE.models]
    assert "First message" in calls[1]["prompt"] and "answer" in calls[1]["prompt"]
    assert "nicht bestätigt" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("catalog", "expected"),
    [
        ({"epoch": "test", "revision": 7, "extra": "omit"}, {"epoch": "test", "revision": 7}),
        ({"epoch": "test", "revision": 0}, {"epoch": "test", "revision": 0}),
        ({"epoch": "test", "revision": True}, None),
        ({"epoch": "test", "revision": -1}, None),
        ({"epoch": {}, "revision": 7}, None),
        ({"revision": 7}, None),
        ("unknown", None),
    ],
)
def test_housekeeper_receipt_projects_catalog_revision(bridge, capsys, catalog, expected):
    calls, replies = bridge
    task_id = cli.order_task_id("review", "hausmeister")
    replies.append(dict(done(tollgate_catalog_revision=catalog), id=task_id))
    args = ["--housekeeper", "--order-id", "review", "--principal", "hausmeister", "Review"]
    assert main(args) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["evidence"]["tollgate_catalog_revision"] == expected
    assert receipt["evidence"]["tollgate_decision"] == "allow"
    assert len(calls) == 1


def test_housekeeper_mode_keeps_existing_order_and_uses_same_core_id(bridge, capsys):
    calls, replies = bridge
    order_id = "overview-review-synthetic"
    expected_task = cli.order_task_id(order_id, "hausmeister")
    replies.append(dict(done(), id=expected_task))
    assert (
        main(
            [
                "--housekeeper",
                "--order-id",
                order_id,
                "--principal",
                "hausmeister",
                "Saved review",
            ]
        )
        == 0
    )
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["order_id"] == order_id and receipt["task_id"] == expected_task
    (call,) = calls
    assert (call["housekeeper_order"], call["task_id"], call["prompt"]) == (
        order_id,
        expected_task,
        "Saved review",
    )
    request = coordinator.turn_request(
        "openrouter",
        "Saved review",
        cwd="/tmp",
        timeout=1,
        housekeeper_order=order_id,
        task_id=expected_task,
    )["request"]
    assert request["arguments"]["housekeeper_order"] == order_id
    assert request["idempotency_key"] == request["task_id"] == expected_task
    assert main(["--housekeeper", "No order id"]) == 2
    assert len(calls) == 1


def test_readonly_selection_cannot_start_a_chat_turn(bridge, monkeypatch, capsys):
    from dataclasses import replace

    async def engine(**options):
        return replace(ENGINE, dispatch_error="worker.vault")

    monkeypatch.setattr(coordinator, "engine", engine)
    assert main(["--model", "nvidia/x:free", "Probe"]) != 0
    assert "4AllPass" in capsys.readouterr().err
    assert not bridge[0]
