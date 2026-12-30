"""Offline KirOS review of a frozen filesystem mirror. Never invoke a launcher."""

import json
import os
import plistlib
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from uuid import UUID


def shim_bytes(root):
    return f'#!/bin/sh\nexec "{root}/env/bin/kiros" "$@"\n'.encode()


def fail_walk(error):
    raise error


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate key")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique)


REGISTRY_LIMIT = 2 * 1024 * 1024


def session_rows(raw):
    """Match host_session.read_registry(private=True) without loading the CLI."""
    require(len(raw) <= REGISTRY_LIMIT, "oversized session registry")
    records = decode(raw)
    require(isinstance(records, list), "session registry must be a list")
    rows = {}
    seen = set()
    for row in records:
        require(isinstance(row, dict), "invalid session record")
        key = row.get("id")
        require(isinstance(key, str) and key, "invalid session ID")
        # Only the collision check uses the socket spelling. Preserve binding keys.
        socket_key = key.replace("#", "-").casefold()
        require(socket_key not in seen, "ambiguous session ID")
        seen.add(socket_key)
        rows[key] = row
    return rows


def uuid(value):
    key = str(UUID(value))
    require(key == value.lower(), "noncanonical ID")
    return key


@dataclass(frozen=True)
class Profile:
    platform: str
    host: str
    uid: int
    home: Path

    def __post_init__(self):
        base = {"mac": "/Users", "debian": "/home"}[self.platform]
        require(
            self.host
            and self.uid > 0
            and self.home.parent == Path(base)
            and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]*", self.home.name),
            "profile",
        )

    def paths(self, env):
        h = self.home
        mac = self.platform == "mac"
        local = h / "KiraBridge/LocalData"
        config = local / "config" if mac else h / ".config/kirabridge"
        runtime = local / "runtime" if mac else h / ".local/share/kirabridge"
        install = (runtime if mac else config) / "install"
        state = h / ".local/state/kiros"
        allowed = {
            "HOME": h,
            "XDG_STATE_HOME": state.parent,
            "XDG_CONFIG_HOME": h / ".config",
            "XDG_DATA_HOME": h / ".local/share",
            "KIROS_WORKSPACE_FILE": config / "kiros-workspace.json",
            "KIROS_RUNTIME_DIR": state / "sessions",
        }
        if not mac:
            allowed["XDG_RUNTIME_DIR"] = Path("/run/user") / str(self.uid)
            if env.get("XDG_RUNTIME_DIR"):
                allowed["KIROS_RUNTIME_DIR"] = allowed["XDG_RUNTIME_DIR"] / "kiros"
        for key, value in env.items():
            require(key in allowed and str(allowed[key]) == value, "unreviewed override")
        return dict(
            workspace=allowed["KIROS_WORKSPACE_FILE"],
            direct=h / ".config/kiros/direct.json",
            current=install / "current.json",
            state=state,
            sessions=state / "sessions.json",
            ipc=allowed["KIROS_RUNTIME_DIR"],
            journal=state / "worker",
            database=(runtime if mac else install / "data") / "bridge.sqlite3",
            teams=h / "Documents/KiraBridge Family/KirOS",
            legacy=runtime / "work/kiros",
            wrapper=h / ".local/bin/kiros",
        )


@dataclass(frozen=True)
class RuntimePins:
    """Independent approvals, never inferred from the candidate under review."""

    bridge: str
    receipt: str
    python: Path
    python_sha256: str
    abi: str
    site_inventory: dict
    source_inventory: dict


