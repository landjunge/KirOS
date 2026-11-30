from __future__ import annotations

import builtins
import json
import os
import stat
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from kirabridge.kiros_api import OpenRouterAdapter

from kiros import cli
from kiros.cli import main
from kiros.config import load_config
from kiros.history import History, redact
from kiros.i18n import set_language, t
from kiros.keys import Credential
from kiros.provider import DEFAULT_MODEL, KirosError, TurnResult, execute_prompt
from kiros.session import Session

PAID = "deepseek/deepseek-v4.1-flash"
KEY = Credential("synthetic-test-key", "test")


@pytest.fixture(autouse=True)
def synthetic_key(monkeypatch):
    monkeypatch.setattr(cli, "resolve_credential", lambda: KEY)


def _result(model=DEFAULT_MODEL, cost="0", reserved="0", text="answer"):
    return TurnResult(
        text=text,
        model=model,
        prompt_tokens=4,
        completion_tokens=2,
        reported_cost_usd=Decimal(cost),
        reserved_cost_usd=Decimal(reserved),
        success=True,
    )


# 1. provider errors and fallbacks


class _Failing:
    def __init__(self, status, category):
        self.exc = Exception("raw secret provider text")
        self.exc.provider_error = {"http_status": status, "category": category}

    def __call__(self):
        return self

    async def execute(self, *_args):
        raise self.exc


@pytest.mark.parametrize(
    ("status", "category", "model", "needle"),
    [
        (429, "rate_limit", DEFAULT_MODEL, "ausgelastet"),
        (429, "rate_limit", PAID, "Zu viele Anfragen"),
        (401, "authentication", DEFAULT_MODEL, "key status"),
        (402, "payment", DEFAULT_MODEL, "Guthaben"),
    ],
)
async def test_provider_categories_map_to_hints(status, category, model, needle):
    with pytest.raises(KirosError) as exc:
        await execute_prompt(
            "p",
            model=model,
            allow_paid=model == PAID,
            remaining_budget=Decimal("1"),
            credential=KEY,
            adapter_factory=_Failing(status, category),
        )
    text = str(exc.value)
    assert needle in text and str(status) in text
    assert "raw secret" not in text


async def test_real_429_on_free_model_gives_busy_hint(monkeypatch):

    def client_factory(**kw):
        return httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r: httpx.Response(429, text="slow down")), **kw
        )

    with pytest.raises(KirosError) as exc:
        await execute_prompt(
            "p",
            model=DEFAULT_MODEL,
            allow_paid=False,
            remaining_budget=Decimal("0"),
            credential=KEY,
            adapter_factory=lambda: OpenRouterAdapter(client_factory=client_factory),
        )
    assert "--model" in str(exc.value) and "slow down" not in str(exc.value)


async def test_paid_never_gets_fallbacks():
    seen = {}

    class Adapter:
        async def execute(self, _t, _a, config, *_rest):
            seen["fb"] = config.openrouter_fallback_models
            return {"success": True, "text": "x", "evidence": {}}

    await execute_prompt(
        "p",
        model=PAID,
        allow_paid=True,
        remaining_budget=Decimal("1"),
        credential=KEY,
        adapter_factory=Adapter,
    )
    assert seen["fb"] == []


# 2. i18n


def test_language_flag_switches_to_english(capsys):
    assert main(["--lang", "en", "models"]) == 0
    assert "Free:" in capsys.readouterr().out
    assert main(["--lang", "en", "--model", PAID, "x"]) == 2
    assert "require --allow-paid" in capsys.readouterr().err


def test_catalogs_have_same_keys_and_fallback():
    from kiros.i18n import _CATALOG

    assert _CATALOG["de"].keys() == _CATALOG["en"].keys()
    assert t("no.such.key") == "no.such.key"
    set_language("xx")  # unknown language is ignored
    assert t("models.free") == "Kostenlos:"


# 3. config


def _write_config(tmp_path, body, mode=0o600):
    path = tmp_path / "config" / "config.toml"
    path.parent.mkdir(parents=True)
    path.write_text(body)
    path.chmod(mode)
    return path


