"""No daemon, child, PTY or user input. Exercise the gateway callback and launch fence."""

import re
import sys
from types import SimpleNamespace

import pytest
from kirabridge import kiros_api
from kirabridge.bridge_core.models import BridgeError

from kiros import host_commands as commands
from kiros import host_session as sessions


@pytest.fixture
def launch(monkeypatch, capsys, tmp_path):
    # This fixture exercises the Linux supervisor, bypassed by the visible Mac host.
    monkeypatch.setattr(commands, "platform", "linux")
    commands.run(["team", "create", "Test"])
    team = capsys.readouterr().out.strip()
    commands.run(["member", "add", team, "--cli", "codex"])
    member = capsys.readouterr().out.strip()
    row = dict(
        id="codex#7",
        cli="codex",
        team_id=team.lower(),
        member_id=member.lower(),
        owner="python",
        state="running",
        bridge_session="codex#7",
    )
    case = SimpleNamespace(
        row=row,
        calls=[],
        stage="registered",
        end=True,
        start=lambda: commands.run(["session", "start", team, member]),
    )

    host_config = SimpleNamespace(data_dir=tmp_path)

    async def daemon(tool, arguments, config):
        assert config is host_config
        case.calls.append((tool, arguments))
        if tool == "session_issue":
            if case.stage == "issuing":
                raise TimeoutError
            return {
                "session": row["id"],
                "principal": "codex",
                "file": "invalid" if case.stage == "invalid" else "test-file",
            }
        assert tool == "session_end" and arguments == {"session_id": row["id"]}
        if case.end == "timeout":
            raise TimeoutError
        return {"session": row["id"], "ended": case.end}

    async def prepare(cli, model, workspace, bundled, config, *, call, **kwargs):
        await call("session_issue", {"principal_name": cli}, config)
        if case.stage == "issued":
            raise TimeoutError
        reserved = sessions.claim_external(row)
        assert reserved["state"] == "starting"
        if case.stage == "registered":
            raise TimeoutError
        if case.stage == "bridge_error":
            raise BridgeError("identity_unavailable", "synthetic")
        return {
            "session": row["id"],
            "directory": str(tmp_path),
            "executable": "never-execute",
            "arguments": [],
        }

    monkeypatch.setitem(
        sys.modules, "kirabridge.kiros_workspace", SimpleNamespace(daemon=daemon, prepare=prepare)
    )
    monkeypatch.setitem(
        sys.modules,
        "kirabridge.session_identity",
        SimpleNamespace(
            SESSION_ID=re.compile(r"codex#[1-9][0-9]*"), credential_path=lambda *_: "test-file"
        ),
    )
    monkeypatch.setattr(kiros_api, "load_bridge_config", lambda: host_config)
    monkeypatch.setattr(commands, "_spawn_supervisor", lambda *_: pytest.fail("unexpected spawn"))
    monkeypatch.setattr(
        sessions.HostSession, "start", lambda *a, **k: pytest.fail("unexpected fork")
    )
    monkeypatch.setattr(commands, "SUPERVISOR_START_TIMEOUT", 0)
    return case


@pytest.mark.parametrize("stage", ["issued", "registered", "bridge_error"])
def test_failed_preparation_releases_only_confirmed_identity(launch, stage):
    launch.stage = stage
    assert launch.start() == 2
    assert sessions.launch_attempt.get() is None
    assert [name for name, _ in launch.calls] == ["session_issue", "session_end"]
    (row,) = sessions.read_registry()
    assert row["state"] == "ended" and row["pid"] is None
    assert sessions.find_active([row], row["team_id"], row["member_id"]) is None


@pytest.mark.parametrize("end", [False, "timeout", 1])
def test_unconfirmed_end_blocks_retry(launch, end):
    launch.end = end
    assert launch.start() == launch.start() == 2
    assert sessions.reconcile()[0]["state"] == "unconfirmed"
    assert len(launch.calls) == 2


@pytest.mark.parametrize("stage", ["issuing", "invalid"])
def test_missing_registration_blocks_reissue(launch, stage):
    launch.stage = stage
    assert launch.start() == launch.start() == 2
    assert sessions.read_registry()[0]["state"] == "unconfirmed"
    assert len(launch.calls) == 1


