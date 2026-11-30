from __future__ import annotations

import pytest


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
