"""Debian management for one existing KirOS role. Does not issue sessions."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from identity import verify, work
from runtime import ROOT, require

UNIT = "kiros-hausmeister-observe"


def ctl(*args):
    return subprocess.check_output(["systemctl", "--user", *args], text=True, timeout=90).strip()


def main():
    ap = argparse.ArgumentParser(description="KirOS · Eigenständiger Hausmeister auf Debian")
    ap.add_argument(
        "action",
        choices=[
            "status",
            "history",
            "pause",
            "activate",
            "check",
            "install-profile",
            "offer",
            "withdraw",
        ],
    )
    action = ap.parse_args().action
    cfg = json.loads((work / "hausmeister-profile.json").read_text())
    timer = UNIT + ".timer"
    permission = work / "approve-direct-review"
    if action in ("pause", "withdraw"):
        permission.unlink(missing_ok=True)
    if action == "pause":
        ctl("disable", "--now", timer)
        print("paused")
        return
    if action == "history":
        for f in sorted((work / "observations").glob("*.json"))[-30:]:
            print(f.read_text())
        return
    binding = verify()
    require(
        binding and binding["role"] == cfg["role"] and binding["session_id"] == cfg["session"],
        "session",
    )
    profile = "tollgate-review"
    settings = ROOT / profile / "profile.json"
    if action == "install-profile":
        require(not settings.exists(), "existing_profile")
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("runtime.py")),
                "setup",
                "--profile",
                profile,
                "--app",
                "TollGate",
                "--kind",
                "vault",
                "--account",
                cfg["account_id"],
                "--model",
                cfg["model"],
                "--at",
                "03:05",
            ],
            check=True,
        )
    if action == "activate":
        ctl("enable", "--now", timer)
    if action == "check":
        ctl("start", UNIT + ".service")
    current = json.loads(settings.read_text()) if settings.exists() else {}
    if action == "offer":
        require(
            current["kind"] == "vault"
            and current["account"] == cfg["account_id"]
            and current["model"] == cfg["model"]
            and ctl("show", timer, "-p", "ActiveState", "--value") == "active",
            "binding",
        )
        permission.touch(mode=0o600)
    last = max((work / "observations").glob("*.json"), default=None)
    print(
        json.dumps(
            dict(
                role=binding,
                observer=ctl("show", timer, "-p", "ActiveState", "--value"),
                timer_enabled=ctl("show", timer, "-p", "UnitFileState", "--value"),
                next=ctl("show", timer, "-p", "NextElapseUSecRealtime", "--value"),
                last_run=ctl("show", UNIT + ".service", "-p", "Result", "--value"),
                latest=json.loads(last.read_text()) if last else None,
                model_profile=current,
                billing="direct_4allpass_required",
                offers=permission.is_file(),
                budget_reference=cfg["workflow"],
                configured_limit_microusd=cfg["limit_microusd"],
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
