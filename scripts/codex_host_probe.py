"""Isolated probe of the KirOS Codex host against a real `codex app-server` (stdio).

Usage: python scripts/codex_host_probe.py CODEX_EXECUTABLE EMPTY_FOLDER SESSION_ID [COUNT_FILE]

COUNT_FILE is optional: a JSON file the server itself writes with integer turn_starts
and per-task integer counts in by_client,
e.g. the fake app-server's --state file. Only with it is the turn/start count reconciled
against an independent count; without it the report states that the count is the probe's
own (evidence_scope) and claims nothing more.

Own work folder and ledger, harmless tasks; never the managed daemon or another
Codex session. Every turn/start KirOS sends is counted. Cases: A end then duplicate,
B duplicate during the turn, E second task while busy, C lost turn/start answer,
D process abort before the end, A again after the process ended.

The exit status is 0 only if every case shows its expected result, each child process
was read to its end, and the final ledger state (read again after all processes closed)
and the turn/start count agree with the cases. Missing evidence or a wrong turn count
is a failure (exit status 1, listed under "problems").
"""

import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

from kiros import codex_host
from kiros.codex_host import AppServer, CodexHost, Ledger

TASKS = ("probe-a", "probe-b", "probe-c", "probe-d", "probe-e")
EXPECTED_TURN_STARTS = {"probe-a": 1, "probe-b": 1, "probe-c": 1, "probe-d": 1, "probe-e": 0}
EXPECTED_FINAL = {
    "probe-a": "completed",
    "probe-b": "completed",
    "probe-c": "completed",
    "probe-d": "unknown",
    "probe-e": None,
}
LOST_NOTE = "turn/start answer treated as lost"


def short(record):
    keys = ("task_id", "state", "reason", "turn_id", "answer", "generation", "thread_id", "session")
    return {key: (record or {}).get(key) for key in keys}


async def run(codex: str, root: Path, session: str, count_file: Path | None = None) -> dict:
    work = root / "work"
    work.mkdir(parents=True, exist_ok=True)
    report = {"work": str(work), "session": session, "cases": {}}
    sent: list[str | None] = []
    drained: list[bool] = []

    async def start():
        server = await AppServer.start(codex, work)
        original = server.call

        async def counted(method, params, timeout=None):
            if method == "turn/start":
                sent.append(params.get("clientUserMessageId"))
            return await original(method, params, timeout)

        server.call = counted
        return server

    ledger_path = root / "state" / "codex-host.sqlite3"
    ledger = Ledger(ledger_path)
    cases = report["cases"]
    server = None
    try:
        server = await start()
        host = await CodexHost.open(server, ledger, work, session=session)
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

        # B: duplicate during the turn, and a second task while the thread is busy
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
        original_timeout = codex_host.RPC_TIMEOUT
        codex_host.RPC_TIMEOUT = 0.0005
        try:
            await host.submit("probe-c", body_c)
            lost = "answer arrived in time"
        except TimeoutError:
            lost = LOST_NOTE
        finally:
            codex_host.RPC_TIMEOUT = original_timeout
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
        drained.append(await server.close())
        server = await start()
        later = await CodexHost.open(server, ledger, work, session=session)
        report["generation_2"] = {
            "pid": server.pid,
            "generation": later.generation,
            "thread": later.thread_id,
        }
        redelivered = await later.submit("probe-d", body_d)
        stored_a = await later.submit("probe-a", body)  # verified result survives the process
        cases["D_abort_before_end"] = {
            "after_abort": short(aborted),
            "redelivery_new_process": short(redelivered),
        }
        cases["A_after_process_end"] = short(stored_a)
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {str(error)[:200]}"
    finally:
        if server is not None:
            try:
                drained.append(await server.close())
            except Exception as error:
                report.setdefault("error", f"close: {type(error).__name__}: {str(error)[:200]}")
                drained.append(False)
        ledger.db.close()

    # Only now, with every process output read to its end, the final state counts.
    report["closed_cleanly"] = len(drained) == 2 and all(drained)
    report["turn_start_sent"] = turn_counts(Counter(sent))
    report["turn_start_sent_total"] = len(sent)
    report["evidence_scope"] = "probe-counted turn/start only (no independent count)"
    if count_file is not None:
        report["evidence_scope"] = "turn/start count compared with the server's own count"
        independent = read_independent(count_file)
        report["independent_turn_starts"] = independent["by_client"] if independent else None
        report["independent_turn_starts_total"] = (
            independent["turn_starts"] if independent else None
        )
    final = Ledger(ledger_path)
    try:
        report["final_state"] = {task: short(final.get(task)) for task in TASKS}
    finally:
        final.db.close()
    return report


def turn_counts(counts: dict) -> dict:
    """Supply only the expected zero count, retaining every observed ID."""
    return {"probe-e": 0, **counts}


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("duplicate key in server count file")
    return values


def read_independent(path: Path) -> dict | None:
    """Read both server counts and retain unexpected IDs for validation."""
    try:
        state = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
        by_client = state.get("by_client")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(by_client, dict):
        return None
    return {"by_client": turn_counts(by_client), "turn_starts": state.get("turn_starts")}