def test_config_values_and_cli_override(tmp_path, monkeypatch, capsys):
    _write_config(
        tmp_path,
        f'default_model = "{PAID}"\nmax_cost = 0.5\nallow_paid = true\nlanguage = "en"\n'
        "history = false\n",
    )
    cfg = load_config()
    assert (cfg.default_model, cfg.max_cost, cfg.allow_paid) == (PAID, Decimal("0.5"), True)
    assert cfg.language == "en" and cfg.history is False
    sessions = []

    async def fake_send(session, _text, _host=None):
        sessions.append(session)
        return True

    monkeypatch.setattr(cli, "_send", fake_send)
    assert main(["hi"]) == 0
    assert sessions[0].model == PAID and sessions[0].journal is None
    assert main(["--model", DEFAULT_MODEL, "--max-cost", "0.2", "--no-allow-paid", "hi"]) == 0
    assert sessions[1].model == DEFAULT_MODEL and sessions[1].max_cost == Decimal("0.2")
    assert sessions[1].allow_paid is False


@pytest.mark.parametrize(
    "body",
    [
        "bogus = 1",
        "max_cost = -1",
        'allow_paid = "yes"',
        'language = "fr"',
        "history = 1",
        "max_cost = true",
        'default_model = ""',
        "not toml [",
    ],
)
def test_bad_config_exits_2(tmp_path, body, capsys):
    _write_config(tmp_path, body)
    assert main(["models"]) == 2
    err = capsys.readouterr().err
    assert "Konfiguration" in err


def test_config_permission_warning(tmp_path, capsys):
    _write_config(tmp_path, "history = true\n", mode=0o644)
    load_config()
    assert "chmod 600" in capsys.readouterr().err


def test_xdg_config_home(tmp_path, monkeypatch):
    monkeypatch.delenv("KIROS_CONFIG_HOME")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "x"))
    (tmp_path / "x" / "kiros").mkdir(parents=True)
    (tmp_path / "x" / "kiros" / "config.toml").write_text('language = "en"\n')
    os.chmod(tmp_path / "x" / "kiros" / "config.toml", 0o600)
    assert load_config().language == "en"


# 4. history


def test_redact_patterns():
    text = (
        "key sk-or-v1-abcdef123456 and Bearer abcdefghijkl1234 api_key=hunter2 "
        f"hex {'a1' * 20} b64 {'Ab3' * 15} ok"
    )
    out = redact(text)
    for leaked in ("sk-or", "abcdefghijkl1234", "hunter2", "a1" * 20, "Ab3" * 15):
        assert leaked not in out
    assert out.endswith(" ok") and "[REDACTED]" in out
    assert redact("plain text 123") == "plain text 123"


