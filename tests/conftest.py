from __future__ import annotations

import pytest

from kiros.i18n import set_language


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Never touch the real config or state directories; default language."""
    monkeypatch.setenv("KIROS_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    set_language("de")
    yield
    set_language("de")


@pytest.fixture(autouse=True)
def isolated_key_sources(monkeypatch):
    """Tests never read the real Keychain, OpenCode file, broker or CI key."""
    for name in (
        "FOURALLPASS_BROKER_TOKEN",
        "FOURALLPASS_BROKER_URL",
        "KIROS_ALLOW_ENV_KEY",
        "OPENROUTER_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)

    def missing():
        raise RuntimeError("no synthetic keychain item")

    monkeypatch.setattr("kiros.keys.keychain_credential", missing)
    monkeypatch.setattr("kiros.keys.keychain_status", lambda: False)
    monkeypatch.setattr("kiros.keys.opencode_credential", lambda: None)
