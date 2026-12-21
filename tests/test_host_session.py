"""Owned CLI sessions: one process and identity across layout, team and detach."""

from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from kirabridge.bridge_core.models import BridgeError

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


@pytest.fixture(autouse=True)
def linux_host_commands(monkeypatch):
    # Exercise Linux supervisor behavior on macOS without changing sys.platform.
    monkeypatch.setattr(host_commands, "platform", "linux")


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
        assert session.record()["cwd"] == str(tmp_path.resolve())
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
    bounded = host_session.client_request(
        session_id, {"action": "status"}, max_response_bytes=8192, timeout=1
    )
    assert bounded["cwd"] == status["cwd"]
    assert host_session.read_registry(private=True)[0]["id"] == session_id
    if sys.platform == "linux":
        with open(f"/proc/{status['pid']}/stat") as proc:
            parent = int(proc.read().rsplit(")", 1)[1].split()[1])
        assert (
            host_session.client_request(session_id, {"action": "status"}, owner_pid=parent)["pid"]
            == status["pid"]
        )
        with pytest.raises(KirosError):
            host_session.client_request(session_id, {"action": "status"}, owner_pid=os.getpid())
    with pytest.raises(KirosError):
        host_session.client_request(
            session_id, {"action": "status"}, max_response_bytes=1, timeout=1
        )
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


def test_register_external_and_unregister_share_one_identity():
    record = host_session.register_external(
        {"id": "codex#9", "cli": "codex", "team_id": "t", "member_id": "m", "owner": "swift"}
    )
    assert record["owner"] == "swift" and record["bridge_session"] == "codex#9"
    assert record["pid"] is None
    # A repeat call refreshes in place, never a second record.
    host_session.register_external(
        {
            "id": "codex#9",
            "cli": "codex",
            "team_id": "t",
            "member_id": "m",
            "owner": "swift",
            "pid": 4242,
        }
    )
    rows = [r for r in host_session.read_registry() if r["id"] == "codex#9"]
    assert len(rows) == 1 and rows[0]["pid"] == 4242
    assert host_session.unregister("codex#9") is True
    assert host_session.unregister("codex#9") is False


def test_register_rejects_unknown_owner():
    with pytest.raises(KirosError) as exc:
        host_session.register_external({"id": "codex#1", "owner": "other"})
    assert exc.value.key == "host.owner"


def test_find_active_adopts_swift_session_and_skips_dead_python():
    host_session.register_external(
        {"id": "codex#1", "cli": "codex", "team_id": "t", "member_id": "m", "owner": "swift"}
    )
    found = host_session.find_active(host_session.read_registry(), "t", "m")
    assert found["id"] == "codex#1" and found["owner"] == "swift"
    # A python session whose process is gone is not active.
    host_session.register_external(
        {
            "id": "claude#1",
            "cli": "claude",
            "team_id": "t2",
            "member_id": "m2",
            "owner": "python",
            "pid": 999999,
        }
    )
    assert host_session.find_active(host_session.read_registry(), "t2", "m2") is None


def test_reconcile_leaves_ownerless_pid_sessions_alone():
    host_session.register_external(
        {"id": "codex#1", "cli": "codex", "team_id": "t", "member_id": "m", "owner": "swift"}
    )
    rows = host_session.reconcile()
    assert next(r for r in rows if r["id"] == "codex#1")["state"] == "running"


