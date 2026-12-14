from __future__ import annotations

import shutil
import tempfile

import pytest

from kiros.i18n import set_language


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Never touch the real config or state directories; default language."""
    monkeypatch.setenv("KIROS_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("KIROS_WORKSPACE_FILE", str(tmp_path / "workspace" / "kiros-workspace.json"))
    # A short socket directory: macOS caps AF_UNIX paths at 104 bytes.
    runtime = tempfile.mkdtemp(prefix="kiros-rt-")
    monkeypatch.setenv("KIROS_RUNTIME_DIR", runtime)
    # An inherited sender belongs to the invoking CLI, never to a test's fake peer.
    monkeypatch.delenv("KIRABRIDGE_SESSION_FILE", raising=False)
    # Never reach the real KiraBridge service from a test.
    monkeypatch.setenv("KIRABRIDGE_CONFIG", str(tmp_path / "no-bridge" / "config.toml"))
    set_language("de")
    yield
    set_language("de")
    shutil.rmtree(runtime, ignore_errors=True)
