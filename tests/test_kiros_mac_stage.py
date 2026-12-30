"""Synthetic archives only. No package manager, product process or network."""

import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from scripts.kiros_layout import digest
    from scripts.kiros_mac_stage import _payload, _python, _seal
finally:
    sys.path.pop(0)


def archive(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as tar:
        for name, body in files.items():
            entry = tarfile.TarInfo(name)
            if isinstance(body, str):
                entry.type = tarfile.SYMTYPE
                entry.linkname = body
                tar.addfile(entry)
            else:
                entry.size = len(body)
                tar.addfile(entry, io.BytesIO(body))
    return stream.getvalue()


class StageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.files = dict.fromkeys(
            [
                "wheel/b.whl",
                "kiros/k.whl",
                "tollgate/t.whl",
                "payload/pyproject.toml",
                "payload/uv.lock",
                "payload/src/kirabridge/example.py",
            ],
            b"data",
        )
        self.info = dict(
            commit="b",
            wheel="wheel/b.whl",
            kiros=dict(commit="k", wheel="kiros/k.whl"),
            tollgate=dict(wheel="tollgate/t.whl"),
            threaddesk="t",
            files={name: digest(body) for name, body in self.files.items()},
        )

    def package(self):
        files = {"KiraBridge/" + name: body for name, body in self.files.items()}
        files["KiraBridge/release.json"] = json.dumps(self.info).encode()
        files["KiraBridge/internal"] = b"excluded"
        return archive(files)

    def test_selected_files(self):
        wheels = _payload(self.root, self.package(), "b", "k", "t")
        self.assertEqual(len(wheels), 3)
        self.assertEqual((self.root / "source/uv.lock").read_bytes(), b"data")
        self.assertFalse((self.root / "internal").exists())
        with self.assertRaises(FileExistsError):
            _payload(self.root, self.package(), "b", "k", "t")

    def test_bad_pins(self):
        with self.assertRaisesRegex(ValueError, "package commits"):
            _payload(self.root, self.package(), "b", "k", "other")
        self.files["wheel/b.whl"] = b"tamper"
        with self.assertRaisesRegex(ValueError, "package hash"):
            _payload(self.root, self.package(), "b", "k", "t")

    def test_missing_lock(self):
        del self.info["files"]["payload/uv.lock"]
        with self.assertRaisesRegex(ValueError, "locked project"):
            _payload(self.root, self.package(), "b", "k", "t")

    def test_unsafe_python(self):
        for name, body in [("python/../outside", b"x"), ("python/bin/python", "../../other")]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                _python(self.root, archive({name: body}))

    def test_private_lock(self):
        lock = self.root / "source/.venv/.lock"
        lock.parent.mkdir(parents=True)
        lock.touch()
        lock.chmod(0o666)
        _seal(self.root)
        self.assertEqual(lock.stat().st_mode & 0o777, 0o600)
        os.link(lock, self.root / "alias")
        with self.assertRaisesRegex(ValueError, "uv lock"):
            _seal(self.root)
