"""One authenticated KirOS turn for today's owner-enabled observation."""

import asyncio
import contextlib
import io
import json
import os
import sys
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from identity import c, verify, work
from runtime import ROOT, require, store

from kiros import cli

MODEL = "deepseek/deepseek-v4.1-flash"


def offer(day):
    p = json.loads((ROOT / "tollgate-review/profile.json").read_text())
    cfg = json.loads((work / "hausmeister-profile.json").read_text())
    require(
        p["kind"] == "vault"
        and p["billing"] == "api"
        and p["account"] == cfg["account_id"]
        and p["model"] == cfg["model"] == MODEL
        and p["app"] == "TollGate"
        and p["scope"] == "read-only"
        and p["cap"] == 500,
        "binding",
    )
    if not (work / "approve-direct-review").is_file():
        return None
    latest = max((work / "observations").glob("*.json"), default=None)
    if not latest:
        return None
    report = json.loads(latest.read_text())
    when = datetime.fromisoformat(report["at"]).astimezone(ZoneInfo("Europe/Berlin"))
    if when.strftime("%Y%m%d") != day or type(report["difference"]) is not bool:
        return None
    role = verify()
    require(
        report["session"] == cfg["session"] == role["session_id"]
        and role["role"] == "housekeeper"
        and report["model"] == MODEL,
        "session",
    )
    return role, report["difference"]


def run():
    os.umask(0o077)
    day = datetime.now(ZoneInfo("Europe/Berlin")).strftime("%Y%m%d")
    order = "housekeeper-" + day
    path = work / (order + ".receipt")
    proposal = offer(day)
    if not proposal or path.exists():
        print(json.dumps({"state": "idle"}), flush=True)
        return
    assignment, diff = proposal
    text = "Preise weichen ab." if diff else "Preise stimmen überein."
    prompt = (
        "TollGate-Katalogvergleich. "
        + text
        + " Antworte in einem deutschen Satz mit der nächsten Prüfung. Keine Änderung."
    )
    tid = cli.order_task_id(order, "local")

    class VaultTransport:
        def __init__(self, **kw):
            self.pool = c.MCPClientPool(**kw)
            self.auth = False

        async def __aenter__(self):
            await self.pool.__aenter__()
            return self

        async def __aexit__(self, *args):
            return await self.pool.__aexit__(*args)

        async def connect(self, peer):
            await self.pool.connect(peer)

        async def call(self, server, tool, args):
            require(server == "daemon", "route")
            if tool == "session_whoami":
                r = await self.pool.call(server, tool, args)
                w = c._structured(r)
                self.auth = (
                    w.get("session") == assignment["session_id"] and w.get("principal") == "local"
                )
                return r
            expected = c.turn_request(
                "openrouter",
                prompt,
                cwd=str(work),
                timeout=cli.TURN_TIMEOUT,
                model=MODEL,
                task_id=tid,
                housekeeper_order=order,
            )
            require(tool == "task_request" and self.auth and args == expected, "scope")
            self.auth = False
            message = dict(assignment=assignment, difference=diff, **args)
            print(json.dumps(message), file=sys.__stdout__, flush=True)
            result = json.loads(await asyncio.to_thread(sys.stdin.readline, 8192))
            ev = result["result"]["evidence"]
            require(
                result["id"] == tid
                and result["state"] == "completed"
                and ev["selected_model"] == MODEL
                and ev["tollgate"]["decision"] == "SETTLED",
                "receipt",
            )
            store(work / (order + ".request"), message)
            store(work / (order + ".result"), result)
            return SimpleNamespace(structuredContent=result)

    runtime = cli.Runtime(dict(principal="local", pool_factory=VaultTransport), "openrouter")
    runtime.select_api(
        c.Engine("openrouter", MODEL, (c.Model(MODEL, True, False, ("0.05", "0.24")),), ())
    )
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = cli._run_order(order, cli.Session(model=MODEL), prompt, runtime, (), None, True)
    receipt = json.loads(output.getvalue())
    require(code == 0 and receipt["task_id"] == tid and receipt["success"], "incomplete")
    store(path, receipt)
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    run()
