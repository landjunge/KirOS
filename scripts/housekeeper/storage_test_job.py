"""Private, reproducible scratch for the existing runtime regression suite."""

import hashlib
import json
import os
import py_compile
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from storage import BASE, reviewed_test
from storage_guard import in_use
from storage_tree import check

SOURCES = ("runtime.py", "test_runtime.py")
CACHES = ("browser", "venv", "build", "scratch")


def _build(folder):
    for name in SOURCES:
        py_compile.compile(
            str(Path(__file__).with_name(name)),
            cfile=str(folder / (name + "c")),
            dfile=name,
            doraise=True,
            invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH,
        )


def _suite(target):
    for name in CACHES:
        (target / name).mkdir(mode=0o700)
    _build(target / "build")
    env = dict(
        HOME=str(target / "scratch"),
        TMPDIR=str(target / "scratch"),
        PLAYWRIGHT_BROWSERS_PATH=str(target / "browser"),
        UV_PROJECT_ENVIRONMENT=str(target / "venv"),
        XDG_CACHE_HOME=str(target / "build"),
        PATH=os.defpath,
    )
    result = subprocess.run(
        [sys.executable, "-IB", str(Path(__file__).with_name("test_runtime.py"))],
        env=env,
        cwd=target / "scratch",
        timeout=120,
    )
    return result.returncode == 0


def _review(target, record):
    # Closed producer: scratch is created here, never registered with another consumer.
    # An unexpected output, alias or reference means the producer no longer owns it.
    check({x.name for x in target.iterdir()} == set(CACHES), "unexpected_output")
    for folder in CACHES:
        path = target / folder
        check(not path.is_symlink() and path.is_dir(), "cache_alias")
        if folder != "build":
            check(not any(path.iterdir()), "unreviewed_output")
    with tempfile.TemporaryDirectory(dir=BASE) as td:
        rebuilt = Path(td)
        _build(rebuilt)

        def contents(path):
            return {p.name: p.read_bytes() for p in path.iterdir()}

        check(contents(rebuilt) == contents(target / "build"), "rebuild_mismatch")
    # Inspect the private producer namespace for inbound links, including broken aliases.
    links = []

    def failed(error):
        raise error

    for parent, dirs, files in os.walk(BASE, onerror=failed, followlinks=False):
        for name in dirs + files:
            path = Path(parent) / name
            if path.is_symlink():
                dest = path.resolve(strict=False)
                if dest.is_relative_to(target) or target.is_relative_to(dest):
                    links.append("alias")
    check(not in_use(target), "process_or_backup")
    return dict(
        id=target.name,
        app=record["app"],
        kind=record["kind"],
        recipe=record["recipe"],
        fingerprint=record["fingerprint"],
        checked_ns=time.time_ns(),
        complete=True,
        backup_idle=True,
        rebuild_verified=True,
        links=links,
        processes=[],
        references=[],
        maintenance=[],
    )


def run():
    os.umask(0o077)
    recipe = hashlib.sha256(sys.version.encode())
    for name in SOURCES:
        recipe.update(Path(__file__).with_name(name).read_bytes())
    result = reviewed_test("KirOS", recipe.hexdigest(), _suite, _review)
    print(json.dumps(result))
