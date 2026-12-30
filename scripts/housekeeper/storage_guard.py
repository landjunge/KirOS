"""Conservative process and reference vetoes for the local storage tick."""

import os
import subprocess
import sys

from storage_tree import check


def _run(*args):
    result = subprocess.run(
        args,
        capture_output=True,
        timeout=30,
        env={"LC_ALL": "C", "PATH": "/usr/bin:/bin:/usr/sbin"},
    )
    check(not result.returncode and not result.stderr, "process_inventory_incomplete")
    return result.stdout


def in_use(path):
    """Check current open files, cwd, mappings and command lines. Never log their contents."""
    raw = os.fsencode(path)
    if sys.platform == "darwin":
        files = _run("/usr/sbin/lsof", "-nP", "-Fpn")
        check(b"\np" in files, "process_inventory_incomplete")
        if raw in files:
            return True
    else:
        check(sys.platform == "linux", "unsupported_platform")
        from storage_proc import checked

        if checked(path):
            return True
    commands = _run("/bin/ps", "-axww", "-o", "command=")
    check(commands, "process_inventory_incomplete")
    if raw in commands:
        return True
    for cmd in commands.splitlines():
        if not cmd.strip():
            continue
        name = cmd.split()[0].rsplit(b"/", 1)[-1].lower()
        if name in {b"tar", b"rsync", b"ditto", b"borg", b"restic", b"backup", b"rclone"}:
            return True
    return False


def check_review(key, record, review):
    """Review is supplied independently by the owner inventory, never by directory discovery."""
    check(review["id"] == key and review["fingerprint"] == record["fingerprint"], "review_mismatch")
    check(
        all(review[k] is True for k in ("complete", "backup_idle", "rebuild_verified")),
        "review_incomplete",
    )
    check(
        all(review[k] == [] for k in ("links", "references", "processes", "maintenance")),
        "referenced",
    )
    check(review["app"] == record["app"] and review["kind"] == record["kind"], "review_scope")
    if record["kind"] in ("program", "backup"):
        current, rollback = review["current"], review["last_good"]
        check(current != rollback and key not in (current, rollback), "retained_generation")
        return current, rollback
    return ()
