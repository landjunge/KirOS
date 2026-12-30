"""Rehearse Debian changes on a private synthetic image. No service or CLI calls."""

import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

from scripts.kiros_layout import Mirror, decode, digest, fail_walk, require, shim_bytes

SERVICE = "kiros-hausmeister-observe.service"
TIMER = "kiros-hausmeister-observe.timer"
TEMPLATES = Path(__file__).parent / "housekeeper"


def fingerprint(root):
    """Pin every directory, file and link, including inert historical rollback files."""
    require(root.is_absolute() and root.resolve(strict=True) == root, "image root")
    require(
        root.stat().st_uid == os.getuid() and stat.S_IMODE(root.stat().st_mode) == 0o700,
        "private image",
    )
    records = []
    for base, dirs, names in os.walk(root, followlinks=False, onerror=fail_walk):
        for name in dirs + names:
            path = Path(base) / name
            info = path.lstat()
            mode = info.st_mode
            require(info.st_uid == os.getuid() and info.st_gid == os.getgid(), "image owner")
            if stat.S_ISLNK(mode):
                value = os.readlink(path)
            else:
                require(not mode & 0o7022, f"unsafe mode: {path.relative_to(root)}")
                require(
                    stat.S_ISDIR(mode) or (stat.S_ISREG(mode) and info.st_nlink == 1),
                    "unsupported image entry",
                )
                value = None if stat.S_ISDIR(mode) else digest(path.read_bytes())
            records.append((str(path.relative_to(root)), info.st_uid, info.st_gid, mode, value))
    return digest(json.dumps(sorted(records), separators=(",", ":")).encode())


def observer_files(mirror):
    """Protect the linked unit, timer and role code. Never read a live identity."""
    home = mirror.profile.home
    units = home / ".config/systemd/user"
    work = mirror.paths["state"] / "hausmeister-490"
    link = mirror.node(units) / SERVICE
    require(
        link.is_symlink()
        and link.lstat().st_uid == mirror.profile.uid
        and link.readlink() == work / SERVICE,
        "observer link",
    )
    enabled = mirror.node(units / "timers.target.wants") / TIMER
    require(
        enabled.is_symlink()
        and enabled.lstat().st_uid == mirror.profile.uid
        and enabled.readlink() == units / TIMER,
        "timer binding",
    )
    binding = decode(mirror.read(work / "binding.json", 0o600))
    profile = decode(mirror.read(work / "hausmeister-profile.json", 0o600))
    require(
        profile["role"] == "housekeeper" and profile["session"] == binding["session"],
        "observer session",
    )
    identity = Path(binding["file"])
    require(
        isinstance(binding["session"], str)
        and binding["session"].strip()
        and identity.is_relative_to(home)
        and mirror.node(identity).is_file()
        and stat.S_IMODE(mirror.node(identity).stat().st_mode) == 0o600,
        "private observer binding",
    )
    for path in (units / TIMER, work / "observe.py", work / "identity.py"):
        require(
            mirror.read(path, 0o600) == (TEMPLATES / path.name).read_bytes(),
            "unexpected timer or observer",
        )
    return work / SERVICE


def previous_environment(mirror, direct):
    """The old staged dependency is required only to prove the return route."""
    env = direct / "env"
    abi = mirror.runtime.abi
    binary = mirror.node(env / "bin")
    link = binary / abi
    require(
        (binary / "python").is_symlink()
        and (binary / "python").readlink() == Path(abi)
        and link.is_symlink(),
        "previous direct interpreter",
    )
    python = link.readlink()
    staged = mirror.profile.home / ".local/share/kirabridge/staged"
    require(
        python.is_relative_to(staged)
        and len(python.relative_to(staged).parts) == 5
        and python.name == abi
        and python.parent.name == "bin"
        and python.parents[2].name == "python"
        and mirror.node(python).is_file()
        and mirror.node(python).stat().st_mode & 0o100,
        "missing staging runtime",
    )
    mirror.check_venv(env, python)
    release = python.parents[3] / "release"
    site = release / ".venv/lib" / abi / "site-packages"
    expected = [
        str(direct / "kiros/src"),
        str(direct / "td/src"),
        f"import site; site.addsitedir({str(site)!r})",
    ]
    hook = env / "lib" / abi / "site-packages/kiros-direct.pth"
    require(mirror.read(hook).decode().splitlines() == expected, "old hook drift")
    require(
        mirror.read(site / "_editable_impl_kirabridge.pth").decode().splitlines()
        == [str(release / "src")]
        and mirror.node(release / "src/kirabridge/roles.py").is_file(),
        "old editable dependency",
    )
    require(mirror.node(env / "bin/kiros").stat().st_mode & 0o100, "old launcher")


