"""Private, generated Family trees only. Never follow a link or cross a device."""

import hashlib
import json
import os
import re
import stat
from contextlib import contextmanager


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


@contextmanager
def directory(parent, name):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def identity(st):
    return st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_gid


def protected(name):
    words = re.split(r"[^a-z0-9]+", name.casefold())
    return bool(
        set(words)
        & {
            "git",
            "svn",
            "hg",
            "project",
            "projects",
            "documents",
            "users",
            "data",
            "credential",
            "credentials",
            "secret",
            "secrets",
            "vault",
            "keychain",
            "audit",
            "report",
            "proof",
            "evidence",
            "log",
            "logs",
            "journal",
            "journals",
            "backup",
            "backups",
            "recovery",
            "restore",
            "receipt",
            "receipts",
            "workspace",
            "sessions",
            "registry",
            "sqlite",
            "sqlite3",
            "db",
            "wal",
            "pem",
            "p12",
            "key",
            "plist",
            "lock",
            "sock",
            "history",
            "env",
            "token",
            "password",
            "zip",
            "tar",
            "gz",
            "7z",
            "zst",
            "tgz",
            "dmg",
            "kdbx",
            "ssh",
            "config",
            "db3",
            "jsonl",
            "transcript",
            "archive",
            "sealed",
            "profile",
            "snapshots",
            "rollback",
        }
    )


def measure(path):
    """Allocated bytes, not a promise of physical free space on a cloned volume."""
    seen = set()
    size = 0

    def visit(parent, name, device):
        nonlocal size
        st = os.stat(name, dir_fd=parent, follow_symlinks=False)
        check(st.st_dev == device, "mount")
        if st.st_ino in seen:
            return
        seen.add(st.st_ino)
        size += st.st_blocks * 512
        if stat.S_ISDIR(st.st_mode):
            with directory(parent, name) as child:
                check(os.path.samestat(st, os.fstat(child)), "changed")
                for n in os.listdir(child):
                    visit(child, n, device)

    with directory(None, path.parent) as fd:
        visit(fd, path.name, os.fstat(fd).st_dev)
    return size


def inventory(parent, key):
    device = os.fstat(parent).st_dev
    rows = {}

    def walk(fd, name, rel):
        check(not protected(name), "protected_name")
        s = os.stat(name, dir_fd=fd, follow_symlinks=False)
        check(
            s.st_uid == os.getuid() and s.st_dev == device and not s.st_mode & 0o7022,
            "owner_device_mode",
        )
        size = s.st_blocks * 512
        if stat.S_ISDIR(s.st_mode):
            with directory(fd, name) as child:
                check(os.path.samestat(s, os.fstat(child)), "changed")
                for n in sorted(os.listdir(child)):
                    walk(child, n, rel + (n,))
            value = None
        else:
            check(stat.S_ISREG(s.st_mode) and s.st_nlink == 1, "link_or_special")
            source = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(source, "rb") as f:
                check(os.path.samestat(s, os.fstat(source)), "changed")
                value = hashlib.file_digest(f, "sha256").hexdigest()
        after = os.stat(name, dir_fd=fd, follow_symlinks=False)
        check(os.path.samestat(s, after) and s.st_ctime_ns == after.st_ctime_ns, "changed")
        rows[rel] = (identity(s), s.st_ctime_ns, size, value)

    walk(parent, key, ())
    check(stat.S_ISDIR(rows[()][0][2]) and stat.S_IMODE(rows[()][0][2]) == 0o700, "object_root")
    return rows


def summary(rows):
    return dict(fingerprint=digest(sorted(rows.items())), bytes=sum(v[2] for v in rows.values()))


def remove(parent, key, rows, progress):
    """Single-use plan. Never recursively erase unlisted files or retry partial work."""

    def drop(fd, name, rel):
        expected, ctime, size, value = rows[rel]

        def verify():
            s = os.stat(name, dir_fd=fd, follow_symlinks=False)
            check(identity(s) == expected, "replaced")
            return s

        before = verify()
        check(before.st_ctime_ns == ctime, "changed")
        if value is None:
            with directory(fd, name) as child:
                check(os.path.samestat(before, os.fstat(child)), "replaced")
                for n in sorted(os.listdir(child)):
                    check(rel + (n,) in rows, "new_entry")
                    drop(child, n, rel + (n,))
            verify()
            os.rmdir(name, dir_fd=fd)
        else:
            check(before.st_nlink == 1, "new_link")
            os.unlink(name, dir_fd=fd)
        progress["removed_bytes"] += size
        progress["removed_entries"] += 1

    drop(parent, key, ())