def test_late_supervisor_cannot_start_after_cancel_or_replace_retry(launch, monkeypatch):
    launch.stage = "spawn"
    specs = []
    monkeypatch.setattr(commands, "_spawn_supervisor", lambda *spec: specs.append(spec))
    assert launch.start() == 2
    assert sessions.supervisor_main(*specs[0]) == 2
    assert sessions.read_registry()[0]["state"] == "ended"

    def retry(*spec):
        assert sessions.supervisor_main(*specs[0]) == 2
        assert not sessions.transition_reservation(specs[0][0], "starting", "ended")
        assert sessions.transition_reservation(spec[0], "starting", "launching")

    monkeypatch.setattr(commands, "_spawn_supervisor", retry)
    assert launch.start() == 2
    assert sessions.read_registry()[0]["state"] == "launching"
    assert launch.start() == 2
    assert [name for name, _ in launch.calls] == ["session_issue", "session_end", "session_issue"]


def test_timeout_never_cancels_concurrent_generation(launch, monkeypatch):
    launch.stage = "spawn"

    def replace(record, *_):
        sessions.write_registry([{**record, "state": "running", "generation": "new", "pid": 42}])

    monkeypatch.setattr(commands, "_spawn_supervisor", replace)
    assert launch.start() == 2
    assert sessions.read_registry()[0]["generation"] == "new"
    assert len(launch.calls) == 1


@pytest.mark.parametrize("state", ["starting", "running", "launching", "unconfirmed"])
def test_legacy_pidless_python_is_never_adopted(launch, state):
    sessions.write_registry([{**launch.row, "state": state, "started": 1}])
    assert launch.start() == 2
    assert sessions.reconcile()[0]["state"] == state
    assert not launch.calls


def test_running_python_requires_matching_supervisor(launch, monkeypatch):
    row = {**launch.row, "pid": 42, "generation": "current"}
    sessions.write_registry([row])
    monkeypatch.setattr(sessions, "pid_alive", lambda pid: True)
    monkeypatch.setattr(sessions, "client_request", lambda *_: {**row, "generation": "old"})
    assert launch.start() == 2
    monkeypatch.setattr(sessions, "client_request", lambda *_: row)
    assert launch.start() == 0
    assert not launch.calls


def test_swift_issue_without_process_stays_reserved_until_owner_reports(launch):
    row = {**launch.row, "owner": "swift"}
    assert sessions.claim_external(row)["state"] == "starting"
    assert launch.start() == 2
    sessions.register_external(row)
    assert launch.start() == 0
    assert not launch.calls


def test_supervisor_publishes_one_generation(launch, monkeypatch):
    launch.stage = "spawn"
    started = []

    def fake_start(command, **kwargs):
        started.append(command)
        return SimpleNamespace(
            id=launch.row["id"], record=lambda: {**launch.row, "generation": "one", "pid": 42}
        )

    async def serve(*args):
        pass

    monkeypatch.setattr(sessions.HostSession, "start", fake_start)
    monkeypatch.setattr(sessions, "_supervise", serve)
    monkeypatch.setattr(sessions, "pid_alive", lambda pid: True)
    monkeypatch.setattr(sessions, "client_request", lambda *_: sessions.read_registry()[0])

    def spawn(*spec):
        assert sessions.supervisor_main(*spec) == 0
        assert sessions.supervisor_main(*spec) == 2
        socket = sessions.socket_path(launch.row["id"])
        socket.touch()

    monkeypatch.setattr(commands, "_spawn_supervisor", spawn)
    monkeypatch.setattr(commands, "SUPERVISOR_START_TIMEOUT", 1)
    assert launch.start() == launch.start() == 0
    assert len(started) == len(launch.calls) == 1


def test_legacy_pidless_swift_is_preserved_without_assuming_a_launch(launch):
    row = {**launch.row, "owner": "swift"}
    sessions.write_registry([row])
    assert launch.start() == 2
    assert sessions.reconcile() == [row]
    assert not launch.calls


def test_local_pre_spawn_failure_can_retry_without_gateway(launch, monkeypatch):
    def fail(*args):
        raise OSError("no supervisor")

    monkeypatch.setattr(commands, "_spawn_supervisor", fail)
    for _ in range(2):
        assert (
            commands.run(
                [
                    "session",
                    "start",
                    launch.row["team_id"],
                    launch.row["member_id"],
                    "--command",
                    "never-execute",
                ]
            )
            == 2
        )
    rows = sessions.read_registry()
    assert [r["state"] for r in rows] == ["ended", "ended"]
    assert rows[0]["id"] != rows[1]["id"]
    assert not launch.calls
