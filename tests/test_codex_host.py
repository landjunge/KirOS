"""KirOS-held Codex session: one task id, one turn, one answer (fake app-server)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from kiros.codex_host import AppServer, CodexHost, Ledger, state_path
from kiros.errors import KirosError

FAKE = Path(__file__).with_name("fake_codex_app_server.py")


def verify(turn, body):
    """Test stand-in for KiraBridge's rule: one exact user message, one final answer."""
    items = turn.get("items", [])
    users = [item for item in items if item.get("type") == "userMessage"]
    finals = [item for item in items if item.get("phase") == "final_answer"]
    if turn.get("status") != "completed" or len(users) != 1 or len(finals) != 1:
        raise ValueError("unverified")
    if users[0]["content"][0]["text"] != body:
        raise ValueError("unverified")
    return finals[0]["text"]


@pytest.fixture
def setup(tmp_path):
    launcher = tmp_path / "codex"
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
    launcher.chmod(0o700)
    state = tmp_path / "fake-state.json"
    work = tmp_path / "work"
    work.mkdir()
    ledger = Ledger(tmp_path / "state" / "codex-host.sqlite3")

    async def start(mode="normal"):
        return await AppServer.start(
            str(launcher), work, extra_args=("--state", str(state), "--mode", mode)
        )

    def turn_starts():
        return json.loads(state.read_text())["turn_starts"]

    async def no_sleep(_):
        return None

    return start, ledger, work, turn_starts, no_sleep


async def test_a_task_gets_one_turn_and_its_verified_answer(setup):
    start, ledger, work, turn_starts, no_sleep = setup
    server = await start()
    try:
        host = await CodexHost.open(
            server, ledger, work, session="kiros#7", verify=verify, sleep=no_sleep
        )
        record = await host.submit("tm-1", "Sag OK")
        assert record["state"] == "running" and record["turn_id"] == "turn-1"
        done = await host.wait("tm-1", "Sag OK", timeout=5)
        assert done["state"] == "completed" and done["answer"] == "ANTWORT: Sag OK"
        assert (done["session"], done["thread_id"], done["turn_id"]) == (
            "kiros#7",
            host.thread_id,
            "turn-1",
        )
        assert turn_starts() == 1
    finally:
        await server.close()


async def test_redelivery_never_starts_a_second_turn(setup):
    start, ledger, work, turn_starts, no_sleep = setup
    server = await start("slow")
    try:
        host = await CodexHost.open(server, ledger, work, verify=verify, sleep=no_sleep)
        first = await host.submit("tm-2", "Zähle bis drei")
        again = await host.submit("tm-2", "Zähle bis drei")  # still running
        assert again["state"] == "running" and again["turn_id"] == first["turn_id"]
        done = await host.wait("tm-2", "Zähle bis drei", timeout=10)
        assert done["state"] == "completed"
        repeat = await host.submit("tm-2", "Zähle bis drei")  # finished: stored answer
        assert repeat["state"] == "completed" and repeat["answer"] == done["answer"]
        assert turn_starts() == 1
        with pytest.raises(KirosError) as conflict:
            await host.submit("tm-2", "etwas anderes")
        assert conflict.value.key == "codex.task_conflict"
    finally:
        await server.close()


async def test_an_unclear_start_is_reconciled_with_the_original_turn(setup):
    start, ledger, work, turn_starts, no_sleep = setup
    crashing = await start("crash-after-start")
    host = await CodexHost.open(crashing, ledger, work, verify=verify, sleep=no_sleep)
    thread_id = host.thread_id
    with pytest.raises(KirosError):
        await host.submit("tm-3", "Antworte kurz")
    assert ledger.get("tm-3")["state"] == "unknown" and turn_starts() == 1
    await crashing.close()
    restarted = await start()
    try:
        host = await CodexHost.attach(restarted, ledger, thread_id, verify=verify, sleep=no_sleep)
        found = await host.submit("tm-3", "Antworte kurz")  # redelivery after the crash
        assert found["turn_id"] == "turn-1" and found["state"] in {"running", "completed"}
        done = await host.wait("tm-3", "Antworte kurz", timeout=5)
        assert done["state"] == "completed" and turn_starts() == 1
    finally:
        await restarted.close()


async def test_a_start_that_cannot_be_found_stops_for_clarification(setup):
    start, ledger, work, turn_starts, no_sleep = setup
    server = await start()
    try:
        host = await CodexHost.open(server, ledger, work, verify=verify, sleep=no_sleep)
        # KirOS stopped after writing the record but before Codex saw the turn.
        assert ledger.claim("tm-4", None, host.thread_id, "Hallo")
        record = await host.submit("tm-4", "Hallo")
        assert record["state"] == "unknown" and record["reason"] == "original_turn_not_found"
        assert turn_starts() == 0
        again = await host.submit("tm-4", "Hallo")
        assert again["state"] == "unknown" and turn_starts() == 0
    finally:
        await server.close()


async def test_a_turn_without_a_proved_answer_is_unknown(setup):
    start, ledger, work, turn_starts, no_sleep = setup
    server = await start("no-final")
    try:
        host = await CodexHost.open(server, ledger, work, verify=verify, sleep=no_sleep)
        await host.submit("tm-5", "Hallo")
        done = await host.wait("tm-5", "Hallo", timeout=5)
        assert done["state"] == "unknown" and done["reason"] == "turn_unverified"
    finally:
        await server.close()


async def test_invalid_task_ids_are_refused(setup):
    start, ledger, work, turn_starts, no_sleep = setup
    server = await start()
    try:
        host = await CodexHost.open(server, ledger, work, verify=verify, sleep=no_sleep)
        for bad in ("", "a b", "x" * 200):
            with pytest.raises(KirosError):
                await host.submit(bad, "Hallo")
        assert turn_starts() == 0
    finally:
        await server.close()


def test_ledger_is_private_and_under_the_state_folder(tmp_path):
    path = state_path({"XDG_STATE_HOME": str(tmp_path)})
    assert path == tmp_path / "kiros" / "codex-host.sqlite3"
    Ledger(path)
    assert oct(path.stat().st_mode & 0o777) == "0o600"
