"""Mac-only verification of frozen KirOS images. Never execute a hook or launcher."""

import json
import os
import plistlib
import re
from dataclasses import dataclass
from pathlib import Path

from scripts.kiros_layout import Mirror, RuntimePins, decode, digest, require, session_rows

APP = Path("/Applications/KirOS.app")
RELEASE_KEYS = frozenset(
    """
version commit source_commit lock_sha256 native_app_required native_app files file_modes
native_apps native_apps_required threaddesk kiros kiros_launcher_sha256 tollgate
""".split()
)
ACTIVATION_KEYS = frozenset(
    """
previous release backup had_wrapper had_plist was_loaded previous_version previous_source
config prefix chat_events_sender_sha256 canonical_path_migration canonical_service_environment
launcher plist service preserve_aux_services desktop_local_only desktop installed_wrapper_sha256
installed_plist_sha256 systemd_enabled_before
""".split()
)


@dataclass(frozen=True)
class MacPins(RuntimePins):
    """External approvals. python is the physical executable, abi the direct ABI."""

    release_sha256: str
    family_sha256: str
    bridge_home: Path
    bridge_abi: str
    direct_home: Path
    bridge_cfg_sha256: str
    direct_cfg_sha256: str
    # Exact logical Homebrew link path -> literal link text. Never follow host links.
    python_links: dict


