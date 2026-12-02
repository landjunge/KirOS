"""Owned CLI sessions: one process and identity across layout, team and detach."""

from __future__ import annotations

import sys
import time

import pytest

from kiros import host, host_commands, host_session
from kiros.errors import KirosError

FAKE_CLI = (
    "import sys\n"
    "print('FAKE-CLI-READY', flush=True)\n"
    "for line in sys.stdin:\n"
    "    line = line.strip()\n"
    "    if line == 'bye':\n"
    "        break\n"
    "    print('echo:' + line, flush=True)\n"
)


@pytest.fixture
def fake_cli(tmp_path):
    script = tmp_path / "fake_cli.py"
    script.write_text(FAKE_CLI)
    return f"{sys.executable} {script}"


def read_until(read, marker, timeout=5.0):
    deadline = time.monotonic() + timeout
    collected = ""
    while time.monotonic() < deadline:
        collected += read()
        if marker in collected:
            return collected
        time.sleep(0.05)
    raise AssertionError(f"marker {marker!r} not seen; got {collected!r}")


def test_session_host_start_read_write_and_identity(fake_cli, tmp_path):
    workspace_host = host_session.SessionHost()
    try:
        session = workspace_host.start(
            fake_cli.split(), cli="codex", team_id="team-a", member_id="m1", cwd=str(tmp_path)
        )
        assert session.id == "codex#1" and session.running
        pid, generation = session.pid, session.generation
        read_until(lambda: session.read(0.1).decode("utf-8", "replace"), "FAKE-CLI-READY")
        session.write(b"hello\n")
        read_until(lambda: session.read(0.1).decode("utf-8", "replace"), "echo:hello")
        session.resize(40, 100)
        assert session.pid == pid and session.generation == generation
        assert session.poll() is True
    finally:
        workspace_host.close()
    assert session.running is False


def test_identity_survives_layout_team_maximize_and_detach(fake_cli, tmp_path):
    with host.edit() as workspace:
        team = host.create_team(workspace, "Alpha")
        host.add_member(team, "codex")
        team_id = team["id"]
    workspace_host = host_session.SessionHost()
    try:
        session = workspace_host.start(
            fake_cli.split(), cli="codex", team_id=team_id, member_id="m1", cwd=str(tmp_path)
        )
        pid, generation = session.pid, session.generation
        read_until(lambda: session.read(0.1).decode("utf-8", "replace"), "FAKE-CLI-READY")

        # Layout and team presentation changes never touch the running child.
        with host.edit() as workspace:
            team = host.find_team(workspace, team_id)
            host.add_member(team, "claude")
            host.set_mode(team, "grid")
            pane = team["layout"]["panes"][0]["id"]
            host.maximize(team, pane)
            other = host.create_team(workspace, "Beta")
            workspace["selectedTeamID"] = other["id"]
        assert session.pid == pid and session.generation == generation
        assert session.poll() is True

        # Detach to its own window and re-attach: same process, no second start.
        workspace_host.detach(session.id)
        assert session.detached is True and session.pid == pid
        workspace_host.attach(session.id)
        assert session.detached is False and session.pid == pid
        assert session.generation == generation
        session.write(b"still-here\n")
        read_until(lambda: session.read(0.1).decode("utf-8", "replace"), "echo:still-here")
    finally:
        workspace_host.close()


def test_next_session_id_never_reuses(fake_cli, tmp_path):
    workspace_host = host_session.SessionHost()
    try:
        first = workspace_host.start(
            fake_cli.split(), cli="claude", team_id="t", member_id="m", cwd=str(tmp_path)
        )
        second = workspace_host.start(
            fake_cli.split(), cli="claude", team_id="t", member_id="m", cwd=str(tmp_path)
        )
        assert first.id == "claude#1" and second.id == "claude#2"
        assert first.pid != second.pid
    finally:
        workspace_host.close()


def test_registry_reconcile_marks_dead_process():
    records = [{"id": "codex#1", "state": "running", "pid": 999999, "generation": "g"}]
    host_session.write_registry(records)
    result = host_session.reconcile()
    assert result[0]["state"] == "ended"


def test_cli_supervisor_start_read_write_detach_stop(fake_cli, tmp_path, capsys):
    assert host_commands.run(["team", "create", "Alpha"]) == 0
    team_id = capsys.readouterr().out.strip()
    assert host_commands.run(["member", "add", team_id, "--cli", "codex"]) == 0
    capsys.readouterr()
    assert host_commands.run(["session", "start", team_id, "codex", "--command", fake_cli]) == 0
    status = json_loads(capsys.readouterr().out)
    session_id = status["id"]
    assert status["state"] == "running" and status["pid"]
    pid, generation = status["pid"], status["generation"]

    def read_output():
        assert host_commands.run(["session", "read", session_id]) == 0
        return capsys.readouterr().out

    read_until(read_output, "FAKE-CLI-READY")
    assert host_commands.run(["session", "write", session_id, "hello\n"]) == 0
    capsys.readouterr()
    read_until(read_output, "echo:hello")

    # Detach keeps the very same process; a layout edit does not restart it.
    assert host_commands.run(["session", "detach", session_id]) == 0
    detached = json_loads(capsys.readouterr().out)
    assert detached["detached"] is True and detached["pid"] == pid
    with host.edit() as workspace:
        host.set_mode(host.find_team(workspace, team_id), "grid")
    assert host_commands.run(["session", "status", session_id]) == 0
    after = json_loads(capsys.readouterr().out)
    assert after["pid"] == pid and after["generation"] == generation
    assert after["state"] == "running"
    assert host_commands.run(["session", "attach", session_id]) == 0
    assert json_loads(capsys.readouterr().out)["detached"] is False

    assert host_commands.run(["session", "stop", session_id]) == 0
    capsys.readouterr()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        records = host_session.reconcile()
        row = next(r for r in records if r["id"] == session_id)
        if row["state"] == "ended":
            break
        time.sleep(0.1)
    assert row["state"] == "ended"


def test_cli_session_offline_exits_two(capsys):
    assert host_commands.run(["session", "status", "codex#42"]) == 2
    assert "codex#42" in capsys.readouterr().err


def json_loads(text):
    import json

    return json.loads(text)


def test_write_to_ended_session_raises(fake_cli, tmp_path):
    workspace_host = host_session.SessionHost()
    session = workspace_host.start(
        [sys.executable, "-c", "pass"], cli="kiros", team_id="t", member_id="m", cwd=str(tmp_path)
    )
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and session.poll():
        time.sleep(0.05)
    with pytest.raises(KirosError) as exc:
        session.write(b"x")
    assert exc.value.key == "host.session_ended"
    workspace_host.close()
