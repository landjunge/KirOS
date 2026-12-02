"""Isolated probe of the KirOS Codex host against a real `codex app-server` (stdio).

Usage: python scripts/codex_host_probe.py CODEX_EXECUTABLE EMPTY_FOLDER SESSION_ID

Own work folder and ledger, harmless tasks; never the managed daemon or another
Codex session. Every turn/start KirOS sends is counted. Cases: A end then duplicate,
B duplicate during the turn, E second task while busy, C lost turn/start answer,
D process abort before the end, A again after the process ended.
"""

import asyncio
import json
import sys
import time
from pathlib import Path

from kiros import codex_host
from kiros.codex_host import AppServer, CodexHost, Ledger

CODEX, ROOT, SESSION = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
WORK = ROOT / "work"
WORK.mkdir(parents=True, exist_ok=True)
report = {"work": str(WORK), "session": SESSION, "cases": {}}
sent = []


async def start():
    server = await AppServer.start(CODEX, WORK)
    original = server.call

    async def counted(method, params, timeout=None):
        if method == "turn/start":
            sent.append(params.get("clientUserMessageId"))
        return await original(method, params, timeout)

    server.call = counted
    return server


def short(record):
    keys = ("state", "reason", "turn_id", "answer", "generation", "thread_id", "session")
    return {key: record.get(key) for key in keys}


async def main():
    ledger = Ledger(ROOT / "state" / "codex-host.sqlite3")
    cases = report["cases"]

    server = await start()
    host = await CodexHost.open(server, ledger, WORK, session=SESSION)
    report["generation_1"] = {
        "pid": server.pid,
        "generation": host.generation,
        "thread": host.thread_id,
    }

    # A: one task, then duplicate after the proved end
    body = "Antworte nur mit dem Wort EINS."
    await host.submit("probe-a", body)
    done = await host.wait("probe-a", timeout=240)
    dup = await host.submit("probe-a", body)
    cases["A_end_then_duplicate"] = {"done": short(done), "duplicate": short(dup)}

    # B: duplicate during the turn
    body_b = "Nenne drei Farben, je eine pro Zeile, sonst nichts."
    first = await host.submit("probe-b", body_b)
    during = await host.submit("probe-b", body_b)
    try:
        await host.submit("probe-e", "Antworte nur mit FUENF.")
        busy = "NOT refused"
    except Exception as error:  # KirosError codex.busy
        busy = getattr(error, "key", repr(error))
    done_b = await host.wait("probe-b", timeout=240)
    cases["B_duplicate_during_turn"] = {
        "first": short(first),
        "during": short(during),
        "done": short(done_b),
    }
    cases["E_second_task_while_busy"] = {
        "refusal": busy,
        "record_created": ledger.get("probe-e") is not None,
    }

    # C: lost turn/start answer while the process keeps running
    body_c = "Antworte nur mit dem Wort DREI."
    codex_host.RPC_TIMEOUT = 0.0005
    try:
        await host.submit("probe-c", body_c)
        lost = "answer arrived in time"
    except TimeoutError:
        lost = "turn/start answer treated as lost"
    finally:
        codex_host.RPC_TIMEOUT = 30.0
    after_loss = short(ledger.get("probe-c"))
    again = await host.submit("probe-c", body_c)
    done_c = await host.wait("probe-c", timeout=240)
    cases["C_lost_start_answer"] = {
        "note": lost,
        "right_after": after_loss,
        "redelivery": short(again),
        "done": short(done_c),
    }

    # D: process abort before the end
    body_d = "Schreibe die Zahlen von 1 bis 40 als Wörter, eine pro Zeile."
    await host.submit("probe-d", body_d)
    await asyncio.sleep(1.0)
    server.process.kill()
    aborted = await host.wait("probe-d", timeout=30)
    await server.close()
    server = await start()
    later = await CodexHost.open(server, ledger, WORK, session=SESSION)
    report["generation_2"] = {"pid": server.pid, "generation": later.generation}
    redelivered = await later.submit("probe-d", body_d)
    stored_a = await later.submit("probe-a", body)  # verified result survives the process
    cases["D_abort_before_end"] = {
        "after_abort": short(aborted),
        "redelivery_new_process": short(redelivered),
    }
    cases["A_after_process_end"] = short(stored_a)
    await server.close()

    report["turn_start_sent"] = {
        task: sent.count(task) for task in ("probe-a", "probe-b", "probe-c", "probe-d", "probe-e")
    }


started = time.time()
asyncio.run(main())
report["seconds"] = round(time.time() - started, 1)
print(json.dumps(report, ensure_ascii=False, indent=1))
