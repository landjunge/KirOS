"""Reversible Mac install rehearsal in scratch copies only; never operate on a live root."""

import json
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from scripts.kiros_layout import decode, digest, fail_walk, require
from scripts.kiros_mac import APP, MacMirror


@dataclass(frozen=True)
class MacTransition:
    before: str
    after: str
    core: str
    td: str
    vault: str
    workspace: str
    registry: str
    direct_inventory: dict


def fingerprint(root):
    """Include modes, links, directories and all inert data in an offline fixture."""
    require(
        root.is_absolute()
        and root.resolve(strict=True) == root
        and root != Path("/")
        and root.is_dir()
        and stat.S_IMODE(root.stat().st_mode) == 0o700
        and root.stat().st_uid == os.getuid(),
        "private Mac image",
    )
    records = []
    for base, dirs, files in os.walk(root, followlinks=False, onerror=fail_walk):
        for name in dirs + files:
            path = Path(base) / name
            info = path.lstat()
            require(info.st_uid == os.getuid() and info.st_gid == os.getgid(), "image ownership")
            if stat.S_ISLNK(info.st_mode):
                value = os.readlink(path)
            else:
                require(
                    not info.st_mode & 0o7022
                    and (
                        stat.S_ISDIR(info.st_mode)
                        or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                    ),
                    "unsafe image member",
                )
                value = None if path.is_dir() else digest(path.read_bytes())
            records.append(
                (str(path.relative_to(root)), info.st_mode, info.st_uid, info.st_gid, value)
            )
    return digest(json.dumps(sorted(records), separators=(",", ":")).encode())


def _check_registry(image, plan, known):
    sessions, folders = image.registry(known, plan.workspace, plan.registry)
    require(all(v == "history" for v in sessions.values()), "unresolved sessions")
    require("conflict" not in folders.values(), "team storage conflict")
    return sessions, folders


def rehearse(mirror: MacMirror, plan: MacTransition, known, staged_env: Path):
    """Install a full staged bundle and approved environment, then restore the old image.

    Invalid, orphaned or running sessions veto the transition without rewriting history.
    The input trees must be frozen private fixtures with external before/after pins.
    Real code signing, writer quiescence and coordinated database backup remain separate.
    """
    require(isinstance(mirror, MacMirror) and mirror.profile.uid == os.getuid(), "Mac mirror")
    require(
        all(re.fullmatch("[0-9a-f]{40}", v) for v in (plan.core, plan.td))
        and re.fullmatch("[0-9a-f]{64}", plan.vault),
        "Mac transition pins",
    )
    require(plan.before != plan.after and fingerprint(mirror.root) == plan.before, "original drift")
    root = mirror.root
    scratch = Path(tempfile.gettempdir()).resolve(strict=True)
    require(
        not root.is_relative_to(staged_env)
        and not staged_env.is_relative_to(root)
        and not any(scratch.is_relative_to(p) for p in (root, staged_env)),
        "nested staging",
    )
    env_hash = fingerprint(staged_env)
    statuses = _check_registry(mirror, plan, known)
    with tempfile.TemporaryDirectory(dir=scratch) as area:
        backup = Path(area) / "backup"
        trial = Path(area) / "trial"
        shutil.copytree(root, backup, symlinks=True)
        require(fingerprint(backup) == plan.before, "backup mismatch")
        shutil.copytree(backup, trial, symlinks=True)
        candidate = MacMirror(trial, mirror.profile, {}, runtime=mirror.runtime)
        try:
            current = candidate.paths["current"]
            raw = candidate.read(current)
            require(digest(raw) == mirror.runtime.receipt, "activation drift")
            release = Path(decode(raw)["release"])
            require(release.parent == current.parent / "releases", "release path")
            source = candidate.node(release / "native/KirOS.app")
            require(source.is_dir(), "missing bundle")
            direct = (
                candidate.profile.home
                / ".local/share/kiros"
                / (f"direct-{plan.core[:12]}-{plan.td[:12]}-vault-{plan.vault[:12]}")
            )
            for dest, staged in [(APP, source), (direct / "env", staged_env)]:
                old = candidate.node(dest)
                require(old.is_dir(), "missing previous installation")
                shutil.rmtree(old)
                shutil.copytree(staged, old, symlinks=True)
            require(fingerprint(trial) == plan.after, "candidate drift")
            routes = candidate.routes(plan.core, plan.td, plan.vault, plan.direct_inventory)
            require(_check_registry(candidate, plan, known) == statuses, "registry changed")
        finally:
            shutil.rmtree(trial)
            shutil.copytree(backup, trial, symlinks=True)
            require(
                fingerprint(trial) == plan.before == fingerprint(root)
                and fingerprint(staged_env) == env_hash,
                "restore mismatch",
            )
    return routes


def rebind_and_rehearse(mirror: MacMirror, plan: MacTransition, known):
    """Build the replacement direct environment with just the approved site binding changed."""
    require(
        isinstance(mirror, MacMirror) and fingerprint(mirror.root) == plan.before, "original drift"
    )
    require(
        all(re.fullmatch("[0-9a-f]{40}", v) for v in (plan.core, plan.td))
        and re.fullmatch("[0-9a-f]{64}", plan.vault),
        "Mac transition pins",
    )
    _check_registry(mirror, plan, known)
    base = mirror.profile.home / ".local/share/kiros"
    direct = base / f"direct-{plan.core[:12]}-{plan.td[:12]}-vault-{plan.vault[:12]}"
    current = mirror.paths["current"]
    raw = mirror.read(current, 0o600)
    require(digest(raw) == mirror.runtime.receipt, "activation drift")
    release = Path(decode(raw)["release"])
    require(release.parent == current.parent / "releases", "release path")
    suffix = Path("lib") / mirror.runtime.abi / "site-packages"
    site = release / "source/.venv" / suffix
    relative = suffix / "kiros-direct.pth"
    hook = direct / "env" / relative
    mirror.read(hook)
    updated = (
        f"{direct}/kiros/src\n{direct}/td/src\nimport site; site.addsitedir({str(site)!r})\n"
    ).encode()
    require(
        digest(updated) == plan.direct_inventory[str(Path("env") / relative)][0],
        "unapproved replacement hook",
    )
    scratch = Path(tempfile.gettempdir()).resolve(strict=True)
    require(not scratch.is_relative_to(mirror.root), "nested scratch")
    with tempfile.TemporaryDirectory(dir=scratch) as area:
        env = Path(area) / "staged"
        shutil.copytree(mirror.node(direct / "env"), env, symlinks=True)
        target = env / relative
        require(target.resolve(strict=True) == target and target.is_file(), "hook link")
        target.write_bytes(updated)
        return rehearse(mirror, plan, known, env)