def check(report: dict) -> list[str]:
    """Every deviation from the expected proof; an empty list means all cases are proved."""
    problems: list[str] = []
    if report.get("error"):
        problems.append(f"run aborted: {report['error']}")

    def need(ok, text):
        if not ok:
            problems.append(text)

    def block(source, name):
        value = source.get(name) if isinstance(source, dict) else None
        if not isinstance(value, dict):
            problems.append(f"{name}: no evidence")
            return {}
        return value

    def completed(record, label):
        need(record.get("state") == "completed", f"{label}: state {record.get('state')!r}")
        need(bool(record.get("turn_id")), f"{label}: no turn id")
        answer = record.get("answer")
        need(isinstance(answer, str) and bool(answer.strip()), f"{label}: no answer")

    def counts_match(counts, total, label):
        need(
            isinstance(counts, dict)
            and all(type(value) is int for value in counts.values())
            and counts == EXPECTED_TURN_STARTS,
            f"{label} {counts!r}, expected {EXPECTED_TURN_STARTS!r} with integer counts",
        )
        expected_total = sum(EXPECTED_TURN_STARTS.values())
        need(
            type(total) is int and total == expected_total,
            f"{label} total {total!r}, expected integer {expected_total}",
        )

    cases = report.get("cases") if isinstance(report.get("cases"), dict) else {}

    a = block(cases, "A_end_then_duplicate")
    a_done, a_dup = block(a, "done"), block(a, "duplicate")
    completed(a_done, "A done")
    completed(a_dup, "A duplicate")
    need(
        a_done.get("answer") == a_dup.get("answer")
        and a_done.get("turn_id") == a_dup.get("turn_id"),
        "A: the duplicate is not the stored result of the same turn",
    )

    b = block(cases, "B_duplicate_during_turn")
    b_done = block(b, "done")
    completed(b_done, "B done")
    need(
        block(b, "first").get("turn_id")
        == block(b, "during").get("turn_id")
        == b_done.get("turn_id"),
        "B: the duplicate did not stay on the running turn",
    )
    e = block(cases, "E_second_task_while_busy")
    need(e.get("refusal") == "codex.busy", f"E: refusal {e.get('refusal')!r}")
    need(e.get("record_created") is False, "E: a record exists for the refused task")

    c = block(cases, "C_lost_start_answer")
    need(c.get("note") == LOST_NOTE, "C: the lost start answer was not exercised")
    c_done = block(c, "done")
    completed(c_done, "C done")
    # Right after the loss the events may not have bound the turn yet: unbound is fine,
    # another turn is not (the turn/start count below also holds it to exactly one).
    need(
        block(c, "redelivery").get("turn_id") in (None, c_done.get("turn_id")),
        "C: the redelivery did not stay on the bound turn",
    )

    d = block(cases, "D_abort_before_end")
    aborted, redelivered = block(d, "after_abort"), block(d, "redelivery_new_process")
    need(
        aborted.get("state") == "unknown" and aborted.get("reason") == "host_ended",
        f"D: abort state {aborted.get('state')!r}/{aborted.get('reason')!r}",
    )
    need(redelivered.get("state") == "unknown", "D: redelivery in a new process is not unknown")
    need(
        redelivered.get("turn_id") == aborted.get("turn_id"),
        "D: the redelivery changed the turn",
    )
    stored = block(cases, "A_after_process_end")
    completed(stored, "A after process end")
    need(
        stored.get("answer") == a_done.get("answer")
        and stored.get("turn_id") == a_done.get("turn_id"),
        "A: the stored answer changed after the process ended",
    )

    first = block(report, "generation_1")
    second = block(report, "generation_2")
    need(
        bool(first.get("generation")) and first.get("generation") != second.get("generation"),
        "the second process is not a new generation",
    )
    need(report.get("closed_cleanly") is True, "a process output was not read to its end")
    counts_match(
        report.get("turn_start_sent"), report.get("turn_start_sent_total"), "turn/start count"
    )
    if "independent_turn_starts" in report:
        independent = report["independent_turn_starts"]
        need(independent is not None, "independent turn/start count: absent or unreadable")
        if independent is not None:
            total = report.get("independent_turn_starts_total")
            counts_match(independent, total, "independent turn/start count")
            need(
                independent == report.get("turn_start_sent")
                and total == report.get("turn_start_sent_total"),
                "independent turn/start count differs from the probe's own count",
            )
    final = block(report, "final_state")
    # Exact identity: every record belongs to its task, this session, the first thread
    # and process generation (the ledger keeps them across the restart).
    thread, generation = first.get("thread"), first.get("generation")
    need(bool(thread) and bool(second.get("thread")), "thread ids not reported")
    session = report.get("session")
    need(isinstance(session, str) and bool(session), "session id not reported")
    observed = {"probe-a": a_done, "probe-b": b_done, "probe-c": c_done, "probe-d": aborted}
    for task, state in EXPECTED_FINAL.items():
        record = block(final, task)
        need(
            record.get("state") == state,
            f"final state of {task}: {record.get('state')!r}, expected {state!r}",
        )
        if state is None:
            need(
                all(value is None for value in record.values()),
                f"{task}: an unexpected ledger record exists",
            )
            continue
        need(record.get("task_id") == task, f"{task}: ledger task {record.get('task_id')!r}")
        need(
            record.get("session") == session,
            f"{task}: ledger session {record.get('session')!r}, expected {session!r}",
        )
        need(
            record.get("thread_id") == thread,
            f"{task}: ledger thread {record.get('thread_id')!r}",
        )
        need(
            record.get("generation") == generation,
            f"{task}: ledger generation {record.get('generation')!r}",
        )
        case = observed[task]
        need(
            all(record.get(key) == case.get(key) for key in ("turn_id", "answer", "reason")),
            f"{task}: ledger turn, answer or reason differs from the observed outcome",
        )
    return problems


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print(__doc__, file=sys.stderr)
        return 2
    started = time.time()
    report = asyncio.run(
        run(argv[0], Path(argv[1]), argv[2], Path(argv[3]) if len(argv) == 4 else None)
    )
    report["seconds"] = round(time.time() - started, 1)
    report["problems"] = check(report)
    report["ok"] = not report["problems"]
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
