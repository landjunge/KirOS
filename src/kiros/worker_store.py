"""One private, crash-consistent snapshot per worker session. Never replay a pending write."""

from __future__ import annotations

import fcntl
import json
import os
import stat
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from kiros.errors import KirosError


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Journal:
    def __init__(self, job):
        home = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        self.root = home / "kiros/worker"
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        st = self.root.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise KirosError("worker.storage")
        self.path = self.root / f"{job}.json"

    @contextmanager
    def writer(self):
        fd = os.open(self.path.with_suffix(".lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise KirosError("worker.busy") from None
            yield
        finally:
            os.close(fd)

    def read(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            raise KirosError("worker.missing") from None
        with os.fdopen(fd, "r", encoding="utf-8") as src:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_uid != os.getuid():
                raise KirosError("worker.storage")
            job = json.load(src)
        if job["schema"] != 1 or job["id"] != self.path.stem or not job["steps"]:
            raise KirosError("worker.storage")
        return job

    def save(self, job):
        # The caller holds writer() through admission, polling and checkpointing.
        fd, name = tempfile.mkstemp(dir=self.root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(job, out, allow_nan=False)
                out.flush()
                os.fsync(out.fileno())
            os.replace(name, self.path)
            directory = os.open(self.root, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            Path(name).unlink(missing_ok=True)