def rehearse(mirror, core, td, before_pin, target_pin, direct_inventory, staged_env):
    """Test a prebuilt target image and return to the exact original in scratch space.

    Inputs are synthetic, frozen trees. before_pin and target_pin are independent
    approvals. The target image already contains the replacement direct venv.
    Never restore through the old rollback/ wrappers or follow absolute links.
    """
    profile = mirror.profile
    require(profile.platform == "debian" and mirror.runtime, "Debian runtime required")
    require(fingerprint(mirror.root) == before_pin, "unapproved initial image")
    unit = observer_files(mirror)
    previous = mirror.read(unit, 0o600).decode()
    pattern = r"%h/[.]config/kirabridge/releases/(0[.]8[.]0rc91-[a-f0-9]{12})/[.]venv/bin/python"
    match = re.search(pattern, previous)
    template = (TEMPLATES / (SERVICE + ".in")).read_text()
    require(
        match and previous == template.replace("@KIROS_OBSERVER_PYTHON@", match[0]),
        "unapproved previous unit",
    )
    old = profile.home / ".config/kirabridge/releases" / match[1] / ".venv/bin/python"
    old_bin = mirror.node(old.parent) / "python"
    # The existing link is evidence, never an approved interpreter for the new unit.
    require(old_bin.is_symlink(), "missing previous interpreter link")
    legacy = old_bin.readlink()
    require(
        legacy.is_absolute()
        and legacy.is_relative_to(profile.home / ".local/share/uv/python")
        and mirror.node(legacy).is_file()
        and mirror.node(legacy).stat().st_mode & 0o100,
        "previous interpreter unavailable",
    )
    pins = mirror.runtime
    mirror.check_venv(old.parents[1], legacy)
    legacy_site = old.parents[1] / "lib" / pins.abi / "site-packages"
    legacy_src = old.parents[2] / "src"
    require(
        mirror.node(legacy_site / "kiros/coordinator.py").is_file()
        and mirror.node(legacy_src / "kirabridge/roles.py").is_file()
        and mirror.read(legacy_site / "_editable_impl_kirabridge.pth").decode().splitlines()
        == [str(legacy_src)],
        "old observer imports",
    )
    rendered = mirror.observer(pins.bridge, core, pins.receipt, pins.python_sha256)
    direct = profile.home / ".local/share/kiros" / f"direct-{core[:12]}-{td[:12]}"
    # A fresh venv is staged separately. Do not repair a staged interpreter in place.
    require(re.fullmatch("[a-f0-9]{40}", td), "direct commit")
    require(
        mirror.read(mirror.paths["wrapper"], 0o700) == shim_bytes(direct)
        and mirror.read(profile.home / ".config/kirabridge/bin/kiros", 0o700) == shim_bytes(direct),
        "old wrapper drift",
    )
    previous_environment(mirror, direct)
    fingerprint(staged_env)
    require(
        not staged_env.is_relative_to(mirror.root) and not mirror.root.is_relative_to(staged_env),
        "separate staged environment",
    )
    require(before_pin != target_pin, "unchanged transition")
    parent = Path(tempfile.gettempdir()).resolve(strict=True)
    require(
        not any(parent.is_relative_to(tree) for tree in (mirror.root, staged_env)), "nested scratch"
    )
    with tempfile.TemporaryDirectory(dir=parent) as scratch:
        temp = Path(scratch)
        backup, trial = temp / "backup", temp / "trial"
        shutil.copytree(mirror.root, backup, symlinks=True)
        require(fingerprint(backup) == before_pin, "backup mismatch")
        shutil.copytree(backup, trial, symlinks=True)
        current = Mirror(trial, profile, {}, runtime=pins)
        env = current.node(direct / "env")
        require(env.is_dir(), "expected direct environment")
        shutil.rmtree(env)
        shutil.copytree(staged_env, env, symlinks=True)
        target = current.node(unit)
        target.write_bytes(rendered.encode())
        require(fingerprint(trial) == target_pin, "candidate drift")
        require(current.read(observer_files(current), 0o600) == rendered.encode(), "unit mismatch")
        require(current.direct_package(core, td, None, direct_inventory) == direct, "direct drift")
        # Replace the trial tree, never the source. Preserve links as inert metadata.
        shutil.rmtree(trial)
        shutil.copytree(backup, trial, symlinks=True)
        require(
            fingerprint(trial) == before_pin and fingerprint(mirror.root) == before_pin,
            "return mismatch",
        )
    return rendered