def test_cli_start_adopts_registered_swift_session_without_spawning(capsys):
    assert host_commands.run(["team", "create", "Alpha"]) == 0
    team_id = capsys.readouterr().out.strip()
    assert host_commands.run(["member", "add", team_id, "--cli", "codex"]) == 0
    member_id = capsys.readouterr().out.strip()
    assert (
        host_commands.run(
            [
                "session",
                "register",
                "--id",
                "codex#5",
                "--cli",
                "codex",
                "--team",
                team_id,
                "--member",
                member_id,
                "--owner",
                "swift",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert host_commands.run(["session", "start", team_id, "codex"]) == 0
    adopted = json_loads(capsys.readouterr().out)
    assert adopted["id"] == "codex#5" and adopted["owner"] == "swift"
    # No supervisor socket was created: the native holder keeps the PTY.
    assert not host_session.socket_path("codex#5").exists()
    assert host_commands.run(["session", "unregister", "codex#5"]) == 0
    assert json_loads(capsys.readouterr().out)["unregistered"] is True


def test_cli_start_uses_gateway_identity_as_canonical_id(fake_cli, tmp_path, capsys, monkeypatch):
    assert host_commands.run(["team", "create", "Alpha"]) == 0
    team_id = capsys.readouterr().out.strip()
    assert host_commands.run(["member", "add", team_id, "--cli", "codex"]) == 0
    capsys.readouterr()

    def fake_prepare(team, member, workdir):
        host_session.register_external(
            {
                "id": "codex#7",
                "cli": "codex",
                "team_id": team["id"],
                "member_id": member["id"],
                "owner": "python",
                "bridge_session": "codex#7",
            }
        )
        return fake_cli.split(), str(tmp_path), dict(os.environ), "codex#7"

    monkeypatch.setattr(host_commands, "_prepare", fake_prepare)
    try:
        assert host_commands.run(["session", "start", team_id, "codex"]) == 0
        status = json_loads(capsys.readouterr().out)
        assert status["id"] == "codex#7"
        assert status["owner"] == "python" and status["bridge_session"] == "codex#7"
        assert status["pid"]
    finally:
        host_commands.run(["session", "stop", "codex#7"])
        capsys.readouterr()


def test_exclusive_registration_returns_one_winner_with_uuid_spellings():
    team = "B5B8E78A-2C9B-4ED3-AEBD-F0E5C6E67C84"
    member = "0132CF6E-27E1-4676-98EE-E14C5B0CA098"
    bridge = Barrier(2)

    def claim(record):
        bridge.wait(timeout=5)
        return host_session.claim_external(record)

    native = {
        "id": "codex#7",
        "owner": "swift",
        "team_id": team.lower(),
        "member_id": member.lower(),
    }
    portable = {"id": "codex#8", "owner": "python", "team_id": team, "member_id": member}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(claim, native | {"state": "starting"})
        second = pool.submit(claim, portable | {"state": "starting"})
        winner = first.result(timeout=5)
        assert second.result(timeout=5) == winner
    assert host_session.read_registry() == [winner]
    assert host_session.find_active([winner], team, member) == winner


def test_legacy_non_uuid_ids_are_not_casefolded():
    row = {"id": "codex#1", "owner": "swift", "team_id": "Team-One", "member_id": "Member-One"}
    record = host_session.register_external(row, exclusive=True)
    assert host_session.find_active([record], "Team-One", "Member-One") == record
    assert host_session.find_active([record], "team-one", "Member-One") is None
    assert host_session.find_active([record], "Team-One", "member-one") is None


def test_cli_lists_and_adopts_gateway_native_uuid_spellings(capsys, monkeypatch):
    assert host_commands.run(["team", "create", "Alpha"]) == 0
    team = capsys.readouterr().out.strip()
    assert host_commands.run(["member", "add", team, "--cli", "codex"]) == 0
    member = capsys.readouterr().out.strip()
    record = host_session.claim_external(
        {"id": "codex#5", "owner": "swift", "team_id": team.lower(), "member_id": member.lower()}
    )
    before = host.workspace_path().read_bytes()
    monkeypatch.setattr(host_commands, "_prepare", lambda *_: pytest.fail("must adopt"))
    assert host_commands.run(["session", "list", team.lower(), "--json"]) == 0
    assert json_loads(capsys.readouterr().out) == [record]
    assert host_commands.run(["session", "start", team.lower(), member.lower()]) == 0
    assert json_loads(capsys.readouterr().out) == record
    assert host.workspace_path().read_bytes() == before


@pytest.mark.parametrize("winner", ["running", "starting", None])
def test_gateway_start_conflict_rechecks_the_registry(capsys, monkeypatch, winner):
    assert host_commands.run(["team", "create", "Alpha"]) == 0
    team = capsys.readouterr().out.strip()
    assert host_commands.run(["member", "add", team, "--cli", "codex"]) == 0
    member = capsys.readouterr().out.strip()

    def conflicting_prepare(*args):
        if winner:
            host_session.claim_external(
                {
                    "id": "codex#9",
                    "owner": "swift",
                    "team_id": team.lower(),
                    "member_id": member.lower(),
                    "state": winner,
                }
            )
        raise BridgeError("session_already_running", "Synthetic gateway conflict")

    monkeypatch.setattr(host_commands, "_prepare", conflicting_prepare)
    monkeypatch.setattr(
        host_commands, "_spawn_supervisor", lambda *_: pytest.fail("must not spawn")
    )
    result = host_commands.run(["session", "start", team, member])
    output = capsys.readouterr()
    if winner == "running":
        assert result == 0
        assert json_loads(output.out) == host_session.read_registry()[0]
        assert json_loads(output.out)["state"] == "running"
    else:
        assert result == 2 and "konnte nicht bestätigt" in output.err
        assert [r["state"] for r in host_session.read_registry()] == ([winner] if winner else [])


def test_explicit_command_checks_for_winner_again_under_lock(capsys, monkeypatch):
    assert host_commands.run(["team", "create", "Alpha"]) == 0
    team = capsys.readouterr().out.strip()
    assert host_commands.run(["member", "add", team, "--cli", "codex"]) == 0
    member = capsys.readouterr().out.strip()
    real_read = host_session.read_registry
    injected = False

    def read_at_race(env=None):
        nonlocal injected
        snapshot = real_read(env)
        if not injected:
            injected = True
            host_session.claim_external(
                {"id": "codex#9", "owner": "swift", "team_id": team, "member_id": member}
            )
        return snapshot

    monkeypatch.setattr(host_session, "read_registry", read_at_race)
    monkeypatch.setattr(
        host_commands, "_spawn_supervisor", lambda *_: pytest.fail("must not spawn")
    )
    assert host_commands.run(["session", "start", team, member, "--command", "unused"]) == 0
    assert json_loads(capsys.readouterr().out)["id"] == "codex#9"
    assert [row["id"] for row in real_read()] == ["codex#9"]


@pytest.mark.parametrize("arguments", [[], ["--command", "unused"]])
def test_macos_start_requires_visible_workspace(capsys, monkeypatch, arguments):
    monkeypatch.setattr(host_commands, "platform", "darwin")
    assert host_commands.run(["team", "create", "Mac"]) == 0
    team = capsys.readouterr().out.strip()
    assert host_commands.run(["member", "add", team, "--cli", "codex"]) == 0
    member = capsys.readouterr().out.strip()
    monkeypatch.setattr(host_commands, "_launch", lambda *_: pytest.fail("must not launch"))
    assert host_commands.run(["session", "start", team, member, *arguments]) == 2
    assert "sichtbaren KirOS-Terminal" in capsys.readouterr().err
    assert host_session.read_registry() == []


def test_opencode_profile_round_trips_without_launching(capsys):
    assert host_commands.run(["team", "create", "Team"]) == 0
    team_id = capsys.readouterr().out.strip()
    assert host_commands.run(["member", "add", team_id, "--cli", "opencode"]) == 0
    member_id = capsys.readouterr().out.strip()
    team = next(team for team in host.load()["teams"] if team["id"] == team_id)
    assert [member["id"] for member in team["members"]] == [member_id]
    assert team["members"][0]["cli"] == "opencode"
    assert host_session.read_registry() == []


@pytest.mark.parametrize("size", [1, 100])
def test_log_tail_reads_only_requested_bytes(tmp_path, size):
    log = tmp_path / "terminal"
    with log.open("wb") as stream:
        stream.seek(size * 1024 * 1024 - 4096)
        stream.write(b"x" * 4096)
    assert host_session._log_tail(log, 4096) == b"x" * 4096
    assert host_session._log_tail(log, 0) == b""
    assert host_session._log_tail(log, -1) == b""
    log.write_bytes(b"short")
    assert host_session._log_tail(log, 4096) == b"short"
    log.unlink()
    with pytest.raises(OSError):
        host_session._log_tail(log, 4096)


def test_log_failure_is_visible(monkeypatch, capsys):
    from types import SimpleNamespace

    monkeypatch.setattr(
        host_session, "client_request", lambda *_: {"error": "host.log_read_failed"}
    )
    args = SimpleNamespace(action="read", session="test", tail=4096)
    assert host_commands._session(args) == 2
    result = capsys.readouterr()
    assert not result.out
    assert "host.log_read_failed" in result.err


def test_log_tail_reads_exact_range_and_reports_short_read():
    import io
    from unittest.mock import Mock

    stream = io.BytesIO(b"x" * 8192)
    record = Mock()
    record.open.return_value = stream
    stream.read = Mock(wraps=stream.read)
    assert host_session._log_tail(record, 4096) == b"x" * 4096
    stream.read.assert_called_once_with(4096)
    record.open.assert_called_once_with("rb", buffering=0)
    short = io.BytesIO(b"data")
    record.open.return_value = short
    short.read = Mock(return_value=b"d")
    with pytest.raises(OSError):
        host_session._log_tail(record, 4)
