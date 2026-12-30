"""Prepare *new* Mac CLI dependency trees in private scratch space. No activation."""

import fcntl
import io
import os
import re
import shutil
import stat
import subprocess
import tarfile

from scripts.kiros_layout import decode, digest, require
from scripts.kiros_mac_install import fingerprint

PYTHON = "cpython-3.11.15-macos-x86_64-none"
ABI = "python3.11"


def _file(root, name, data, mode=0o600):
    require(all(p not in ("", ".", "..") for p in name.split("/")), "archive path")
    path = root / name
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("xb") as file:
        file.write(data)
        os.fchmod(file.fileno(), mode)
    return path


def _python(root, data):
    links = []
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for member in archive:
            require(member.name.startswith("python/"), "Python prefix")
            name = member.name[len("python/") :]
            if member.issym():
                require(
                    member.linkname not in ("", ".", "..")
                    and "/" not in member.linkname
                    and all(p not in ("", ".", "..") for p in name.split("/")),
                    "Python link",
                )
                links.append((root / name, member.linkname))
            else:
                require(member.isfile(), "Python member")
                _file(root, name, archive.extractfile(member).read(), member.mode & 0o700)
    for path, target in links:
        require(path.with_name(target).is_file(), "missing Python target")
        path.symlink_to(target)
    return root / "bin" / ABI


def _payload(runtime, data, bridge, core, td):
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        members = {}
        for member in archive:
            require(member.name not in members, "duplicate member")
            members[member.name] = member

        def read(name):
            item = members["KiraBridge/" + name]
            require(item.isfile(), "package member")
            return archive.extractfile(item).read()

        info = decode(read("release.json"))
        require(
            (info["commit"], info["kiros"]["commit"], info["threaddesk"]) == (bridge, core, td),
            "package commits",
        )
        wheels = [info["wheel"], info["kiros"]["wheel"], info["tollgate"]["wheel"]]
        for name in wheels:
            require(name.endswith(".whl") and name in info["files"], "wheel pin")
        require(
            {"payload/uv.lock", "payload/pyproject.toml"} <= info["files"].keys(),
            "missing locked project",
        )
        for name, value in info["files"].items():
            if (
                name in wheels
                or name.startswith("payload/src/")
                or name in ("payload/pyproject.toml", "payload/uv.lock")
            ):
                body = read(name)
                require(digest(body) == value, "package hash")
                _file(runtime, name if name in wheels else "source/" + name[8:], body)
        return [runtime / name for name in wheels]


def stage(parent, *, bundle, python_archive, bundle_sha, python_sha, bridge, core, td, uv):
    """Call only with independently approved inputs, trusted uv and new scratch location."""
    mask = os.umask(0o077)
    os.umask(mask)
    require(mask == 0o077, "launch preparation with umask 077")
    require(all(re.fullmatch("[a-f0-9]{40}", v) for v in (bridge, core, td)), "commit")
    require(
        parent.is_absolute()
        and parent.resolve(strict=True) == parent
        and parent.stat().st_uid == os.getuid()
        and stat.S_IMODE(parent.stat().st_mode) == 0o700
        and uv.is_absolute(),
        "private staging",
    )
    package, python = bundle.read_bytes(), python_archive.read_bytes()
    require(digest(package) == bundle_sha and digest(python) == python_sha, "archive approval")
    runtime = parent / ("runtime-" + bridge)
    runtime.mkdir(mode=0o700)
    wheels = _payload(runtime, package, bridge, core, td)
    exe = _python(runtime / "python" / PYTHON, python)
    source = runtime / "source"
    env = {
        "PATH": "/usr/bin:/bin",
        "UV_PYTHON_DOWNLOADS": "never",
        "UV_NO_CONFIG": "1",
        "UV_NO_CACHE": "1",
        "UV_LINK_MODE": "copy",
        "TMPDIR": str(parent),
    }

    def run(*cmd):
        return subprocess.run(
            [uv, *cmd], cwd=source, env=env, check=True, stdout=subprocess.PIPE
        ).stdout

    require(run("--version").split()[:2] == [b"uv", b"0.11.6"], "uv version")
    run(
        "sync",
        "--locked",
        "--no-dev",
        "--group",
        "desktop",
        "--no-install-project",
        "--no-build",
        "--python",
        exe,
    )
    vpy = source / ".venv/bin/python"
    require(vpy.resolve(strict=True) == exe, "unexpected interpreter")
    run("pip", "install", "--offline", "--no-build", "--no-deps", "--python", vpy, *wheels)
    run("pip", "check", "--offline", "--python", vpy)
    _seal(runtime)
    return runtime


def _seal(runtime):
    """Privatize only uv's fresh, empty scratch lock before taking the final pin."""
    lock = runtime / "source/.venv/.lock"
    require(
        runtime.resolve(strict=True) == runtime
        and lock.resolve(strict=True) == lock
        and runtime.stat().st_uid == os.getuid()
        and stat.S_IMODE(runtime.stat().st_mode) == 0o700,
        "private scratch",
    )
    fd = os.open(lock, os.O_NOFOLLOW | os.O_RDWR | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_size == 0
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) in (0o666, 0o600),
            "uv lock",
        )
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    return fingerprint(runtime)


def stage_direct(runtime, export, *, tree_pin, export_pin, workspace):
    """Offline export only. Never write the global wrapper or run a product command."""
    require(
        fingerprint(runtime) == tree_pin and fingerprint(export) == export_pin, "unapproved stage"
    )
    require(
        re.fullmatch(r"direct-[0-9a-f]{12}-[0-9a-f]{12}-vault-[0-9a-f]{12}", export.name)
        and not os.path.lexists(export / "env"),
        "source export",
    )
    require(
        runtime.parent.stat().st_uid == os.getuid()
        and stat.S_IMODE(runtime.parent.stat().st_mode) == 0o700
        and re.fullmatch("runtime-[0-9a-f]{40}", runtime.name),
        "private parent",
    )
    dest = runtime.parent / export.name
    require(
        workspace.is_absolute()
        and all(
            re.fullmatch(r"/[A-Za-z0-9_./-]+", str(p)) and ".." not in p.parts
            for p in (workspace, dest)
        ),
        "unsafe launcher path",
    )
    require(not any(p.is_symlink() for p in export.rglob("*")), "export alias")
    shutil.copytree(export, dest, symlinks=True)
    require(fingerprint(dest) == export_pin, "changed export")
    base = runtime / "python" / PYTHON
    py = base / "bin" / ABI
    require(py.resolve(strict=True) == py and py.is_file(), "private executable")
    env = dest / "env"
    subprocess.run(
        [py, "-IBS", "-m", "venv", "--without-pip", "--symlinks", env],
        cwd=dest,
        env={"PATH": "/usr/bin:/bin", "TMPDIR": str(runtime.parent)},
        check=True,
    )
    site = runtime / "source/.venv/lib" / ABI / "site-packages"
    hook = f"{dest}/kiros/src\n{dest}/td/src\nimport site; site.addsitedir('{site}')\n"
    _file(env, f"lib/{ABI}/site-packages/kiros-direct.pth", hook.encode())
    for name, module in (("kiros", "kiros.launcher"), ("td", "threaddesk.ui.cli")):
        script = (
            f"#!/bin/sh\nexport THREADDESK_HOME={workspace}\n"
            f"exec {env}/bin/python -I -B -c "
            f"""'from {module} import main; raise SystemExit(main())' "$@"\n"""
        )
        _file(env, "bin/" + name, script.encode(), 0o700)
    require(fingerprint(runtime) == tree_pin, "runtime drift")
    return dest