class Mirror:
    """Input is a private, immutable, ownership-preserving snapshot, never the live root."""

    def __init__(self, root, profile, env, *, runtime=None):
        self.runtime = runtime
        self.root = root.resolve(strict=True)
        info = self.root.stat()
        require(
            root == self.root
            and self.root != Path("/")
            and stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700,
            "private canonical mirror required",
        )
        self.profile = profile
        self.paths = profile.paths(env)
        h = profile.home
        self.node(h)
        if profile.platform == "mac":
            for alias, target in [
                (".config/kirabridge", "config"),
                (".local/share/kirabridge", "runtime"),
                ("Library/Application Support/KiraBridge Family", "app-support/KiraBridge Family"),
            ]:
                link = self.node((h / alias).parent) / Path(alias).name
                dest = h / "KiraBridge/LocalData" / target
                require(
                    link.is_symlink()
                    and link.lstat().st_uid == profile.uid
                    and link.readlink() == dest
                    and self.node(dest).is_dir(),
                    "alias drift",
                )

    def node(self, path, optional=False):
        require(path.is_absolute() and ".." not in path.parts, "unsafe path")
        item = self.root
        for parent in reversed([path, *path.parents]):
            item = item / parent.name
            try:
                info = item.lstat()
            except FileNotFoundError:
                if optional:
                    return None
                raise
            if parent == Path("/"):
                continue
            owners = (
                {self.profile.uid}
                if parent.is_relative_to(self.profile.home)
                else {0, self.profile.uid}
            )
            require(
                info.st_uid in owners
                and not info.st_mode & 0o022
                and (
                    stat.S_ISDIR(info.st_mode)
                    or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                ),
                "owner, mode or link",
            )
        return item

    def read(self, path, mode=None):
        p = self.node(path)
        require(
            p.is_file() and (mode is None or stat.S_IMODE(p.stat().st_mode) == mode), "file mode"
        )
        return p.read_bytes()

    def _managed_python(self, path):
        if not self.runtime or path != self.runtime.python:
            return False
        base = self.paths["current"].parent / "python"
        return (
            path.is_relative_to(base)
            and len(path.relative_to(base).parts) == 3
            and path.parent.name == "bin"
            and re.fullmatch(r"cpython-[0-9.]+-[a-zA-Z0-9_.-]+", path.parent.parent.name)
            and path.name == self.runtime.abi
        )

    def interpreter(self, path):
        bindir = path.parent
        seen = set()
        while True:
            require(path not in seen and len(seen) < 8, "interpreter loop")
            seen.add(path)
            item = self.node(path.parent) / path.name
            if not item.is_symlink():
                require(self.node(path).stat().st_mode & 0o100, "interpreter mode")
                value = digest(self.read(path))
                if self.runtime:
                    require(
                        path == self.runtime.python and value == self.runtime.python_sha256,
                        "unapproved interpreter identity",
                    )
                return value
            require(item.lstat().st_uid in {0, self.profile.uid}, "link owner")
            path = path.parent / item.readlink()
            require(
                ".." not in path.parts
                and (
                    path.parent == bindir
                    or path.parent == Path("/usr/bin")
                    or self._managed_python(path)
                    or (
                        self.profile.platform == "mac"
                        and path.is_relative_to("/Library/Frameworks/Python.framework/Versions")
                    )
                )
                and re.fullmatch(r"python[0-9.]*", path.name),
                "interpreter escape",
            )

    def inventory(self, path, venv=None):
        result = {}
        for child in sorted(self.node(path).iterdir()):
            name = path / child.name
            if (
                venv
                and child.is_symlink()
                and (name.parent == venv / "bin" and re.fullmatch(r"python[0-9.]*", child.name))
            ):
                result[child.name] = [self.interpreter(name), str(child.readlink())]
                continue
            if (
                venv
                and name == venv / "lib64"
                and child.is_symlink()
                and child.readlink() == Path("lib")
            ):
                result[child.name] = ["link", "lib"]
                continue
            p = self.node(name)
            if p.is_dir():
                result.update(
                    {child.name + "/" + k: v for k, v in self.inventory(name, venv).items()}
                )
            else:
                result[child.name] = [digest(p.read_bytes()), stat.S_IMODE(p.stat().st_mode)]
        return result

    def release(self, bridge, core, receipt_hash):
        require(all(re.fullmatch("[0-9a-f]{40}", v) for v in (bridge, core)), "commit")
        current = self.paths["current"]
        raw = self.read(current)
        require(digest(raw) == receipt_hash, "receipt pin")
        info = decode(raw)
        require(info["commit"] == bridge and info["kiros"] == core, "release pins")
        mac = self.profile.platform == "mac"
        release = current.parent / "packages" / bridge
        if mac:
            require(re.fullmatch(r"[0-9][a-zA-Z0-9.\-]*", info["version"]), "version")
            release = current.parent / "releases" / (info["version"] + "-" + bridge[:12])
            require(decode(self.read(release / "release.json")) == info, "release mismatch")
        require(str(release) == info["release"], "release path")
        launcher = (release / "source" if mac else release) / ".venv/bin/kiros"
        require(
            digest(self.read(launcher)) == info["kiros_launcher_sha256"]
            and self.node(launcher).stat().st_mode & 0o100,
            "launcher",
        )
        if mac:
            app = Path("/Applications/KirOS.app")
            require(self.node(self.profile.home / "Applications/KirOS.app", True) is None, "shadow")
            prefix = "native/KirOS.app/"
            files = {k[len(prefix) :]: v for k, v in info["files"].items() if k.startswith(prefix)}
            staged = self.inventory(release / prefix)
            require(
                staged == self.inventory(app) and {k: v[0] for k, v in staged.items()} == files,
                "bundle",
            )
            meta = plistlib.loads(self.read(app / "Contents/Info.plist"))
            binary = "Contents/MacOS/KirOS"
            require(
                meta["CFBundleIdentifier"] == "de.netzwerkpunkt.kiros"
                and meta["CFBundleExecutable"] == "KirOS"
                and meta["KiraBridgeSourceCommit"] == bridge
                and staged[binary][1] & 0o100
                and files[binary] == info["native_apps"]["kiros"]["binary_sha256"],
                "native identity",
            )
        return release

    def check_venv(self, env, python):
        entries = []
        for line in self.read(env / "pyvenv.cfg").decode().splitlines():
            key, sep, value = line.partition("=")
            require(sep and key.strip(), "venv syntax")
            entries.append((key.strip().lower(), value.strip()))
        cfg = unique(entries)
        require(
            cfg.get("home") == str(python.parent)
            and cfg.get("include-system-site-packages") == "false"
            and cfg.get("executable", str(python)) == str(python),
            "venv binding",
        )

    def dependencies(self, core):
        """Check the active Bridge environment without executing .pth or importing it."""
        pins = self.runtime
        require(pins and re.fullmatch(r"python3[.][0-9]+", pins.abi), "runtime pins")
        release = self.release(pins.bridge, core, pins.receipt)
        source = release / "source" if self.profile.platform == "mac" else release
        env = source / ".venv"
        self.interpreter(env / "bin/python")
        self.check_venv(env, pins.python)
        site = env / "lib" / pins.abi / "site-packages"
        files = self.inventory(site)
        require(files and files == pins.site_inventory, "site inventory")
        require(
            pins.source_inventory and self.inventory(source / "src") == pins.source_inventory,
            "source inventory",
        )
        require(
            "_editable_impl_kirabridge.pth" in files
            and "kirabridge/roles.py" in pins.source_inventory
            and "kiros/coordinator.py" in files,
            "incomplete Bridge runtime",
        )
        for name in files:
            if "/" in name or not name.endswith(".pth"):
                continue
            lines = self.read(site / name).decode().splitlines()
            if name == "_virtualenv.pth":
                require(
                    lines == ["import _virtualenv"] and "_virtualenv.py" in files, "virtualenv hook"
                )
            else:
                require(
                    name == "_editable_impl_kirabridge.pth" and lines == [str(source / "src")],
                    "unknown Bridge hook",
                )
        return site

    def observer(self, bridge, core, receipt_hash, python_hash):
        require(self.profile.platform == "debian", "platform")
        release = self.release(bridge, core, receipt_hash)
        python = release / ".venv/bin/python"
        require(self.interpreter(python) == python_hash, "interpreter")
        if self.runtime:
            require(
                (bridge, receipt_hash) == (self.runtime.bridge, self.runtime.receipt),
                "observer release",
            )
            self.dependencies(core)
        template = Path(__file__).parent / "housekeeper/kiros-hausmeister-observe.service.in"
        return template.read_text().replace("@KIROS_OBSERVER_PYTHON@", str(python))

    def direct_package(self, core, td, vault, expected):
        """Independent full inventory, including dependency hooks and preserved wrappers."""
        require(all(re.fullmatch("[0-9a-f]{40}", v) for v in (core, td)), "direct pins")
        name = f"direct-{core[:12]}-{td[:12]}"
        if vault is not None:
            require(re.fullmatch("[0-9a-f]{64}", vault), "variant")
            name += "-vault-" + vault[:12]
        root = self.profile.home / ".local/share/kiros" / name
        info = decode(self.read(root / "release.json"))
        require(
            (info["kiros"], info["threaddesk"], info.get("local_vault_sha256"))
            == (core, td, vault),
            "variant",
        )
        files = self.inventory(root, root / "env")
        self.interpreter(root / "env/bin/python")
        require(files == expected, "package contents")
        if self.profile.platform == "debian":
            alias = self.profile.home / ".config/kirabridge/bin/kiros"
            require(self.read(alias, 0o700) == shim_bytes(root), "preserved alias")
        if vault:
            require(files["kiros/src/kiros/vault_request.py"][0] == vault, "vault")
        sums = []
        for line in self.read(root / "SHA256SUMS").decode().splitlines():
            match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
            require(match, "checksum syntax")
            sums.append((match[2], match[1]))
        modules = {
            k: v[0]
            for k, v in files.items()
            if k.startswith("kiros/src/kiros/") and k.endswith(".py")
        }
        # Source export covers the two source trees and release metadata.
        # Generated env/ and historical rollback/ require the separate full inventory.
        exported = {
            k: v[0]
            for k, v in files.items()
            if k != "SHA256SUMS"
            and not k.startswith(("env/", "rollback/"))
            and not ("__pycache__" in Path(k).parts and k.endswith(".pyc"))
        }
        require(modules and unique(sums) == exported, "source checksum coverage")
        shim = shim_bytes(root)
        require(self.read(self.paths["wrapper"], 0o700) == shim, "external wrapper")
        launcher = self.read(root / "env/bin/kiros", 0o700).decode()
        require(f"exec {root}/env/bin/python -I -B " in launcher, "direct interpreter")
        hooks = [k for k in files if k.startswith("env/") and k.endswith(".pth")]
        require(
            len(hooks) == 1
            and re.fullmatch(
                r"env/lib/python3[.][0-9]+/site-packages/kiros-direct[.]pth", hooks[0]
            ),
            "direct hook set",
        )
        lines = [str(root / "kiros/src"), str(root / "td/src")]
        if self.runtime:
            required = {
                "kiros/src/kiros/direct.py",
                "kiros/src/kiros/launcher.py",
                "td/src/threaddesk/services/commands/worker.py",
                "td/src/threaddesk/ui/cli.py",
            }
            require(required <= exported.keys(), "incomplete direct sources")
            self.check_venv(root / "env", self.runtime.python)
            site = self.dependencies(core)
            require(Path(hooks[0]).parts[2] == self.runtime.abi, "direct ABI")
            lines.append(f"import site; site.addsitedir({str(site)!r})")
        require(
            self.read(root / hooks[0]).decode().splitlines() == lines,
            "unapproved direct dependency",
        )
        return root

    def review(self, known):
        """known maps independently approved session IDs to complete historical bindings."""
        sessions, plan, _, _ = self._review(known)
        return sessions, plan

    def _review(self, known):
        workspace_raw = self.read(self.paths["workspace"], 0o600)
        workspace = decode(workspace_raw)
        require(workspace["version"] == 1, "workspace version")
        data = workspace["workspace"]
        teams = unique(
            (uuid(t["id"]), unique((uuid(m["id"]), m) for m in t["members"])) for t in data["teams"]
        )
        require(uuid(data["selectedTeamID"]) in teams, "selection")
        require(self.node(self.paths["state"]).stat().st_mode & 0o777 == 0o700, "state mode")
        for key in ("ipc", "journal"):
            folder = self.node(self.paths[key], True)
            if folder is not None:
                require(
                    folder.is_dir() and stat.S_IMODE(folder.stat().st_mode) == 0o700, "runtime mode"
                )
        self.read(self.paths["direct"], 0o600)
        registry = self.node(self.paths["sessions"])
        info = registry.stat()
        require(registry.is_file() and stat.S_IMODE(info.st_mode) == 0o600, "registry mode")
        require(info.st_size <= REGISTRY_LIMIT, "oversized session registry")
        with registry.open("rb") as stream:
            history = stream.read(REGISTRY_LIMIT + 1)
            after = os.fstat(stream.fileno())
        require(
            len(history) == info.st_size
            and os.path.samestat(info, after)
            and info.st_mtime_ns == after.st_mtime_ns,
            "registry changed",
        )
        rows = session_rows(history)
        sessions = {}
        for key, row in rows.items():
            status = "blocked"
            if row.get("state") == "ended":
                status = "quarantine"
                try:
                    team, member = uuid(row["team_id"]), uuid(row["member_id"])
                    binding = (
                        self.profile,
                        team,
                        member,
                        row["owner"],
                        row["origin"],
                        row["generation"],
                        row.get("pid"),
                        row.get("started"),
                        row.get("cli"),
                    )
                    if (
                        member in teams.get(team, {})
                        and row["origin"]
                        and row["generation"]
                        and row.get("started")
                        and row.get("cli")
                        and row["owner"] in ("swift", "python")
                        and known.get(key) == binding
                    ):
                        status = "history"
                except (KeyError, ValueError, TypeError, AttributeError):
                    pass
            sessions[key] = status
        folders = {team: {} for team in teams}
        for kind in ("teams", "legacy"):
            base = self.paths[kind]
            directory = self.node(base, True)
            if directory is None:
                continue
            for child in directory.iterdir():
                self.node(base / child.name)
                try:
                    team = uuid(child.name)
                except ValueError:
                    folders["unassigned/" + kind + "/" + child.name] = {}
                    continue
                require(child.name == team and child.is_dir(), "ambiguous folder")
                folders.setdefault(team, {})[kind] = any(child.iterdir())
        plan = {}
        for team, roots in folders.items():
            if team not in teams:
                plan[team] = "quarantine"
            elif len(roots) > 1:
                plan[team] = "conflict"
            else:
                plan[team] = next(iter(roots), "missing")
        return sessions, plan, workspace_raw, history

    def backup(self, team, member, known):
        """Private profile archive plus one team tree. Synthetic fixtures only."""
        sessions, plan, workspace, history = self._review(known)
        require(
            "blocked" not in sessions.values() and plan[team] in ("teams", "legacy"), "unsafe state"
        )
        teams = decode(workspace)["workspace"]["teams"]
        require(
            any(
                uuid(t["id"]) == team and any(uuid(m["id"]) == member for m in t["members"])
                for t in teams
            ),
            "membership",
        )
        folder = self.paths[plan[team]] / team
        dirs = []
        for directory, children, _ in os.walk(self.node(folder), onerror=fail_walk):
            for name in children:
                path = (Path(directory) / name).relative_to(self.node(folder))
                require(self.node(folder / path).is_dir(), "result directory")
                dirs.append(str(path))
        return Snapshot(
            self.profile,
            team,
            member,
            plan[team],
            workspace,
            history,
            tuple(sorted(dirs)),
            tuple((k, self.read(folder / k)) for k in sorted(self.inventory(folder))),
        )


