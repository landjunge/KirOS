"""Private temporary workspace and synthetic issuance only. No live daemon or model."""

from __future__ import annotations

import os
import sys
import time
import venv
from pathlib import Path

import pytest

from kiros import direct_pty, host, host_commands, host_session
from kiros.errors import KirosError


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(host, "team_role_profiles", lambda: None)
    with host.edit() as doc:
        team = host.create_team(doc, "Test", thread_id="thread")
        member = host.add_member(team, "kiros", model="model-x")
    return team["id"], member["id"]


def test_exact_local_worker_only(profile):
    team, member = profile
    assert direct_pty.resolve(team.lower(), member.lower())[1]["id"] == member
    for args in [("Test", member), (team, "kiros")]:
        with pytest.raises(KirosError):
            direct_pty.resolve(*args)
    with host.edit() as doc:
        doc["teams"][0]["members"][0]["executionHost"] = "server"
    with pytest.raises(KirosError) as err:
        direct_pty.resolve(*profile)
    assert err.value.key == "host.worker_remote"


def test_reject_foreign_owner_and_bad_generation(profile, tmp_path, monkeypatch):
    monkeypatch.setattr(host_commands, "_prepare", lambda *_: pytest.fail("unexpected launch"))
    host_session.write_registry(
        [
            {
                "id": "kiros#1",
                "owner": "swift",
                "team_id": profile[0],
                "member_id": profile[1],
                "state": "running",
            }
        ]
    )
    for g in [True, 0, 1]:
        with pytest.raises(KirosError):
            direct_pty.launch(*profile, tmp_path, "work", g)


def test_claim_must_match_session_file():
    with pytest.raises(KirosError):
        direct_pty.worker_command(
            ["/bin/kiros", "--session-file", "/tmp/kiros-2.json"],
            {"KIRABRIDGE_SESSION_FILE": "/tmp/kiros-2.json"},
            {"model": None},
            "kiros#1",
        )


def test_supervised_dummy_pty(profile, tmp_path, monkeypatch):
    # A private interpreter lets the unmodified -I supervisor import this worktree.
    root = tmp_path / "venv"
    venv.EnvBuilder(with_pip=False, symlinks=True).create(root)
    site = next(root.glob("lib/python*/site-packages"))
    (site / "kiros.pth").write_text(str(Path(host.__file__).resolve().parents[1]) + "\n")
    (site / "dependencies.pth").write_text(
        "\n".join(str(Path(p).resolve()) for p in sys.path if p) + "\n"
    )
    python = root / "bin/python"
    monkeypatch.setattr(sys, "executable", str(python))
    dummy = tmp_path / "dummy"
    dummy.write_text(f"""#!{sys.executable}
import os,sys,time,pathlib
assert os.isatty(0) and os.tcgetpgrp(0)==os.getpid()
assert sys.argv[1:]==['worker','serve','work','--generation','3','--model','model-x','--api','lane']
from kiros.direct_pty import confirm_child
assert confirm_child(*{profile!r}, "work", 3)["pid"] == os.getpid()
pathlib.Path("pending").write_text(str(os.getpid()))
pathlib.Path("pending").rename("ready")
time.sleep(12)
""")
    dummy.chmod(0o700)
    credential = str(tmp_path / "kiros-3.json")
    Path(credential).write_text('{"session":"kiros#3"}')

    def prepare(*args):
        return (
            [str(dummy), "--model", "model-x", "--session-file", credential, "--api", "lane"],
            str(tmp_path),
            {**os.environ, "KIRABRIDGE_SESSION_FILE": credential},
            "kiros#3",
        )

    monkeypatch.setattr(host_commands, "_prepare", prepare)
    args = (*profile, tmp_path, "work", 3)
    info = direct_pty.launch(*args)
    stop = (*profile, "work", 3, info["session_id"], info["host_generation"])
    try:
        until = time.monotonic() + 10
        while not (tmp_path / "ready").exists() and time.monotonic() < until:
            time.sleep(0.02)
        assert (tmp_path / "ready").read_text() == str(info["pid"])
        assert direct_pty.status(*profile, "work", 3) == info
        assert direct_pty.launch(*args) == info
        assert credential not in host_session.registry_path().read_text()
        with pytest.raises(KirosError):
            direct_pty.launch(*profile, tmp_path, "work", 4)
        with pytest.raises(KirosError):
            direct_pty.stop(*stop[:-1], "stale")
        row = host_session.read_registry()[0]
        stale = {"action": "stop_direct", "expected": {**row, "generation": "stale"}}
        assert (
            host_session.client_request(info["session_id"], stale)["error"]
            == "host.session_conflict"
        )
        assert direct_pty.status(*profile, "work", 3) == info
    finally:
        assert direct_pty.stop(*stop)["state"] == "ended"
    until = time.monotonic() + 2
    while host_session.socket_path(info["session_id"]).exists() and time.monotonic() < until:
        time.sleep(0.02)
    assert not host_session.socket_path(info["session_id"]).exists()


def test_finish_only_own_ended_generation(profile, monkeypatch):
    from types import SimpleNamespace

    from kirabridge import kiros_api

    row = {
        "id": "kiros#7",
        "owner": "python",
        "cli": "kiros",
        "pid": 77,
        "generation": "g",
        "team_id": profile[0],
        "member_id": profile[1],
        "origin": {"work_id": "work"},
        "bridge_session": "kiros#7",
        "state": "ended",
    }
    host_session.write_registry([row])
    monkeypatch.setattr(kiros_api, "load_bridge_config", lambda: "synthetic")
    calls = []

    def end(config, session):
        calls.append((config, session))
        return True

    monkeypatch.setattr(host_commands, "_end_issued", end)
    child = SimpleNamespace(**row, running=True)
    assert not direct_pty.finish(child)
    child.running = False
    child.generation = "other"
    assert not direct_pty.finish(child)
    child.generation = "g"
    assert direct_pty.finish(child)
    assert calls == [("synthetic", "kiros#7")]


def test_real_kernel_binding_has_distinct_work_generation(monkeypatch):
    from types import SimpleNamespace

    from kirabridge import process_lifecycle

    origin = {"work_id": "work", "work_generation": 4}
    child = SimpleNamespace(
        owner="python",
        cli="kiros",
        id="kiros#7",
        bridge_session="kiros#7",
        pid=os.getpid(),
        origin=origin,
        poll=lambda: True,
        command=["kiros", "worker", "serve", "work", "--generation", "4"],
    )
    direct_pty.bind_process(child, True)
    stamp = process_lifecycle.process_generation(child.pid)
    assert child.generation == f"{stamp['boot']}:{child.pid}:{stamp['birth']}"
    assert child.owner_confirmed and child.origin["work_generation"] == 4
    monkeypatch.setattr(process_lifecycle, "process_generation", lambda _: None)
    with pytest.raises(KirosError):
        direct_pty.bind_process(child, True)
