import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROGRAM = Path(__file__).with_name("runtime.py")


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.adapter = self.home / "quota"
        self.fixture()

    def fixture(self, quota=1, paid=False):
        self.adapter.write_text(f"""#!{sys.executable}
import json,sys,pathlib
q=json.load(sys.stdin)
if q['action']=='probe':
 print(json.dumps(dict(available=True,model=q['profile']['model'],scope='read-only',quota_remaining={quota},paid_fallback={paid},billing='quota')))
else:
 with pathlib.Path('calls').open('a') as f:print(q['job'],file=f)
 print(json.dumps(dict(job=q['job'],billing='quota',api_usd=0,answer='fixture')))
""")
        self.adapter.chmod(0o700)

    def command(self, *args, ok=True):
        r = subprocess.run(
            [sys.executable, str(PROGRAM), *map(str, args)],
            env={"HOME": str(self.home)},
            cwd=self.home,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(r.returncode, 0 if ok else 2, r.stderr)
        return r.stdout

    def cloud(self):
        self.command(
            "setup",
            "--kind",
            "cloud",
            "--model",
            "fixture",
            "--app",
            "KirOS",
            "--adapter",
            self.adapter,
        )

    def test_cloud_once(self):
        self.cloud()
        self.command("activate")
        self.command("run", "--event", "proof")
        self.command("run", "--event", "proof")
        self.assertEqual((self.home / "calls").read_text().splitlines(), ["default-proof"])
        self.command("pause")
        self.command("run", "--event", "second", ok=False)
        self.command("setup", "--kind", "local", "--model", "llama3.2:1b")
        self.assertEqual(json.loads(self.command("history"))["model"], "fixture")
        self.assertEqual(json.loads(self.command("status"))["app"], "KirOS")

    def test_quota(self):
        for amount, paid in [(0, False), (1, True)]:
            self.fixture(amount, paid)
            self.cloud()
            self.command("activate", ok=False)
        self.assertFalse((self.home / "calls").exists())

    def test_changed_adapter(self):
        self.cloud()
        self.fixture(2)
        self.command("test", ok=False)

    def test_no_paid_alternative(self):
        self.command(
            "setup",
            "--kind",
            "vault",
            "--app",
            "TollGate",
            "--account",
            "example",
            "--model",
            "deepseek/deepseek-v4.1-flash",
        )
        self.command("activate", ok=False)
        self.command(
            "setup",
            "--kind",
            "vault",
            "--account",
            "example",
            "--model",
            "example",
            "--adapter",
            self.adapter,
            ok=False,
        )

    def test_no_cloud_timer(self):
        self.command(
            "setup",
            "--kind",
            "cloud",
            "--model",
            "fixture",
            "--app",
            "KirOS",
            "--adapter",
            self.adapter,
            "--at",
            "01:02",
            ok=False,
        )


if __name__ == "__main__":
    enabled = Path.home() / ".local/state/kiros/housekeeper/.storage-v1/enabled"
    if sys.argv[1:] == ["--storage"] or (len(sys.argv) == 1 and enabled.is_file()):
        from storage_test_job import run

        run()
    else:
        unittest.main()