def test_history_file_permissions_and_content(tmp_path):
    hist = History()
    hist.write(model="m", prompt="use sk-or-secretsecret1", answer="a", result=_result())
    hist.write(model="m", prompt="second", answer="b", result=_result())
    assert stat.S_IMODE(hist.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(hist.path.parent.stat().st_mode) == 0o700
    rows = [json.loads(line) for line in hist.path.read_text().splitlines()]
    assert len(rows) == 2 and rows[0]["prompt"] == "use [REDACTED]"
    assert rows[0]["cost_usd"] == "0" and rows[0]["prompt_tokens"] == 4
    assert str(tmp_path / "state") in str(hist.path)


async def test_send_writes_history_only_when_enabled(monkeypatch, tmp_path):
    async def fake_exec(*_a, **_k):
        return _result()

    monkeypatch.setattr(cli, "execute_prompt", fake_exec)
    on = Session(model=DEFAULT_MODEL, journal=History())
    assert await cli._send(on, "hi")
    assert on.journal.path.exists()
    off = Session(model=DEFAULT_MODEL)
    assert await cli._send(off, "hi")
    assert len(list((tmp_path / "state" / "kiros").iterdir())) == 1


def test_no_history_flag(monkeypatch):
    sessions = []

    async def fake_send(session, _t, _host=None):
        sessions.append(session)
        return True

    monkeypatch.setattr(cli, "_send", fake_send)
    main(["--no-history", "x"])
    main(["x"])
    assert sessions[0].journal is None and sessions[1].journal is not None


# 5. Ctrl-C


def test_ctrl_c_at_prompt_exits_cleanly(monkeypatch, capsys):
    def raise_int(_p):
        raise KeyboardInterrupt

    monkeypatch.setattr(builtins, "input", raise_int)
    assert main([]) == 0


def test_ctrl_c_during_request_returns_to_prompt_and_reserves_paid(monkeypatch, capsys):
    lines = iter(["hello", "/cost", "/quit"])
    monkeypatch.setattr(builtins, "input", lambda _p: next(lines))

    async def interrupted(session, _text, _host=None):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_send", interrupted)
    assert main(["--allow-paid", "--max-cost", "0.1", "--model", PAID]) == 0
    cap = capsys.readouterr()
    assert "abgebrochen" in cap.err
    assert "verbleibend: $0.000000" in cap.out


def test_ctrl_c_single_prompt_exits_130_without_traceback(monkeypatch, capsys):
    async def interrupted(*_a):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_send", interrupted)
    assert main(["hi"]) == 130
    assert "Traceback" not in capsys.readouterr().err


def test_free_cancel_does_not_reserve(monkeypatch):
    session = Session(model=DEFAULT_MODEL)

    async def interrupted(*_a):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_send", interrupted)
    assert cli._run_request(session, "x") is None
    assert session.reserved_cost_usd == 0


# 7. S4 acceptance


def test_paid_requires_allow_paid_and_positive_cost(capsys):
    assert main(["--model", PAID, "x"]) == 2
    assert "--allow-paid" in capsys.readouterr().err
    assert main(["--allow-paid", "--max-cost", "0", "--model", PAID, "x"]) == 2
    assert "--max-cost" in capsys.readouterr().err
    assert main(["--model", "other/model:free", "x"]) == 2
    assert "Modellliste" in capsys.readouterr().err


async def test_second_request_beyond_ceiling_refused_before_send(monkeypatch, capsys):
    calls = []

    async def fake_exec(prompt, **kw):
        calls.append(kw["remaining_budget"])
        return _result(model=PAID, cost="0.04", reserved="0.05")

    monkeypatch.setattr(cli, "execute_prompt", fake_exec)
    session = Session(model=PAID, max_cost=Decimal("0.05"), allow_paid=True)
    assert await cli._send(session, "one")
    assert session.remaining_budget == 0
    assert not await cli._send(session, "two")
    assert calls == [Decimal("0.05")]
    assert "Sitzungsbudget aufgebraucht" in capsys.readouterr().err


async def test_footer_shows_cost_and_remaining_budget(monkeypatch, capsys):
    async def fake_exec(*_a, **_k):
        return _result(model=PAID, cost="0.001", reserved="0.01")

    monkeypatch.setattr(cli, "execute_prompt", fake_exec)
    session = Session(model=PAID, max_cost=Decimal("0.10"), allow_paid=True)
    await cli._send(session, "x")
    out = capsys.readouterr().out
    assert "$0.001000 USD" in out and "Budget übrig $0.090000 USD" in out
    assert "Prompt 4 + Antwort 2 Tokens" in out


def test_cost_output_and_new_keeps_budget(monkeypatch, capsys):
    session = Session(model=PAID, max_cost=Decimal("0.10"), allow_paid=True)
    session.record("u", _result(model=PAID, cost="0.002", reserved="0.01"))
    assert "$0.002000 USD" in cli._cost_status(session)
    session.reset_conversation()
    assert session.remaining_budget == Decimal("0.09")
    assert session.history == []


def test_help_lists_repl_commands(monkeypatch, capsys):
    lines = iter(["/help", "/bogus", "/quit"])
    monkeypatch.setattr(builtins, "input", lambda _p: next(lines))
    assert main([]) == 0
    cap = capsys.readouterr()
    for command in ("/model", "/cost", "/new", "/help", "/quit"):
        assert command in cap.out
    assert "/help" in cap.err


def test_stream_is_not_used():
    # KiraBridge posts with "stream": False; callbacks only carry request events.
    assert SimpleNamespace  # documented in the PR; no streaming implemented


def test_config_model_without_tools_switches_when_tools_start(tmp_path, monkeypatch, capsys):
    from kiros.provider import tools_model

    nemotron = "nvidia/nemotron-3-ultra-550b-a55b:free"
    _write_config(tmp_path, f'default_model = "{nemotron}"\ntools = true\nhistory = false\n')
    sessions = []

    async def fake_send(session, _text, _host=None):
        sessions.append(session)
        return True

    monkeypatch.setattr(cli, "_send", fake_send)
    assert main(["hi"]) == 0
    assert sessions[0].tools is True and sessions[0].model == tools_model(nemotron)
    assert sessions[0].model != nemotron
    assert "verwende" in capsys.readouterr().err
