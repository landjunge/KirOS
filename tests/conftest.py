from __future__ import annotations

import pytest

from kiros.i18n import set_language


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Never touch the real config or state directories; default language."""
    monkeypatch.setenv("KIROS_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    # Never reach the real KiraBridge service from a test.
    monkeypatch.setenv("KIRABRIDGE_CONFIG", str(tmp_path / "no-bridge" / "config.toml"))
    set_language("de")
    yield
    set_language("de")
