"""Fake clipboard, keychain, Secret Service and Bridge. Never touch OS providers."""

import ctypes
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kiros import accounts, cli, coordinator, launcher

TOKEN = b"sk-or-v1-" + b"synthetic-only" * 3
REF = "kiros:openrouter:work"
VAULT = "4allpass:" + "ab" * 32
ADD = ["account", "add", "--provider", "openrouter", "--account", "work", "--source", "clipboard"]


@pytest.fixture(autouse=True)
def no_os(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unmocked system access")

    monkeypatch.setattr(accounts.subprocess, "run", forbidden)
    monkeypatch.setattr(accounts.ctypes, "CDLL", forbidden)


@pytest.mark.parametrize(
    "display,tool", [("WAYLAND_DISPLAY", "/usr/bin/wl-paste"), ("DISPLAY", "/usr/bin/xclip")]
)
def test_linux_clipboard_stdio_and_private_metadata(monkeypatch, capsys, display, tool):
    monkeypatch.setattr(accounts, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv(display, "test")
    actions = []

    def invoke(cmd, **options):
        assert TOKEN.decode() not in str(cmd)
        assert options["stderr"] == subprocess.DEVNULL
        if cmd[0] == tool:
            actions.append("paste")
            value = TOKEN + b"\n"
        else:
            assert cmd[0] == "/usr/bin/secret-tool"
            actions.append(cmd[1])
            if cmd[1] == "store":
                assert options["input"] == TOKEN
            value = TOKEN if cmd[1] == "lookup" and options["stdout"] == subprocess.PIPE else None
        return SimpleNamespace(returncode=0, stdout=value)

    monkeypatch.setattr(accounts.subprocess, "run", invoke)
    assert launcher.main(ADD) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt == dict(
        provider="openrouter", account="work", source="clipboard", credential_ref=REF, status="ok"
    )
    assert accounts.local_available(REF)
    assert accounts.resolve_local(REF) == TOKEN.decode()
    assert accounts.resolve_local(REF + ".other") is None
    assert accounts.resolve_local(VAULT) is None
    assert launcher.main(ADD) == 2
    assert actions == ["paste", "store", "lookup", "lookup"]
    path = accounts._path()
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    assert all(TOKEN not in f.read_bytes() for f in path.parent.iterdir())
    assert cli.main(["account", "list"]) == 0
    assert cli.main(["account", "status", "--account", "work"]) == 0
    out = capsys.readouterr()
    assert TOKEN.decode() not in str(out) and "slot" not in out.out


def test_mac_keychain_buffer_and_no_secret_argv(monkeypatch):
    monkeypatch.setattr(accounts, "sys", SimpleNamespace(platform="darwin"))
    run = Mock(return_value=SimpleNamespace(returncode=0, stdout=TOKEN))
    monkeypatch.setattr(accounts.subprocess, "run", run)
    security = Mock()
    security.SecKeychainAddGenericPassword.return_value = 0
    buf = ctypes.create_string_buffer(TOKEN)

    def find(*args):
        args[-3]._obj.value = len(TOKEN)
        args[-2]._obj.value = ctypes.addressof(buf)
        return 0

    security.SecKeychainFindGenericPassword.side_effect = find
    monkeypatch.setattr(accounts.ctypes, "CDLL", lambda _: security)
    assert launcher.main(ADD) == 0
    assert security.SecKeychainAddGenericPassword.call_args.args[-3:] == (len(TOKEN), TOKEN, None)
    assert accounts.local_available(REF)
    assert accounts.resolve_local(REF) == TOKEN.decode()
    security.SecKeychainItemFreeContent.assert_called_once()
    assert run.call_args_list[0].args[0] == ["/usr/bin/pbpaste"]
    assert TOKEN.decode() not in str(run.call_args_list)


def test_select_existing_vault_reference_only(capsys):
    assert launcher.main([*ADD[:-1], "4allpass", "--reference", VAULT]) == 0
    assert json.loads(capsys.readouterr().out)["credential_ref"] == VAULT
    assert accounts.account_reference("openrouter", "work") == VAULT
    assert not accounts.matches("openrouter", "work", REF)
    assert accounts.resolve_local(REF) is None
    assert launcher.main(ADD) == 2
    assert accounts.account_reference("openrouter", "work") == VAULT
    assert launcher.main(["account", "status", "--account", "work"]) == 0


@pytest.mark.parametrize(
    "args",
    [
        [*ADD, "--reference", VAULT],
        [*ADD[:-1], "4allpass", "--reference", "4allpass:openrouter"],
        [*ADD[:-1], "4allpass", "--reference", TOKEN.decode()],
        [*ADD, "--key", TOKEN.decode()],
        [*ADD, "--account", "../other"],
        [*ADD, "--account", TOKEN.decode()],
        [*ADD, "--provider", "groq"],
    ],
)
def test_invalid_arguments_never_touch_clipboard_or_echo_value(args, capsys):
    assert launcher.main(args) == 2
    out = capsys.readouterr()
    assert TOKEN.decode() not in str(out)
    assert not accounts._path().exists()


@pytest.mark.parametrize("value", [b"", b"ordinary text", TOKEN + b"\n" + TOKEN, b"x" * 6000])
def test_bad_clipboard_never_provisions(monkeypatch, capsys, value):
    monkeypatch.setattr(accounts, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(accounts, "_command", lambda *a, **kw: value)
    assert launcher.main(ADD) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "invalid_openrouter_key"
    assert not accounts._path().exists()


def test_backend_unavailable_keeps_existing_entries(monkeypatch, capsys):
    accounts.add("openrouter", "existing", "4allpass", VAULT)
    before = accounts._path().read_bytes()
    monkeypatch.setattr(accounts, "_clipboard", lambda: TOKEN)
    monkeypatch.setattr(accounts, "_item", Mock(side_effect=RuntimeError(TOKEN.decode())))
    assert launcher.main(ADD) == 2
    assert accounts._path().read_bytes() == before
    assert TOKEN.decode() not in str(capsys.readouterr())
    assert accounts.resolve_local(REF) is None


def test_unsafe_metadata_denies_lookup_and_overwrite():
    accounts.add("openrouter", "existing", "4allpass", VAULT)
    path = accounts._path()
    path.chmod(0o644)
    assert accounts.account_reference("openrouter", "existing") is None
    assert launcher.main(ADD) == 2
    path.unlink()
    path.symlink_to(path.parent / "nonexistent")
    assert launcher.main(ADD) == 2
    assert path.is_symlink()


def test_selected_api_alias_reaches_only_authorized_engine(monkeypatch, capsys):
    monkeypatch.setattr(accounts, "_clipboard", lambda: TOKEN)
    monkeypatch.setattr(accounts, "_item", lambda *a: True)
    assert launcher.main(ADD) == 0
    selected = []
    model = "particle-ai/particle-1:free"
    profile = SimpleNamespace(
        openrouter_credential_routes={
            model: SimpleNamespace(sources=[SimpleNamespace(reference=REF)])
        }
    )
    config = SimpleNamespace(agents={"approved": profile}, principals={})

    async def inventory(tool, args, **opts):
        assert tool == "agent_inventory"
        return {
            "agents": [
                {
                    "id": "approved",
                    "kind": "openrouter_api",
                    "configured_model": model,
                    "selectable_models": [{"id": model, "paid": False}],
                    "visible_handoff": {"permission": {"authorized": True}},
                }
            ]
        }

    async def ask(agent, prompt, **opts):
        selected.append((agent, prompt, opts["model"]))
        return {"id": "task", "state": "completed", "result": {"text": "ok"}}

    monkeypatch.setattr(coordinator, "load_bridge_config", lambda _: config)
    monkeypatch.setattr(coordinator, "call", inventory)
    monkeypatch.setattr(coordinator, "ask", ask)
    assert launcher.main(["--api", "approved", "--model", model, "test"]) == 0
    assert launcher.main(["--api", "other", "test"]) != 0
    assert selected == [("approved", "test", model)]
    assert TOKEN.decode() not in str(capsys.readouterr())


def test_vault_named_selection_uses_existing_proof(monkeypatch, capsys):
    monkeypatch.setattr(accounts, "_choices", lambda: {"confirmed": VAULT})
    assert launcher.main(["account", "choices"]) == 0
    assert json.loads(capsys.readouterr().out)["accounts"] == ["confirmed"]
    args = ["account", "add", "--source", "4allpass", "--account"]
    assert launcher.main([*args, "absent"]) == 2
    assert not accounts._path().exists()
    assert launcher.main([*args, "confirmed"]) == 0
    assert accounts.account_reference("openrouter", "confirmed") == VAULT