@dataclass(frozen=True)
class Snapshot:
    profile: Profile
    team: str
    member: str
    source: str
    workspace: bytes
    history: bytes
    directories: tuple[str, ...]
    results: tuple[tuple[str, bytes], ...]

    def fingerprint(self):
        p = self.profile
        return digest(
            json.dumps(
                [
                    p.platform,
                    p.host,
                    p.uid,
                    str(p.home),
                    self.team,
                    self.member,
                    self.source,
                    digest(self.workspace),
                    digest(self.history),
                    self.directories,
                    [(key, digest(value)) for key, value in self.results],
                ]
            ).encode()
        )

    def recover(self, parent, profile, team, member, pin):
        """Recover exclusively into a NEW private scratch directory. Never activate it."""
        require(
            (profile, team, member) == (self.profile, self.team, self.member)
            and self.fingerprint() == pin,
            "recovery identity",
        )
        require(
            parent.is_absolute()
            and parent.resolve(strict=True) == parent
            and parent.stat().st_uid == os.getuid()
            and stat.S_IMODE(parent.stat().st_mode) == 0o700,
            "scratch",
        )
        files = {"workspace.archived": self.workspace, "sessions.archived": self.history}
        for name, value in self.results:
            require(
                name
                and not Path(name).is_absolute()
                and ".." not in Path(name).parts
                and str(Path(name)) == name
                and name != "."
                and "results/" + name not in files,
                "entry",
            )
            files["results/" + name] = value
        stage = Path(tempfile.mkdtemp(dir=parent, prefix="kiros-review-"))
        try:
            (stage / "results").mkdir(mode=0o700)
            for name in self.directories:
                require(
                    name
                    and not Path(name).is_absolute()
                    and ".." not in Path(name).parts
                    and str(Path(name)) == name
                    and name != ".",
                    "directory",
                )
                (stage / "results" / name).mkdir(mode=0o700)
            for name, value in files.items():
                target = stage / name
                with os.fdopen(
                    os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
                ) as f:
                    f.write(value)
                require(
                    target.read_bytes() == value and stat.S_IMODE(target.stat().st_mode) == 0o600,
                    "readback",
                )
            return stage
        except BaseException:
            shutil.rmtree(stage)
            raise
