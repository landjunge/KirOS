"""No installation, credentials, real workspaces or service calls."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts/housekeeper"
sys.path.insert(0, str(SCRIPTS))
try:
    import storage
    import storage_guard
    import storage_proc
    import storage_test_job
finally:
    sys.path.pop(0)

RECIPE = "a" * 64


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(storage, "BASE", home / ".local/state/kiros/housekeeper/.storage-v1")
    monkeypatch.setattr(storage, "in_use", lambda _: False)
    assert storage.command("setup")["active"] is False
    return home


def produce(kind="test"):
    with storage.generated("KirOS", kind, RECIPE) as p:
        (p / "cache").mkdir(mode=0o700)
        (p / "cache/output").write_bytes(b"synthetic" * 1024)
    return p


def review(p, record):
    return dict(
        id=p.name,
        app=record["app"],
        kind=record["kind"],
        recipe=record["recipe"],
        fingerprint=record["fingerprint"],
        checked_ns=time.time_ns(),
        complete=True,
        backup_idle=True,
        rebuild_verified=True,
        links=[],
        processes=[],
        references=[],
        maintenance=[],
    )


def approve(p, **changes):
    report = review(p, storage._record(p.name))
    storage.save(storage.BASE / "reviews" / p.name, {**report, **changes})


@pytest.mark.parametrize("kind", ["test", "browser", "venv", "build"])
def test_profile_and_accounting(home, kind):
    p = produce(kind)
    approve(p)
    before = storage.command("status")["total_bytes"]
    assert before > 0
    assert storage.tick()["items"][0]["action"] == "preview"
    storage.command("activate", "family")
    assert storage.scheduled("other") is None
    r = storage.scheduled("family")
    assert r["removed_bytes"] == before and not p.exists()
    assert storage.scheduled("family") is None
    assert not storage.tick()["items"]
    assert storage.command("status")["total_bytes"] == 0
    assert any(e.get("reason") == "verified_" + kind for e in storage.command("history"))
    assert not storage.command("pause")["active"]


@pytest.mark.parametrize(
    "change",
    [
        dict(complete=False),
        dict(backup_idle=False),
        dict(rebuild_verified=False),
        dict(references=["path"]),
        dict(processes=[1]),
        dict(links=["alias"]),
        dict(maintenance=["busy"]),
        dict(checked_ns=1),
        dict(checked_ns=10**30),
        dict(recipe="x"),
        dict(app="Other"),
        dict(fingerprint="x"),
        dict(kind="backup"),
        dict(id="other"),
    ],
)
def test_review_failure(home, change):
    storage.command("activate")
    p = produce()
    approve(p, **change)
    assert not storage.tick()["removed_bytes"] and p.exists()


@pytest.mark.parametrize("kind", ["program", "backup"])
def test_rotations(home, kind):
    storage.command("activate")
    old, good, active = (produce(kind) for _ in range(3))
    for p in (old, good, active):
        approve(p, current=active.name, last_good=good.name)
    storage.tick()
    assert active.exists() and good.exists() and not old.exists()


def test_broken_rollback(home):
    storage.command("activate")
    old, good, active = (produce("backup") for _ in range(3))
    approve(old, current=active.name, last_good=good.name)
    (good / "extra").touch()
    assert not storage.tick()["removed_bytes"] and old.exists()


@pytest.mark.parametrize(
    "name",
    [
        "audit",
        "logs",
        "project",
        "users.json",
        "journal",
        "backup.tar",
        "worker.sqlite",
        "proof.json",
        ".git",
        "vault.key",
    ],
)
def test_protected(home, name):
    with pytest.raises(ValueError), storage.generated("KirOS", "test", RECIPE) as p:
        (p / name).touch()
    storage.command("activate")
    assert storage.tick()["removed_bytes"] == 0 and (p / name).exists()


@pytest.mark.parametrize(
    "case", ["link", "hardlink", "extra", "swap", "missing", "content", "mode"]
)
def test_drift(home, case):
    p = produce()
    approve(p)
    target = p / "cache/output"
    if case == "link":
        (p / "alias").symlink_to(home)
    if case == "hardlink":
        os.link(target, home / "linked")
    if case == "extra":
        (p / "extra").touch()
    if case == "swap":
        p.rename(home / "moved")
        p.mkdir(mode=0o700)
    if case == "missing":
        target.unlink()
    if case == "content":
        target.write_bytes(b"drift")
    if case == "mode":
        target.chmod(0o666)
    storage.command("activate")
    assert storage.tick()["removed_bytes"] == 0 and p.exists()


def test_maintenance_and_open_file(home, monkeypatch):
    p = produce()
    approve(p)
    storage.command("activate")
    with storage.maintenance(), pytest.raises(BlockingIOError):
        storage.tick()
    monkeypatch.setattr(storage, "in_use", lambda path: True)
    assert storage.tick()["items"][0]["reason"] == "process_or_backup"
    assert p.exists()


def test_automatic_success_and_failure(home):
    storage.command("activate")

    def run(p):
        (p / "sample").write_bytes(b"test")
        return True

    assert storage.reviewed_test("KirOS", RECIPE, run, review)["action"] == "removed"
    with pytest.raises(ValueError):
        storage.reviewed_test("KirOS", RECIPE, lambda p: False, review)
    assert len(storage.tick()["items"]) == 1


def test_interrupted(home, monkeypatch):
    p = produce()
    approve(p)
    storage.command("activate")

    def failed(*args):
        raise OSError

    monkeypatch.setattr(storage, "remove", failed)
    assert storage.tick()["items"][0]["action"] == "interrupted"
    assert storage.tick()["items"][0]["reason"] == "prior_intent" and p.exists()


def test_no_adoption(home):
    path = home / (
        ".local/share/threaddesk/app-backups"
        if sys.platform == "darwin"
        else ".local/share/threaddesk-server-20261107/recovery-example"
    )
    path.mkdir(parents=True)
    (path / "sample").write_bytes(b"test")
    info = storage.command("activate")
    assert any(v["bytes"] for v in info["protected"].values())
    assert not storage.tick()["removed_bytes"] and path.exists()


def test_cli_no_model(home):
    def call(action):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "runtime.py"), action, "--storage"],
            env={"HOME": str(home)},
            capture_output=True,
            check=True,
            timeout=10,
        )
        return json.loads(result.stdout)

    assert call("status")["active"] is False
    assert call("activate")["active"]
    assert call("tick")["removed_bytes"] == 0
    assert call("pause")["active"] is False


def test_real_process_detected(home):
    # A private child process holds the actual synthetic directory open.
    p = produce()
    with subprocess.Popen(
        [sys.executable, "-IBS", "-c", "import sys; print(1,flush=True);input()"],
        cwd=p,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        try:
            assert child.stdout.readline() == b"1\n"
            assert storage_guard.in_use(p)
        finally:
            child.communicate(b"\n", timeout=10)


def test_growth_and_holds(home, monkeypatch):
    sizes = {"recovery-example": {"bytes": 1000000, "protected": "recovery_and_user_data"}}
    monkeypatch.setattr(storage, "observed", lambda: sizes)
    p = produce()
    storage.tick()
    sizes["recovery-example"]["bytes"] = 3000000
    status = storage.command("status")
    assert status["delta_bytes"]["recovery-example"] == 2000000
    assert ["recovery-example", "unexpected_growth"] in status["warnings"]
    assert status["holds"][p.name] == "missing_reference_review"
    storage.tick()
    assert storage.command("history")[-1]["warnings"] == status["warnings"]


def test_process_visibility_required(home, monkeypatch):
    def denied(*args):
        raise PermissionError

    monkeypatch.setattr(storage_proc, "busy", denied)
    monkeypatch.delenv("KIROS_STORAGE_PROBE_FD", raising=False)
    with pytest.raises(ValueError, match="process_inventory_incomplete"):
        storage_proc.checked(home / "unknown")


def test_scheduled_runtime_tick(home):
    # Existing active event-only profile, no call to a model.
    profile = storage.BASE.parent / "fixture"
    profile.mkdir()
    storage.save(profile / "profile.json", dict(active=True, at="event"))
    storage.command("activate", "fixture")
    for _ in range(2):
        subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "runtime.py"), "tick", "--profile", "fixture"],
            env={"HOME": str(home)},
            check=True,
            timeout=10,
        )
    assert [r["action"] for r in storage.command("history")] == ["summary"]


def test_cache_boundaries(home):
    with storage.generated("KirOS", "test", RECIPE) as p:
        assert storage_test_job._suite(p)
        paths = [(p / n).resolve() for n in storage_test_job.CACHES]
        assert len(set(paths)) == 4 and all(x.parent == p for x in paths)
        assert not any((p / "scratch").iterdir())
        assert not any((p / "venv").iterdir())
        assert not any((p / "browser").iterdir())


def test_observer_hook(home):
    # Execute only the real entry point, with the network-facing observation stubbed out.
    import ast

    storage.command("activate", "observer")
    tree = ast.parse((SCRIPTS / "observe.py").read_text())
    main = ast.Module(body=[tree.body[-1]], type_ignores=[])
    observed = []
    exec(
        compile(main, "observe.py", "exec"),
        dict(__name__="__main__", Path=Path, observe=lambda: observed.append(True)),
    )
    assert observed == [True]
    assert storage.command("history")[-1]["action"] == "summary"


def test_unreadable_process_never_grants_clearance(home, monkeypatch):
    proc = home / "proc"
    proc.mkdir()
    denied = proc / "101"
    denied.mkdir()
    held = proc / "102"
    held.mkdir()
    (held / "maps").write_bytes(os.fsencode(home / "candidate"))
    real_read = Path.read_bytes

    def read(path):
        if path == denied / "maps":
            raise PermissionError
        return real_read(path)

    monkeypatch.setattr(Path, "read_bytes", read)
    monkeypatch.setattr(storage_proc, "Path", lambda _: proc)
    monkeypatch.setattr(Path, "iterdir", lambda _: iter([denied, held]))
    assert storage_proc.busy(home / "candidate")
    monkeypatch.setattr(Path, "iterdir", lambda _: iter([denied]))
    with pytest.raises(PermissionError):
        storage_proc.busy(home / "candidate")


def test_unprivileged_empty_scan_cannot_clear(home, monkeypatch):
    monkeypatch.setattr(storage_proc, "busy", lambda path: False)
    monkeypatch.setattr(os, "geteuid", lambda: 501)
    monkeypatch.delenv("KIROS_STORAGE_PROBE_FD", raising=False)
    with pytest.raises(ValueError, match="process_inventory_incomplete"):
        storage_proc.checked(home / "target")


def test_cross_owner_open_descriptor_veto(home, monkeypatch):
    proc = home / "proc"
    folder = proc / "721"
    (folder / "fd").mkdir(parents=True)
    (folder / "cmdline").write_bytes(b"other")
    (folder / "maps").write_bytes(b"")
    for name in ("cwd", "exe"):
        (folder / name).symlink_to(home)
    (folder / "fd" / "4").symlink_to(home / "target" / "open")
    monkeypatch.setattr(storage_proc, "Path", lambda _: proc)
    monkeypatch.setattr(os, "getuid", lambda: folder.stat().st_uid + 1)
    assert storage_proc.checked(home / "target")


def test_mac_visibility_warning_holds(home, monkeypatch):
    def warning(*args, **kwargs):
        return subprocess.CompletedProcess(args, 0, b"p1\np2", b"incomplete")

    monkeypatch.setattr(storage_guard.sys, "platform", "darwin")
    monkeypatch.setattr(storage_guard.subprocess, "run", warning)
    with pytest.raises(ValueError, match="process_inventory_incomplete"):
        storage_guard.in_use(home / "candidate")
