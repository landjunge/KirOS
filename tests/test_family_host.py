import json
from types import SimpleNamespace

import pytest

from kiros import host_session as host
from kiros.errors import KirosError


def test_separate_teams_and_reopen(tmp_path):
    env = {"XDG_STATE_HOME": str(tmp_path)}
    sessions = []
    for team in ("alpha", "beta", "alpha", "beta"):
        with host._registry_lock(env):
            rows = host.read_registry(env)
            sid = host.next_session_id(rows, team, "codex", env)
            sessions.append(sid)
            rows.append({"id": sid, "team_id": team})
            host.write_registry(rows, env)
    assert len({host.socket_path(s, env) for s in sessions}) == 4
    assert len({host.log_path(s, env) for s in sessions}) == 4
    assert len(host.read_registry(env)) == 4
    host.unregister(sessions[-1], env)
    with host._registry_lock(env):
        assert host.next_session_id(host.read_registry(env), "beta", "codex", env) not in sessions


@pytest.mark.parametrize("data", [{}, [None], [{}], [{"id": "a#1"}, {"id": "a-1"}]])
def test_broken_registry_preserved(tmp_path, data):
    env = {"XDG_STATE_HOME": str(tmp_path)}
    path = host.registry_path(env)
    path.parent.mkdir()
    original = json.dumps(data)
    path.write_text(original)
    with pytest.raises(KirosError):
        host.read_registry(env)
    assert path.read_text() == original


def test_unknown_exit_is_not_success(monkeypatch):
    def reaped(*a):
        raise ChildProcessError

    monkeypatch.setattr(host.os, "waitpid", reaped)
    child = SimpleNamespace(ended=None, pid=123, returncode=None)
    assert host.HostSession.poll(child) is False
    assert child.ended and child.returncode is None


def test_owner_change_blocks_existing_handle(tmp_path):
    env = {"XDG_STATE_HOME": str(tmp_path)}
    registry = host.SessionHost(env)
    row = dict(
        id="demo#1", cli="demo", team_id="a", member_id="m", generation="g", owner="python", pid=1
    )
    row["state"] = "running"
    registry.sessions[row["id"]] = SimpleNamespace(**row)
    host.write_registry([row], env)
    assert registry.get(row["id"]).team_id == "a"
    for field in ("state", "team_id", "member_id", "generation", "owner", "cli", "pid"):
        host.write_registry([{**row, field: "other"}], env)
        with pytest.raises(KirosError):
            registry.get(row["id"])


def test_unknown_owner_cannot_write_after_reassignment(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    row = dict(
        id="demo#1",
        cli="demo",
        team_id="a",
        member_id="m",
        generation="g",
        owner="python",
        pid=1,
        state="running",
    )
    host.write_registry([{**row, "team_id": "b"}])
    session = SimpleNamespace(**row, write=lambda _: pytest.fail("unexpected write"))
    assert (
        host._serve_request(session, {"action": "write", "text": "ignored"}, tmp_path)["error"]
        == "host.session_conflict"
    )


def test_failed_registry_publish_releases_synthetic_child(monkeypatch, tmp_path):
    released = []
    session = SimpleNamespace(
        record=lambda: {"id": "test#1"}, terminate=lambda: released.append(True)
    )
    monkeypatch.setattr(host.HostSession, "start", lambda *a, **kw: session)
    monkeypatch.setattr(host, "write_registry", lambda *a: (_ for _ in ()).throw(OSError("test")))
    if hasattr(host, "host_origin"):
        monkeypatch.setattr(host.host_origin, "workspace_snapshot", lambda *a: {})
    with pytest.raises(OSError):
        host.SessionHost({"XDG_STATE_HOME": str(tmp_path)}).start(
            ["test"], cli="test", team_id="a", member_id="m", cwd=tmp_path
        )
    assert released == [True]
