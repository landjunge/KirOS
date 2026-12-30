"""Synthetic Mac layouts only. No imports from a product installation."""

import json
import os
import plistlib
import shutil
import stat
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from scripts.kiros_layout import Profile, digest, shim_bytes
    from scripts.kiros_mac import ACTIVATION_KEYS, APP, MacMirror, MacPins
    from scripts.kiros_mac_install import MacTransition, fingerprint, rebind_and_rehearse, rehearse
    from scripts.kiros_mac_private import PrivateCLI, PrivatePins
    from scripts.kiros_mac_stage import PYTHON
finally:
    sys.path.pop(0)

CORE = "2" * 40
TD = "3" * 40
BRIDGE = "4" * 40
VAULT = digest(b"private variant")
TEAM = "11111111-1111-4111-8111-111111111111"
MEMBER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ABI = "python3.11"


def inventory(root):
    return {
        str(f.relative_to(root)): [
            digest(f.read_bytes()),
            os.readlink(f) if f.is_symlink() else stat.S_IMODE(f.stat().st_mode),
        ]
        for f in root.rglob("*")
        if not f.is_symlink() and f.is_file()
    }


class MacTest(unittest.TestCase):
    def local(self, path):
        return self.root / path.relative_to("/")

    def put(self, path, data=b"x", mode=0o600):
        f = self.local(path)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
        f.chmod(mode)
        return digest(f.read_bytes())

    def link(self, path, target):
        f = self.local(path)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.symlink_to(target)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "image"
        self.root.mkdir(mode=0o700)
        self.home = h = Path("/Users/fixture")
        self.profile = Profile("mac", "synthetic", os.getuid() or 501, h)
        self.paths = paths = self.profile.paths({})
        for alias, dst in [
            (".config/kirabridge", "config"),
            (".local/share/kirabridge", "runtime"),
            ("Library/Application Support/KiraBridge Family", "app-support/KiraBridge Family"),
        ]:
            dest = h / "KiraBridge/LocalData" / dst
            self.local(dest).mkdir(parents=True)
            self.link(h / alias, dest)
        self.workspace = self.put(
            paths["workspace"],
            dict(
                version=1,
                workspace=dict(
                    selectedTeamID=TEAM, teams=[dict(id=TEAM, members=[dict(id=MEMBER)])]
                ),
            ),
        )
        self.put(paths["direct"], {})
        self.row = dict(
            id="demo#1",
            team_id=TEAM,
            member_id=MEMBER,
            state="ended",
            pid=77,
            origin={"host": "synthetic"},
            owner="swift",
            generation="g",
            started=15,
            cli="demo",
        )
        self.known = {
            "demo#1": (
                self.profile,
                TEAM,
                MEMBER,
                "swift",
                {"host": "synthetic"},
                "g",
                77,
                15,
                "demo",
            )
        }
        self.registry = self.put(paths["sessions"], [self.row])
        self.local(paths["state"]).chmod(0o700)
        self.put(paths["legacy"] / "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb" / "record", b"preserve")
        self.put(paths["journal"] / "result", b"old")
        self.local(paths["journal"]).chmod(0o700)
        self.put(paths["teams"] / TEAM / "data")
        self.release = r = paths["current"].parent / "releases" / ("1-" + BRIDGE[:12])
        self.env = env = r / "source/.venv"
        self.direct = d = (
            h / ".local/share/kiros" / f"direct-{CORE[:12]}-{TD[:12]}-vault-{VAULT[:12]}"
        )
        self.site = site = env / "lib" / ABI / "site-packages"
        self.source = src = r / "source/src"
        for root in (site, src):
            self.put(root / "kirabridge/roles.py", b"roles")
            self.put(root / "kirabridge/release-versions.json", {"repositories": {"KIROS": CORE}})
        self.put(site / "kiros/coordinator.py")
        self.put(site / "kiros/launcher.py")
        self.put(site / "kiros/direct.py")
        self.put(site / "kiros/vault_request.py", b"ordinary")
        self.put(site / "_virtualenv.pth", b"import _virtualenv\n")
        self.put(site / "_virtualenv.py")
        self.opt = opt = Path("/usr/local/opt/python@3.11")
        keg = Path("/usr/local/Cellar/python@3.11/3.11.15_1")
        self.python = py = keg / "Frameworks/Python.framework/Versions/3.11/bin/python3.11"
        links = {
            opt: "../Cellar/python@3.11/3.11.15_1",
            keg / "bin" / ABI: "../Frameworks/Python.framework/Versions/3.11/bin/python3.11",
        }
        for path, text in links.items():
            self.link(path, text)
        python_hash = self.put(py, b"python", 0o755)
        self.link(env / "bin/python", opt / "bin" / ABI)
        self.link(d / "env/bin/python", ABI)
        self.link(d / "env/bin" / ABI, py)
        cfg = "\ninclude-system-site-packages = false\n"
        bcfg = self.put(
            env / "pyvenv.cfg", f"home = {opt}/bin{cfg}version_info = 3.11.15\n".encode()
        )
        dcfg = self.put(
            d / "env/pyvenv.cfg",
            f"home = {py.parent}{cfg}version = 3.11.15\nexecutable = {py}\n".encode(),
        )
        self.hook = d / "env/lib" / ABI / "site-packages/kiros-direct.pth"
        self.put(
            self.hook,
            f"{d}/kiros/src\n{d}/td/src\nimport site; site.addsitedir('{site}')\n".encode(),
        )
        self.put(paths["wrapper"], shim_bytes(d), 0o700)
        self.put(
            d / "env/bin/kiros",
            (
                "#!/bin/sh\n"
                f"export THREADDESK_HOME={h}/.local/share/threaddesk/kirabridge-operator\n"
                f"exec {d}/env/bin/python -I -B -c "
                "'from kiros.launcher import main; raise SystemExit(main())' \"$@\"\n"
            ).encode(),
            0o700,
        )
        self.local(d / "env").chmod(0o700)
        self.put(d / "release.json", dict(kiros=CORE, threaddesk=TD, local_vault_sha256=VAULT))
        self.put(d / "kiros/src/kiros/vault_request.py", b"private variant")
        for f in [
            "kiros/src/kiros/direct.py",
            "kiros/src/kiros/coordinator.py",
            "kiros/src/kiros/launcher.py",
            "README.md",
            "td/src/threaddesk/services/commands/worker.py",
            "td/src/threaddesk/ui/cli.py",
        ]:
            self.put(d / f)
        self.put(
            d / "SHA256SUMS",
            "".join(
                f"{digest(p.read_bytes())}  {p.relative_to(self.local(d))}\n"
                for p in sorted(self.local(d).rglob("*"))
                if "env" not in p.relative_to(self.local(d)).parts and p.is_file()
            ).encode(),
        )
        self.put(d / "kiros/src/kiros/__pycache__/fixture.pyc")
        self.expected = {
            str(p.relative_to(self.local(d))): [python_hash, os.readlink(p)]
            if p.is_symlink()
            else [digest(p.read_bytes()), stat.S_IMODE(p.stat().st_mode)]
            for p in self.local(d).rglob("*")
            if p.is_symlink() or p.is_file()
        }
        launcher = self.put(
            env / "bin/kiros",
            f"#!{env}/bin/python\nfrom kiros.launcher import main\n".encode(),
            0o711,
        )
        apps = {}
        for name in ("KiraBridge", "KirOS"):
            bundle = r / "native" / (name + ".app")
            identity = "de.netzwerkpunkt." + name.lower()
            binary = self.put(bundle / "Contents/MacOS" / name, b"new", 0o755)
            self.put(bundle / "Contents/MacOS/FamilyPTYChild", b"helper", 0o755)
            self.put(bundle / "Contents/_CodeSignature/CodeResources")
            self.put(
                bundle / "Contents/Info.plist",
                plistlib.dumps(
                    dict(
                        CFBundleIdentifier=identity,
                        CFBundleExecutable=name,
                        KiraBridgeSourceCommit=BRIDGE,
                        KiraBridgeVersion="1",
                    )
                ),
            )
            apps[name.lower()] = dict(
                schema="kirabridge.native-app.v1",
                source_commit=BRIDGE,
                architecture="x86_64",
                signing="ad-hoc",
                executable=name,
                bundle_id=identity,
                path=f"native/{name}.app",
                binary_sha256=binary,
            )
        apps["kirabridge"]["protocol"] = 1
        self.local(APP.parent).mkdir()
        shutil.copytree(self.local(r / "native/KirOS.app"), self.local(APP))
        files = {"native/" + k: v for k, v in inventory(self.local(r / "native")).items()}
        self.info = dict(
            version="1",
            commit=BRIDGE,
            source_commit=BRIDGE,
            kiros=CORE,
            lock_sha256="a" * 64,
            threaddesk={"commit": TD},
            tollgate="other",
            native_apps=apps,
            native_app={
                k: v for k, v in apps["kirabridge"].items() if k not in {"bundle_id", "executable"}
            },
            native_app_required=True,
            native_apps_required=True,
            kiros_launcher_sha256=launcher,
            files={k: v[0] for k, v in files.items() if k.startswith("native/")},
            file_modes={k: v[1] for k, v in files.items() if k.startswith("native/")},
        )
        release_hash = self.put(r / "release.json", self.info)
        config = paths["workspace"].parent
        policy = self.put(config / "config.toml", b"fixture")
        self.active = {
            **dict.fromkeys(ACTIVATION_KEYS),
            **self.info,
            "prefix": str(paths["current"].parent),
            "config": str(config / "config.toml"),
            "release": str(r),
        }
        receipt = self.put(paths["current"], self.active)
        self.family = config / "family-windows.json"
        family = self.put(
            self.family,
            dict(
                schema="kirabridge.family-windows.v1",
                enabled=True,
                policy=dict(
                    path=self.active["config"],
                    principal="local",
                    sha256=policy,
                    operations=["windows.focus", "accessibility.set", "apps.launch"],
                ),
                apps={
                    "kirabridge": {
                        "path": "/Applications/KiraBridge.app",
                        "bundle_id": "de.netzwerkpunkt.kirabridge",
                    },
                    "kiros": dict(path=str(APP), bundle_id="de.netzwerkpunkt.kiros"),
                },
            ),
        )
        self.pins = MacPins(
            BRIDGE,
            receipt,
            py,
            python_hash,
            ABI,
            inventory(self.local(site)),
            inventory(self.local(src)),
            release_hash,
            family,
            opt / "bin",
            ABI,
            py.parent,
            bcfg,
            dcfg,
            links,
        )

    def mirror(self, **changes):
        return MacMirror(self.root, self.profile, {}, runtime=replace(self.pins, **changes))

    def routes(self, **changes):
        return self.mirror(**changes).routes(CORE, TD, VAULT, self.expected)

    def private(self):
        base = self.home / ".local/share/kiros" / ("runtime-" + BRIDGE)
        self.local(base).mkdir(mode=0o700)
        py = base / "python" / PYTHON / "bin" / ABI
        self.put(py, b"python", 0o700)
        env = base / "source/.venv"
        site = env / "lib" / ABI / "site-packages"
        lock = self.put(base / "source/uv.lock", b"locked")
        self.info["lock_sha256"] = self.active["lock_sha256"] = lock
        release = self.put(self.release / "release.json", self.info)
        active = self.put(self.paths["current"], self.active)
        shutil.copytree(self.local(self.source), self.local(base / "source/src"))
        shutil.copytree(self.local(self.site), self.local(site))
        for folder in (self.source, base / "source/src", site):
            self.put(
                folder / "kirabridge/release-versions.json",
                {"repositories": {"KIROS": CORE, "THREADDESK": TD}},
            )
        self.link(env / "bin/python", py)
        cfg = self.put(
            env / "pyvenv.cfg",
            (
                f"home = {py.parent}\ninclude-system-site-packages = false\n"
                "version_info = 3.11.15\n"
            ).encode(),
        )
        self.local(self.direct / "env/bin" / ABI).unlink()
        self.link(self.direct / "env/bin" / ABI, py)
        self.expected["env/bin/" + ABI][1] = str(py)
        self.expected["env/pyvenv.cfg"][0] = self.put(
            self.direct / "env/pyvenv.cfg",
            (
                f"home = {py.parent}\ninclude-system-site-packages = false\n"
                f"version = 3.11.15\nexecutable = {py}\n"
            ).encode(),
        )
        self.expected[str(self.hook.relative_to(self.direct))][0] = self.put(
            self.hook,
            (
                f"{self.direct}/kiros/src\n{self.direct}/td/src\n"
                f"import site; site.addsitedir('{site}')\n"
            ).encode(),
        )
        pins = PrivatePins(
            BRIDGE,
            active,
            py,
            self.pins.python_sha256,
            ABI,
            inventory(self.local(site)),
            inventory(self.local(self.source)),
            release,
            self.pins.family_sha256,
            py.parent,
            ABI,
            py.parent,
            cfg,
            self.expected["env/pyvenv.cfg"][0],
            {},
            fingerprint(self.local(base)),
            lock,
        )
        plan = MacTransition("", "", CORE, TD, VAULT, self.workspace, self.registry, self.expected)
        return PrivateCLI(self.root, self.profile, {}, runtime=pins), plan

    def test_private_cli_only(self):
        image, plan = self.private()
        self.assertEqual(
            image.verify(plan, self.known),
            {"direct": self.paths["wrapper"], "direct_root": self.direct},
        )
        with self.assertRaisesRegex(ValueError, "other routes"):
            image.routes(CORE, TD, VAULT, self.expected)
        with self.assertRaises(ValueError):
            self.routes()

    def test_private_running_veto(self):
        image, plan = self.private()
        raw = self.put(self.paths["sessions"], [dict(self.row, state="running")])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            image.verify(replace(plan, registry=raw), self.known)
        self.assertEqual(digest(image.read(self.paths["sessions"])), raw)

    def test_private_pins(self):
        image, plan = self.private()
        for change in (
            dict(receipt="0" * 64),
            dict(lock_sha256="0" * 64),
            dict(python=self.python),
            dict(tree_sha256="0" * 64),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                PrivateCLI(
                    self.root, self.profile, {}, runtime=replace(image.runtime, **change)
                ).verify(plan, self.known)
        for change in (dict(registry="0" * 64), dict(workspace="0" * 64), dict(vault="0" * 64)):
            with self.subTest(change=change), self.assertRaises((ValueError, FileNotFoundError)):
                image.verify(replace(plan, **change), self.known)

    def test_private_unsafe_root(self):
        image, plan = self.private()
        self.local(image.base.parent).chmod(0o775)
        with self.assertRaises(ValueError):
            image.verify(plan, self.known)

    def test_private_hook_drift(self):
        image, plan = self.private()
        for change in (b"import site\n", self.local(self.hook).read_bytes() + b"/tmp/extra\n"):
            self.expected[str(self.hook.relative_to(self.direct))][0] = self.put(self.hook, change)
            with self.assertRaisesRegex(ValueError, "unapproved direct"):
                image.verify(plan, self.known)

    def test_private_python_link_escape(self):
        image, plan = self.private()
        self.link(image.base / "python" / PYTHON / "bin/external", self.python)
        pins = replace(image.runtime, tree_sha256=fingerprint(self.local(image.base)))
        with self.assertRaisesRegex(ValueError, "private symlink"):
            PrivateCLI(self.root, self.profile, {}, runtime=pins).verify(plan, self.known)

    def test_private_extra_hook(self):
        image, plan = self.private()
        site = image.base / "source/.venv/lib" / ABI / "site-packages"
        self.put(site / "extra.pth", b"import unknown")
        pins = replace(
            image.runtime,
            tree_sha256=fingerprint(self.local(image.base)),
            site_inventory=inventory(self.local(site)),
        )
        with self.assertRaisesRegex(ValueError, "package hooks"):
            PrivateCLI(self.root, self.profile, {}, runtime=pins).verify(plan, self.known)

    def test_routes(self):
        routes = self.routes()
        self.assertEqual(routes["standalone_cli"], self.env / "bin/kiros")
        self.assertEqual(routes["embedded"], routes["standalone_cli"])
        self.assertEqual(routes["family"], APP)
        self.assertEqual(routes["direct_root"], self.direct)

    def test_stale_app(self):
        self.put(APP / "Contents/MacOS/KirOS", b"old", 0o755)
        with self.assertRaisesRegex(ValueError, "bundle inventory"):
            self.routes()

    def test_policy_drift(self):
        self.put(self.family.parent / "config.toml", b"other")
        with self.assertRaisesRegex(ValueError, "family route"):
            self.routes()

    def test_receipt_extension(self):
        for field in ({"new_key": 1}, {"kiros": TD}, {"release": "/tmp/test"}):
            pin = self.put(self.paths["current"], {**self.active, **field})
            with self.assertRaises(ValueError):
                self.routes(receipt=pin)

    def test_independent_release_pin(self):
        with self.assertRaisesRegex(ValueError, "release pin"):
            self.routes(release_sha256="0" * 64)

    def test_abi(self):
        with self.assertRaises(ValueError):
            self.routes(bridge_abi="python3.12")
        with self.assertRaises(ValueError):
            self.routes(direct_home=self.opt / "bin")
        raw = self.local(self.env / "pyvenv.cfg").read_bytes()
        pin = self.put(self.env / "pyvenv.cfg", raw.replace(b"3.11.15", b"3.12.1"))
        with self.assertRaisesRegex(ValueError, "ABI"):
            self.routes(bridge_cfg_sha256=pin)

    def test_same_file_wrong_home(self):
        pin = self.put(
            self.env / "pyvenv.cfg",
            (
                f"home = {self.python.parent}\n"
                "include-system-site-packages = false\nversion_info = 3.11.15"
            ).encode(),
        )
        with self.assertRaisesRegex(ValueError, "venv binding"):
            self.routes(bridge_cfg_sha256=pin)

    def test_unsafe_ancestors(self):
        for parent in [self.opt.parent, Path("/usr/local/Cellar"), APP.parent]:
            with self.subTest(path=parent):
                self.local(parent).chmod(0o775)
                with self.assertRaises(ValueError):
                    self.routes()
                self.local(parent).chmod(0o755)

    def test_redirect(self):
        self.local(self.opt).unlink()
        self.link(self.opt, "../Cellar/python@3.11/other")
        with self.assertRaisesRegex(ValueError, "Python link"):
            self.routes()

    def test_regular_package_drift(self):
        self.put(self.site / "kirabridge/roles.py", b"other")
        with self.assertRaisesRegex(ValueError, "regular package"):
            self.routes(site_inventory=inventory(self.local(self.site)))

    def test_editable_forbidden(self):
        self.put(self.site / "_editable_impl_kirabridge.pth", b"/wrong")
        with self.assertRaisesRegex(ValueError, "hooks"):
            self.routes(site_inventory=inventory(self.local(self.site)))

    def test_old_dependency_even_when_in_inventory(self):
        pin = self.put(self.hook, self.local(self.hook).read_bytes().replace(b"1-444", b"1-111"))
        self.expected[str(self.hook.relative_to(self.direct))][0] = pin
        with self.assertRaisesRegex(ValueError, "unapproved direct dependency"):
            self.routes()

    def test_keep_orphans(self):
        bad = dict(self.row, id="orphan", team_id="cccccccc-cccc-4ccc-8ccc-cccccccccccc")
        live = dict(self.row, id="still-running", state="running")
        pin = self.put(self.paths["sessions"], [self.row, bad, live])
        m = self.mirror()
        sessions, folders = m.registry(self.known, self.workspace, pin)
        self.assertEqual(
            sessions, {"demo#1": "history", "orphan": "quarantine", "still-running": "blocked"}
        )
        self.assertIn("quarantine", folders.values())
        self.assertEqual(digest(m.read(self.paths["sessions"])), pin)
        self.assertEqual(m.registry({}, self.workspace, pin)[0]["demo#1"], "quarantine")

    def test_binding_and_registry_drift(self):
        m = self.mirror()
        with self.assertRaisesRegex(ValueError, "registry drift"):
            m.registry(self.known, self.workspace, "0" * 64)
        self.known["demo#1"] = (replace(self.profile, host="other"), *self.known["demo#1"][1:])
        self.assertEqual(
            m.registry(self.known, self.workspace, self.registry)[0]["demo#1"], "quarantine"
        )

    def transition(self):
        approved = fingerprint(self.root)
        staged = self.root.parent / "staged"
        shutil.copytree(self.local(self.direct / "env"), staged, symlinks=True)
        self.put(APP / "Contents/MacOS/KirOS", b"old", 0o755)
        self.put(self.hook, b"old dependency")
        return staged, MacTransition(
            fingerprint(self.root),
            approved,
            CORE,
            TD,
            VAULT,
            self.workspace,
            self.registry,
            self.expected,
        )

    def test_replace_and_restore(self):
        staged, plan = self.transition()
        routes = rehearse(self.mirror(), plan, self.known, staged)
        self.assertEqual(routes["app"], APP)
        self.assertEqual(fingerprint(self.root), plan.before)
        self.assertEqual(self.local(self.hook).read_bytes(), b"old dependency")
        self.assertEqual(self.local(APP / "Contents/MacOS/KirOS").read_bytes(), b"old")

    def test_failed_install_keeps_original(self):
        staged, plan = self.transition()
        with self.assertRaisesRegex(ValueError, "unresolved"):
            rehearse(self.mirror(), plan, {}, staged)
        (staged / "extra").write_bytes(b"unexpected")
        with self.assertRaisesRegex(ValueError, "candidate drift"):
            rehearse(self.mirror(), plan, self.known, staged)
        self.assertEqual(fingerprint(self.root), plan.before)

    def test_build_replacement_hook_and_repeat(self):
        _, plan = self.transition()
        for _ in range(2):
            self.assertEqual(rebind_and_rehearse(self.mirror(), plan, self.known)["app"], APP)
            self.assertEqual(fingerprint(self.root), plan.before)

    def test_reject_hook_link(self):
        _, plan = self.transition()
        self.local(self.hook).unlink()
        self.link(self.hook, "other")
        plan = replace(plan, before=fingerprint(self.root))
        with self.assertRaises(ValueError):
            rebind_and_rehearse(self.mirror(), plan, self.known)
        self.assertTrue(self.local(self.hook).is_symlink())

    def test_running_even_with_known_binding(self):
        pin = self.put(self.paths["sessions"], [dict(self.row, state="running")])
        _, plan = self.transition()
        with self.assertRaisesRegex(ValueError, "unresolved"):
            rebind_and_rehearse(self.mirror(), replace(plan, registry=pin), self.known)

    def test_registry_collision(self):
        pin = self.put(self.paths["sessions"], [self.row, dict(self.row, id="DEMO-1")])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.mirror().registry(self.known, self.workspace, pin)

    def test_family_shadow(self):
        self.put(self.home / "Applications/KirOS.app/Contents/MacOS/KirOS")
        with self.assertRaisesRegex(ValueError, "shadow"):
            self.routes()

    def test_different_packaged_core(self):
        self.put(self.site / "kiros/launcher.py", b"unexpected")
        with self.assertRaisesRegex(ValueError, "core differs"):
            self.routes(site_inventory=inventory(self.local(self.site)))

    def test_wrong_direct_launcher_even_with_pin(self):
        path = self.direct / "env/bin/kiros"
        pin = self.put(path, self.local(path).read_bytes() + b"other\n", 0o700)
        self.expected["env/bin/kiros"][0] = pin
        with self.assertRaisesRegex(ValueError, "direct launcher"):
            self.routes()
