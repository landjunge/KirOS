import json
import os
import plistlib
import runpy
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

# The installed CLI deliberately does not ship the offline review scripts.
# Resolve this checkout, independent of pytest's entry point or working directory.
layout = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/kiros_layout.py"))
Mirror, Profile, digest = layout["Mirror"], layout["Profile"], layout["digest"]

A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
M = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
N = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
BRIDGE = "5" * 40
CORE = "8" * 40
TD = "b" * 40


class Layout(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home = Path("/home/test")
        self.profile = Profile("debian", "fixture", os.getuid(), self.home)
        self.paths = self.profile.paths({})
        self.put(
            self.paths["workspace"],
            {
                "version": 1,
                "workspace": {
                    "selectedTeamID": A,
                    "teams": [
                        {"id": A, "members": [{"id": M.upper()}]},
                        {"id": B, "members": [{"id": N}]},
                    ],
                },
            },
        )
        self.put(self.paths["direct"], b"not for export")
        self.row = dict(
            id="demo#1",
            owner="python",
            team_id=A,
            member_id=M,
            generation="g",
            origin={"host": "fixture"},
            state="ended",
            pid=123,
            started=10,
            cli="demo",
        )
        self.put(self.paths["sessions"], [self.row])
        self.local(self.paths["state"]).chmod(0o700)
        self.put(self.paths["legacy"] / A / "old/result", b"old")
        self.put(self.paths["teams"] / B / "other", b"other")
        self.known = {
            "demo#1": (self.profile, A, M, "python", {"host": "fixture"}, "g", 123, 10, "demo")
        }
        self.m = Mirror(self.root, self.profile, {})
        self.release = self.paths["current"].parent / "packages" / BRIDGE
        self.info = dict(
            release=str(self.release),
            commit=BRIDGE,
            kiros=CORE,
            kiros_launcher_sha256=digest(b"launcher"),
        )
        self.put(self.release / ".venv/bin/kiros", b"launcher", 0o700)
        self.pin = digest(self.put(self.paths["current"], self.info).read_bytes())

    def local(self, path):
        return self.root / path.relative_to("/")

    def put(self, path, data, mode=0o600):
        p = self.local(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
        p.chmod(mode)
        return p

    def test_debian(self):
        env = {"XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}
        self.assertEqual(self.profile.paths(env)["ipc"], Path(env["XDG_RUNTIME_DIR"]) / "kiros")
        self.assertEqual(self.paths["database"], self.release.parents[1] / "data/bridge.sqlite3")
        self.assertEqual(self.m.release(BRIDGE, CORE, self.pin), self.release)
        for key in ["KIROS_RUNTIME_DIR", "KIROS_WORKSPACE_FILE", "HOME", "XDG_STATE_HOME"]:
            with self.assertRaises(ValueError):
                self.profile.paths({key: "/tmp/other"})

    def test_observer(self):
        self.put(Path("/usr/bin/python3"), b"py", 0o755)
        link = self.local(self.release / ".venv/bin/python")
        link.symlink_to("/usr/bin/python3")
        unit = self.m.observer(BRIDGE, CORE, self.pin, digest(b"py"))
        self.assertIn(f"ExecStart={self.release}/.venv/bin/python -B observe.py", unit)
        self.assertIn("UMask=0077", unit)
        self.assertNotIn("rc91", unit)
        self.assertIn("NoNewPrivileges=yes", unit)
        with self.assertRaises(ValueError):
            self.m.observer(BRIDGE, CORE, self.pin, digest(b"old"))
        link.unlink()
        old = self.home / ".config/kirabridge/releases/rc91/.venv/bin/python"
        self.put(old, b"py", 0o755)
        link.symlink_to(old)
        with self.assertRaises(ValueError):
            self.m.observer(BRIDGE, CORE, self.pin, digest(b"py"))
        link.unlink()
        link.symlink_to("python")
        with self.assertRaises(ValueError):
            self.m.observer(BRIDGE, CORE, self.pin, digest(b"py"))

    def test_old_release(self):
        self.info["release"] = str(self.home / ".config/kirabridge/releases/0.8.0rc91-old")
        pin = digest(self.put(self.paths["current"], self.info).read_bytes())
        for h in [self.pin, pin]:
            with self.assertRaises(ValueError):
                self.m.release(BRIDGE, CORE, h)

    def test_mac(self):
        h = Path("/Users/demo")
        profile = Profile("mac", "second", os.getuid(), h)
        for a, b in [
            (".config/kirabridge", "config"),
            (".local/share/kirabridge", "runtime"),
            ("Library/Application Support/KiraBridge Family", "app-support/KiraBridge Family"),
        ]:
            dest = h / "KiraBridge/LocalData" / b
            self.local(dest).mkdir(parents=True)
            alias = self.local(h / a)
            alias.parent.mkdir(parents=True)
            alias.symlink_to(dest)
        m = Mirror(self.root, profile, {})
        self.assertEqual(
            m.paths["workspace"], h / "KiraBridge/LocalData/config/kiros-workspace.json"
        )
        current = m.paths["current"]
        release = current.parent / "releases" / ("0.8.0rc110-" + BRIDGE[:12])
        self.put(release / "source/.venv/bin/kiros", b"launcher", 0o700)
        files = {}
        app = Path("/Applications/KirOS.app")
        plist = plistlib.dumps(
            dict(
                CFBundleIdentifier="de.netzwerkpunkt.kiros",
                CFBundleExecutable="KirOS",
                KiraBridgeSourceCommit=BRIDGE,
            )
        )
        for name, value in [("Contents/Info.plist", plist), ("Contents/MacOS/KirOS", b"binary")]:
            key = "native/KirOS.app/" + name
            files[key] = digest(value)
            self.put(release / key, value, 0o755)
            self.put(app / name, value, 0o755)
        self.info.update(
            version="0.8.0rc110",
            release=str(release),
            files=files,
            native_apps={"kiros": {"binary_sha256": digest(b"binary")}},
        )
        pin = digest(self.put(current, self.info).read_bytes())
        self.put(release / "release.json", self.info)
        self.assertEqual(m.release(BRIDGE, CORE, pin), release)
        self.put(app / "Contents/MacOS/KirOS", b"old", 0o755)
        with self.assertRaises(ValueError):
            m.release(BRIDGE, CORE, pin)
        alias.unlink()
        alias.symlink_to(h)
        with self.assertRaises(ValueError):
            Mirror(self.root, profile, {})

    def test_variant_and_inventory(self):
        vault = digest(b"local")
        root = self.home / ".local/share/kiros" / f"direct-{CORE[:12]}-{TD[:12]}-vault-{vault[:12]}"
        self.put(root / "release.json", dict(kiros=CORE, threaddesk=TD, local_vault_sha256=vault))
        module = "kiros/src/kiros/vault_request.py"
        self.put(root / module, b"local")
        line = f"{vault}  {module}\n".encode()
        self.put(root / "SHA256SUMS", line)
        self.put(root / "env/bin/python", b"python", 0o700)
        self.put(root / "env/bin/kiros", f"exec {root}/env/bin/python -I -B demo".encode(), 0o700)
        self.put(
            root / "env/lib/python3.11/site-packages/kiros-direct.pth",
            f"{root}/kiros/src\n{root}/td/src\n".encode(),
        )
        self.put(
            self.paths["wrapper"], f'#!/bin/sh\nexec "{root}/env/bin/kiros" "$@"\n'.encode(), 0o700
        )
        self.put(
            self.home / ".config/kirabridge/bin/kiros", self.m.read(self.paths["wrapper"]), 0o700
        )
        expected = self.m.inventory(root)
        self.assertEqual(self.m.direct_package(CORE, TD, vault, expected), root)
        self.put(root / "SHA256SUMS", line * 2)
        with self.assertRaises(ValueError):
            self.m.direct_package(CORE, TD, vault, self.m.inventory(root))
        self.put(root / "SHA256SUMS", line)
        self.put(root / "extra.py", b"unexpected")
        with self.assertRaises(ValueError):
            self.m.direct_package(CORE, TD, vault, expected)

    def test_history(self):
        rows, plan = self.m.review(self.known)
        self.assertEqual(rows["demo#1"], "history")
        self.assertEqual(plan, {A: "legacy", B: "teams"})
        for key, value in [("generation", "old"), ("team_id", B), ("member_id", N), ("pid", 888)]:
            self.put(self.paths["sessions"], [dict(self.row, **{key: value})])
            self.assertEqual(self.m.review(self.known)[0]["demo#1"], "quarantine")

    def test_stale(self):
        for pid in (None, 123):
            self.put(self.paths["sessions"], [dict(self.row, state="running", pid=pid)])
            with self.assertRaises(ValueError):
                self.m.backup(A, M, self.known)

    def test_conflict(self):
        self.local(self.paths["teams"] / A).mkdir()
        self.put(self.paths["legacy"] / M / "old", b"x")
        self.assertEqual(self.m.review({})[1], {A: "conflict", B: "teams", M: "quarantine"})
        with self.assertRaises(ValueError):
            self.m.backup(A, M, self.known)

    def test_untrusted_mirror_root(self):
        alias = self.root / "alias"
        alias.symlink_to(self.root)
        with self.assertRaises(ValueError):
            Mirror(alias, self.profile, {})
        self.root.chmod(0o755)
        with self.assertRaises(ValueError):
            Mirror(self.root, self.profile, {})

    def test_ownership(self):
        self.local(self.paths["workspace"]).chmod(0o644)
        with self.assertRaises(ValueError):
            self.m.review({})
        with self.assertRaises(ValueError):
            Mirror(self.root, replace(self.profile, uid=os.getuid() + 1), {})
        self.local(self.paths["workspace"]).unlink()
        self.local(self.paths["workspace"]).symlink_to(self.local(self.paths["direct"]))
        with self.assertRaises(ValueError):
            self.m.review({})

    def test_ambiguous_session_ids_block_review_and_backup(self):
        for ids in (["demo#1", "DEMO-1"], ["Straße#2", "STRASSE-2"], [""], [7], [None]):
            with self.subTest(ids=ids):
                self.put(self.paths["sessions"], [dict(self.row, id=key) for key in ids])
                with self.assertRaises(ValueError):
                    self.m.review(self.known)
                with self.assertRaises(ValueError):
                    self.m.backup(A, M, self.known)

    def test_invalid_registry_structure_and_size(self):
        for invalid in ({}, [{}], [None], b"[]" + b" " * (2 * 1024 * 1024)):
            self.put(self.paths["sessions"], invalid)
            with self.assertRaises(ValueError):
                self.m.review(self.known)

    def test_valid_session_ids_keep_original_spelling(self):
        ids = ["demo#1", "DEMO-2"]
        rows = [dict(self.row, id=key) for key in ids]
        self.put(self.paths["sessions"], rows)
        sessions, _ = self.m.review(self.known)
        self.assertEqual(list(sessions), ids)
        self.assertEqual(sessions["demo#1"], "history")
        self.assertEqual(sessions["DEMO-2"], "quarantine")
        self.assertEqual(json.loads(self.m.backup(A, M, self.known).history), rows)

    def test_runtime_and_duplicate(self):
        self.put(self.paths["sessions"], [self.row, self.row])
        with self.assertRaises(ValueError):
            self.m.review(self.known)
        self.put(self.paths["sessions"], [])
        self.local(self.paths["ipc"]).symlink_to(self.local(self.paths["state"]))
        with self.assertRaises(ValueError):
            self.m.review(self.known)

    def test_recovery(self):
        self.local(self.paths["legacy"] / A / "empty").mkdir()
        snap = self.m.backup(A, M, self.known)
        pin = snap.fingerprint()
        self.put(self.paths["legacy"] / A / "old/result", b"new")
        stage = snap.recover(self.root, self.profile, A, M, pin)
        self.assertTrue((stage / "results/empty").is_dir())
        self.assertEqual((stage / "results/old/result").read_bytes(), b"old")
        self.assertEqual(self.m.read(self.paths["legacy"] / A / "old/result"), b"new")
        self.assertEqual(
            {p.name for p in stage.rglob("*") if p.is_file()},
            {"workspace.archived", "sessions.archived", "result"},
        )
        self.assertNotEqual(stage, snap.recover(self.root, self.profile, A, M, pin))
        for p, t, m in [
            (replace(self.profile, host="other"), A, M),
            (self.profile, B, N),
            (self.profile, A, N),
        ]:
            with self.assertRaises(ValueError):
                snap.recover(self.root, p, t, m, pin)
        with self.assertRaises(ValueError):
            replace(snap, history=b"x").recover(self.root, self.profile, A, M, pin)
        with self.assertRaises(ValueError):
            self.m.backup(A, N, self.known)

    def test_failed_restore(self):
        snap = self.m.backup(A, M, self.known)
        bad = replace(snap, results=(("../escape", b"x"),))
        with self.assertRaises(ValueError):
            bad.recover(self.root, self.profile, A, M, bad.fingerprint())
        with patch.object(Path, "read_bytes", return_value=b"changed"):
            with self.assertRaises(ValueError):
                snap.recover(self.root, self.profile, A, M, snap.fingerprint())
        self.assertFalse(list(self.root.glob("kiros-review-*")))