class MacMirror(Mirror):
    def __init__(self, root, profile, env, *, runtime):
        require(profile.platform == "mac" and isinstance(runtime, MacPins), "Mac pins")
        super().__init__(root, profile, env, runtime=runtime)
        p = runtime
        require(
            re.fullmatch(r"python3\.[0-9]+", p.abi)
            and p.bridge_abi == p.abi == p.python.name
            and p.direct_home == p.python.parent
            and p.python.is_absolute()
            and ".." not in p.python.parts
            and p.python.parent.name == "bin",
            "incompatible Mac ABI",
        )
        self._python_layout()

    def _python_layout(self):
        p = self.runtime
        if p.bridge_home == p.direct_home:
            require(
                not p.python_links
                and (
                    p.python.is_relative_to("/Library/Frameworks/Python.framework/Versions")
                    or self._managed_python(p.python)
                ),
                "unapproved Mac Python",
            )
            return
        abi = p.abi
        prefix = Path("/usr/local")
        opt = prefix / "opt" / (abi.replace("python", "python@"))
        cellar = prefix / "Cellar" / opt.name
        require(p.bridge_home == opt / "bin" and p.python.is_relative_to(cellar), "Homebrew roots")
        version = p.python.relative_to(cellar).parts[0]
        require(re.fullmatch(re.escape(abi[6:]) + r"\.\d+(?:_\d+)?", version), "Homebrew version")
        framework = Path("Frameworks/Python.framework/Versions") / abi[6:] / "bin" / abi
        keg = cellar / version
        links = {opt: f"../Cellar/{opt.name}/{version}", keg / "bin" / abi: f"../{framework}"}
        require(p.python == keg / framework and p.python_links == links, "Mac link pins")
        for path, target in links.items():
            entry = self.node(path.parent) / path.name
            require(
                entry.is_symlink()
                and entry.lstat().st_uid in {0, self.profile.uid}
                and os.readlink(entry) == target,
                "Mac Python link",
            )

    def interpreter(self, path):
        p = self.runtime
        self._python_layout()
        bindir = path.parent
        target = p.bridge_home / p.bridge_abi if bindir.parent.name == ".venv" else p.python
        seen = set()
        while path != target:
            require(
                path not in seen
                and path.parent == bindir
                and path.name in {"python", "python3", p.abi},
                "Mac interpreter chain",
            )
            seen.add(path)
            link = self.node(bindir) / path.name
            require(
                link.is_symlink() and link.lstat().st_uid == self.profile.uid,
                "Mac interpreter link",
            )
            text = os.readlink(link)
            require(text in {"python", "python3", p.abi, str(target)}, "Mac interpreter escape")
            path = bindir / text
        value = digest(self.read(p.python))
        require(
            value == p.python_sha256 and self.node(p.python).stat().st_mode & 0o100,
            "Mac interpreter identity",
        )
        return value

    def check_venv(self, env, python):
        p = self.runtime
        require(python == p.python and env.name in {"env", ".venv"}, "Mac environment")
        bridge = env.name == ".venv"
        home = p.bridge_home if bridge else p.direct_home
        abi = p.bridge_abi if bridge else p.abi
        raw = self.read(env / "pyvenv.cfg")
        require(
            digest(raw) == (p.bridge_cfg_sha256 if bridge else p.direct_cfg_sha256),
            "Mac environment pin",
        )
        super().check_venv(env, home / abi)
        key = "version_info" if bridge else "version"
        versions = [
            s.partition("=")[2].strip()
            for s in raw.decode().splitlines()
            if s.partition("=")[0].strip().lower() == key
        ]
        require(
            len(versions) == 1 and re.fullmatch(re.escape(abi[6:]) + r"\.\d+", versions[0]),
            "Mac environment ABI",
        )
        self.interpreter(env / "bin/python")

    def _native(self, root, info, name):
        prefix = f"native/{name}.app/"
        desc = info["native_apps"][name.lower()]
        expected = {
            k[len(prefix) :]: [v, info["file_modes"][k]]
            for k, v in info["files"].items()
            if k.startswith(prefix)
        }
        binary = "Contents/MacOS/" + name
        require(
            set(expected)
            >= {
                binary,
                "Contents/Info.plist",
                "Contents/MacOS/FamilyPTYChild",
                "Contents/_CodeSignature/CodeResources",
            }
            and expected["Contents/MacOS/FamilyPTYChild"][1] & 0o100
            and expected[binary][1] & 0o100
            and expected[binary][0] == desc["binary_sha256"]
            and desc["schema"] == "kirabridge.native-app.v1"
            and desc["path"] == prefix.rstrip("/")
            and desc["architecture"] == info["native_app"]["architecture"]
            and desc["architecture"] in {"x86_64", "arm64"}
            and desc["source_commit"] == info["commit"]
            and desc["executable"] == name
            and desc["bundle_id"] == "de.netzwerkpunkt." + name.lower()
            and desc["signing"] == "ad-hoc",
            "native descriptor",
        )
        require(self.inventory(root) == expected, "Mac bundle inventory")
        meta = plistlib.loads(self.read(root / "Contents/Info.plist"))
        require(
            meta["CFBundleIdentifier"] == desc["bundle_id"]
            and meta["CFBundleExecutable"] == name
            and meta["KiraBridgeSourceCommit"] == info["commit"]
            and meta["KiraBridgeVersion"] == info["version"],
            "Mac bundle identity",
        )

    def release(self, bridge, core, receipt_hash):
        p = self.runtime
        current = self.paths["current"]
        raw = self.read(current, 0o600)
        require(
            bridge == p.bridge
            and digest(raw) == receipt_hash == p.receipt
            and all(re.fullmatch("[0-9a-f]{40}", x) for x in (core, bridge)),
            "Mac activation",
        )
        active = decode(raw)
        require(
            set(active) == RELEASE_KEYS | ACTIVATION_KEYS
            and re.fullmatch(r"[0-9][a-zA-Z0-9.-]*", active["version"]),
            "activation schema",
        )
        root = current.parent / "releases" / (active["version"] + "-" + bridge[:12])
        manifest = self.read(root / "release.json", 0o600)
        require(digest(manifest) == p.release_sha256, "Mac release pin")
        info = decode(manifest)
        config = self.paths["workspace"].parent
        require(
            set(info) == RELEASE_KEYS
            and json.dumps({k: active[k] for k in info}, sort_keys=True)
            == json.dumps(info, sort_keys=True)
            and active["release"] == str(root)
            and active["prefix"] == str(current.parent)
            and active["config"] == str(config / "config.toml")
            and info["commit"] == info["source_commit"] == bridge
            and info["kiros"] == core
            and info["native_apps_required"] is True
            and info["native_app_required"] is True
            and set(info["native_apps"]) == {"kirabridge", "kiros"}
            and set(info["files"]) == set(info["file_modes"]),
            "Mac release mismatch",
        )
        companion = info["native_apps"]["kirabridge"]
        require(
            info["native_app"]
            == {k: v for k, v in companion.items() if k not in {"bundle_id", "executable"}}
            and companion["protocol"] == 1,
            "Mac companion",
        )
        for name in ("KiraBridge", "KirOS"):
            self._native(root / "native" / (name + ".app"), info, name)
        self._native(APP, info, "KirOS")
        require(self.node(self.profile.home / "Applications/KirOS.app", True) is None, "shadow")
        family = self.read(config / "family-windows.json", 0o600)
        require(digest(family) == p.family_sha256, "family pin")
        reg = decode(family)
        require(
            self.node(
                self.profile.home
                / "KiraBridge/LocalData/app-support/KiraBridge Family/KiraBridge/tool.json",
                True,
            )
            is None,
            "alternate family layout",
        )
        require(
            set(reg) == {"enabled", "schema", "apps", "policy"}
            and set(reg["policy"]) == {"path", "sha256", "principal", "operations"}
            and reg["policy"]["principal"] == "local"
            and reg["policy"]["sha256"] == digest(self.read(config / "config.toml", 0o600))
            and reg["enabled"] is True
            and reg["schema"] == "kirabridge.family-windows.v1"
            and reg["apps"]["kirabridge"]
            == {"path": "/Applications/KiraBridge.app", "bundle_id": "de.netzwerkpunkt.kirabridge"}
            and reg["apps"]["kiros"] == {"path": str(APP), "bundle_id": "de.netzwerkpunkt.kiros"}
            and reg["policy"]["path"] == active["config"]
            and reg["policy"]["operations"]
            == ["windows.focus", "accessibility.set", "apps.launch"],
            "family route",
        )
        launcher = root / "source/.venv/bin/kiros"
        data = self.read(launcher)
        require(
            digest(data) == info["kiros_launcher_sha256"]
            and data.startswith(f"#!{launcher.parent}/python\n".encode())
            and b"from kiros.launcher import main" in data.splitlines()
            and self.node(launcher).stat().st_mode & 0o100,
            "Mac launcher",
        )
        return root

    def dependencies(self, core):
        p = self.runtime
        source = self.release(p.bridge, core, p.receipt) / "source"
        return self._package_site(core, source)

    def _package_site(self, core, source):
        p = self.runtime
        env = source / ".venv"
        self.check_venv(env, p.python)
        site = env / "lib" / p.bridge_abi / "site-packages"
        files = self.inventory(site)
        src = self.inventory(source / "src")
        require(
            files == p.site_inventory
            and src == p.source_inventory
            and {
                "kiros/coordinator.py",
                "kiros/launcher.py",
                "kirabridge/roles.py",
                "_virtualenv.py",
            }
            <= files.keys(),
            "Mac package inventory",
        )
        require(
            {k for k in files if "/" not in k and k.endswith(".pth")} == {"_virtualenv.pth"}
            and self.read(site / "_virtualenv.pth").splitlines() == [b"import _virtualenv"],
            "Mac package hooks",
        )

        def modules(tree):
            return {
                k: v[0]
                for k, v in tree.items()
                if k.startswith("kirabridge/") and k.endswith(".py")
            }

        versions = "kirabridge/release-versions.json"
        require(
            modules(src) == modules(files)
            and src[versions][0] == files[versions][0]
            and decode(self.read(site / versions))["repositories"]["KIROS"] == core,
            "Mac regular package binding",
        )
        return site

    def registry(self, known, workspace_pin, registry_pin):
        """Classify every original ID. No status is inferred from PIDs or folders."""
        sessions, folders, workspace, raw = self._review(known)
        require(
            digest(workspace) == workspace_pin and digest(raw) == registry_pin, "registry drift"
        )
        rows = session_rows(raw)
        for key, row in rows.items():
            if sessions[key] == "history":
                # Binding equality in Python alone equates True with 1.
                expected = known[key]
                observed = (
                    row["owner"],
                    row["origin"],
                    row["generation"],
                    row.get("pid"),
                    row["started"],
                    row["cli"],
                )
                if (
                    json.dumps(observed, sort_keys=True) != json.dumps(expected[3:], sort_keys=True)
                    or type(row.get("pid")) is not int
                    or row["pid"] <= 0
                ):
                    sessions[key] = "quarantine"
        return sessions, folders

    def routes(self, core, td, vault, expected):
        """Check the active embedded and standalone launcher plus the separate direct route."""
        direct, release = self._bound_direct(core, td, vault, expected)
        return {
            "app": APP,
            "family": APP,
            "embedded": release / "source/.venv/bin/kiros",
            "standalone_cli": release / "source/.venv/bin/kiros",
            "direct": self.paths["wrapper"],
            "direct_root": direct,
        }

    def _bound_direct(self, core, td, vault, expected):
        require(vault is not None, "Mac Vault variant required")
        direct = self.direct_package(core, td, vault, expected)
        launcher = (
            "#!/bin/sh\n"
            f"export THREADDESK_HOME={self.profile.home}"
            "/.local/share/threaddesk/kirabridge-operator\n"
            f"exec {direct}/env/bin/python -I -B -c "
            "'from kiros.launcher import main; raise SystemExit(main())' \"$@\"\n"
        )
        require(self.read(direct / "env/bin/kiros", 0o700) == launcher.encode(), "direct launcher")

        # No local Python source substitution except the explicitly approved Vault file.
        def core_files(tree, prefix):
            return {
                k.removeprefix(prefix): v[0]
                for k, v in tree.items()
                if k.startswith(prefix) and k.endswith(".py")
            }

        direct_files = core_files(expected, "kiros/src/kiros/")
        packaged = core_files(self.runtime.site_inventory, "kiros/")
        require(
            "vault_request.py" in packaged
            and direct_files == {**packaged, "vault_request.py": vault},
            "Mac core differs",
        )
        release = self.release(self.runtime.bridge, core, self.runtime.receipt)
        require(
            decode(self.read(release / "release.json"))["threaddesk"]["commit"] == td,
            "ThreadDesk pin",
        )
        return direct, release
