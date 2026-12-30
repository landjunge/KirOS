"""Local Family storage jobs. No model, network, arbitrary target or legacy adoption."""

import fcntl
import json
import os
import re
import stat
import subprocess
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from storage_guard import check_review, in_use
from storage_tree import check, directory, inventory, measure, remove, summary
from storage_view import observed, trend

KINDS = {"test", "browser", "venv", "build", "program", "backup"}
APPS = {"KirOS", "KiraBridge", "AgentAuthority", "ThreadDesk", "TollGate", "4AllPass", "Astra"}
BASE = Path.home() / ".local/state/kiros/housekeeper/.storage-v1"


def _file(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    s = os.fstat(fd)
    if not (
        stat.S_ISREG(s.st_mode)
        and s.st_uid == os.getuid()
        and s.st_nlink == 1
        and stat.S_IMODE(s.st_mode) == 0o600
    ):
        os.close(fd)
        raise ValueError("unsafe_record")
    return fd


def read(path):
    with os.fdopen(_file(path, os.O_RDONLY)) as f:
        return json.load(f)


def save(path, data):
    with os.fdopen(_file(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "w") as f:
        json.dump(data, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    with directory(None, path.parent) as fd:
        os.fsync(fd)


def _private(path):
    s = path.lstat()
    check(
        stat.S_ISDIR(s.st_mode) and stat.S_IMODE(s.st_mode) == 0o700 and s.st_uid == os.getuid(),
        "unsafe_state",
    )


def _layout(setup=False):
    home = Path.home()
    check(home.resolve(strict=True) == home and home.is_absolute(), "home")
    cursor = home
    for part in ("", *BASE.relative_to(home).parts):
        cursor = cursor / part
        if setup:
            cursor.mkdir(mode=0o700, exist_ok=True)
        s = cursor.lstat()
        check(
            stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o022,
            "unsafe_parent",
        )
    _private(BASE)
    for name in ("objects", "receipts", "reviews", "events", "intents"):
        if setup:
            (BASE / name).mkdir(mode=0o700, exist_ok=True)
        _private(BASE / name)


@contextmanager
def maintenance(setup=False):
    """The same exclusive lock must cover the entire backup or producer transaction."""
    _layout(setup)
    with os.fdopen(_file(BASE / "maintenance.lock", os.O_RDWR | os.O_CREAT), "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _id(key):
    check(re.fullmatch("[0-9a-f]{32}", key), "invalid_id")
    return key


def _event(**values):
    now = time.time_ns()
    save(BASE / "events" / f"{now}-{uuid.uuid4().hex}.json", dict(at_ns=now, **values))


def _snapshot(key):
    with directory(None, BASE / "objects") as fd:
        return summary(inventory(fd, _id(key)))


@contextmanager
def generated(app, kind, recipe):
    """Producer API. Place disposable outputs only here. Completion is NOT clearance."""
    check(app in APPS and kind in KINDS and re.fullmatch("[0-9a-f]{64}", recipe), "producer")
    with maintenance():
        key = uuid.uuid4().hex
        target = BASE / "objects" / key
        target.mkdir(mode=0o700)
        identity = target.stat()
        _event(action="created", id=key, app=app, kind=kind, recipe=recipe)
        try:
            yield target
            check(os.path.samestat(identity, target.lstat()), "replaced")
            record = dict(
                app=app,
                kind=kind,
                id=key,
                recipe=recipe,
                success=True,
                completed_ns=time.time_ns(),
                **_snapshot(key),
            )
            save(BASE / "receipts" / key, record)
        except BaseException:
            _event(action="held", id=key, reason="producer_failed")
            raise


def _record(key):
    r = read(BASE / "receipts" / _id(key))
    check(
        r["success"] is True
        and r["id"] == key
        and r["app"] in APPS
        and r["kind"] in KINDS
        and re.fullmatch("[0-9a-f]{64}", r["recipe"]),
        "no_success",
    )
    return r


def _approved(key, record, review):
    check(
        record["completed_ns"] <= review["checked_ns"] <= time.time_ns()
        and time.time_ns() - review["checked_ns"] <= 600_000_000_000,
        "stale_review",
    )
    check(record["recipe"] == review["recipe"], "recipe_mismatch")
    protected = check_review(key, record, review)
    if protected:
        for obj in (BASE / "objects").iterdir():
            if obj.name == key:
                continue
            peer = BASE / "reviews" / obj.name
            if peer.is_file():
                values = read(peer)
                check(
                    key not in (values.get("last_good"), values.get("current")),
                    "retained_generation",
                )
    for retained in protected:
        other = _record(retained)
        check(
            other["kind"] == record["kind"]
            and other["app"] == record["app"]
            and other["completed_ns"] > record["completed_ns"]
            and _snapshot(retained)["fingerprint"] == other["fingerprint"],
            "rollback_unverified",
        )


def _attempt(target, commit):
    key = target.name
    row = dict(
        id=key if re.fullmatch("[0-9a-f]{32}", key) else "unregistered",
        action="held",
        bytes=None,
        removed_bytes=0,
        removed_entries=0,
    )
    try:
        row["bytes"] = measure(target)
        record = _record(key)
        row.update(app=record["app"], kind=record["kind"])
        check(not (BASE / "intents" / key).exists(), "prior_intent")
        report = BASE / "reviews" / key
        check(report.exists(), "missing_reference_review")
        review = read(report)
        _approved(key, record, review)
        check(_snapshot(key)["fingerprint"] == record["fingerprint"], "changed")
        if not commit:
            return dict(row, action="preview", reason="paused")
        _layout()
        check(read(report) == review and _record(key) == record, "review_changed")
        _approved(key, record, review)
        with directory(None, BASE / "objects") as fd:
            rows = inventory(fd, key)
            check(summary(rows)["fingerprint"] == record["fingerprint"], "changed")
            check(not in_use(target), "process_or_backup")
            _approved(key, record, review)
            save(BASE / "intents" / key, dict(at_ns=time.time_ns(), review=review, record=record))
            row.update(action="interrupted", reason="partial")
            remove(fd, key, rows, row)
            os.fsync(fd)
        row.update(action="removed", reason="verified_" + record["kind"])
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        row["reason"] = (
            str(exc)
            if type(exc) is ValueError and re.fullmatch("[a-z_]+", str(exc))
            else type(exc).__name__
        )
    return row


def _active():
    try:
        cfg = read(BASE / "enabled")
        check(
            cfg["version"] == 1 and re.fullmatch("[a-z][a-z0-9-]{0,40}", cfg["profile"]), "config"
        )
        return cfg["profile"]
    except FileNotFoundError:
        return False


def scheduled(profile):
    return tick(profile)


def tick(profile=None):
    with maintenance():
        if profile is not None:
            if _active() != profile:
                return None
            # Repeated minute ticks cannot multiply identical daily snapshots.
            slot = str(time.time_ns() // 86_400_000_000_000)
            marker = BASE / "events" / (slot + "-daily.json")
            if marker.exists():
                return None
        active = bool(_active())
        rows = []
        for target in sorted((BASE / "objects").iterdir()):
            row = _attempt(target, active)
            _event(**row)
            rows.append(row)
        total = sum(r["removed_bytes"] for r in rows)
        report = dict(
            at_ns=time.time_ns(),
            action="summary",
            removed_bytes=total,
            allocated_before_bytes=sum(r["bytes"] or 0 for r in rows)
            if all(r["bytes"] is not None for r in rows)
            else None,
            held=sum(r["action"] == "held" for r in rows),
        )
        view = _view()
        report.update(view)
        if profile is not None:
            save(marker, report)
        else:
            _event(**{k: v for k, v in report.items() if k != "at_ns"})
        return dict(active=active, items=rows, removed_bytes=total)


def reviewed_test(app, recipe, run, reviewer):
    """Only an explicitly successful producer and independent inventory may trigger cleanup."""
    with generated(app, "test", recipe) as target:
        check(run(target) is True, "test_failed")
    with maintenance():
        key = target.name
        record = _record(key)
        try:
            review = reviewer(target, dict(record))
            _approved(key, record, review)
            save(BASE / "reviews" / key, review)
        except Exception as exc:
            reason = (
                str(exc)
                if type(exc) is ValueError and re.fullmatch("[a-z_]+", str(exc))
                else "review_failed"
            )
            _event(action="held", reason=reason, id=key, bytes=record["bytes"], removed_bytes=0)
            raise
        result = _attempt(target, bool(_active()))
        _event(**result)
        return result


def command(action, profile="default"):
    if action == "tick":
        return tick()
    with maintenance(setup=action == "setup"):
        if action == "activate" and not _active():
            save(BASE / "enabled", {"version": 1, "profile": profile})
        elif action == "pause" and _active():
            (BASE / "enabled").unlink()
        elif action == "history":
            return sorted(
                (read(p) for p in (BASE / "events").glob("*.json")), key=lambda x: x["at_ns"]
            )
        check(action in ("status", "setup", "activate", "pause"), "storage_action")
        return _view()


def _view():
    sizes = {}
    holds = {}
    for obj in (BASE / "objects").iterdir():
        try:
            record = _record(obj.name)
            label = record["app"] + "/" + record["kind"]
        except (OSError, ValueError, TypeError, KeyError):
            label = "protected"
        try:
            amount = measure(obj)
            if sizes.get(label, 0) is not None:
                sizes[label] = sizes.get(label, 0) + amount
        except (OSError, ValueError):
            sizes[label] = None
        preview = _attempt(obj, False)
        if preview["action"] == "held":
            holds[preview["id"]] = preview["reason"]
    prior = {}
    summaries = (read(p) for p in (BASE / "events").glob("*.json"))
    previous = max(
        (r for r in summaries if r["action"] == "summary"), key=lambda r: r["at_ns"], default={}
    )
    prior = previous.get("sizes", {})
    protected = observed()
    combined = {**sizes, **{k: v["bytes"] for k, v in protected.items()}}
    for k in prior:
        if k not in combined:
            combined[k] = 0 if "/" in k else None
    return dict(
        active=bool(_active()),
        profile=_active() or None,
        allocated_bytes=sizes,
        total_bytes=sum(sizes.values()) if None not in sizes.values() else None,
        protected=protected,
        holds=holds,
        **trend(combined, prior),
    )
