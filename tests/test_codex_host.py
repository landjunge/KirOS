"""KirOS-held Codex session: one task id, one turn, one answer (fake app-server).

The cases follow the coordinator's acceptance list: lost start answer while the process
runs, duplicate during the turn, duplicate after the proved end, process abort before
the end. Unclear cases stay unknown and never start another turn.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest
import pytest_asyncio

from kiros import codex_host
from kiros.codex_host import AppServer, CodexHost, Ledger, state_path
from kiros.errors import KirosError

FAKE = Path(__file__).with_name("fake_codex_app_server.py")


def verify(turn, body):
    """Stand-in for KiraBridge's rule: one exact user message, one final answer."""
    items = turn.get("items", [])
    users = [item for item in items if item.get("type") == "userMessage"]
    finals = [item for item in items if item.get("phase") == "final_answer"]
    if turn.get("status") != "completed" or len(users) != 1 or len(finals) != 1:
        raise ValueError("unverified")
    if users[0]["content"][0]["text"] != body:
        raise ValueError("unverified")
    return finals[0]["text"]


@pytest_asyncio.fixture
async def env(tmp_path):
    launcher = tmp_path / "codex"
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
    launcher.chmod(0o700)
    counter = tmp_path / "turn-starts.json"
    work = tmp_path / "work"
    work.mkdir()
    ledger = Ledger(tmp_path / "state" / "codex-host.sqlite3")
    servers = []

    async def host(mode="normal", *, session="kiros#7", verifier=verify):
        server = await AppServer.start(
            str(launcher), work, extra_args=("--state", str(counter), "--mode", mode)
        )
        servers.append(server)
        return await CodexHost.open(server, ledger, work, session=session, verify=verifier)

    def turn_starts():
        return json.loads(counter.read_text())["turn_starts"] if counter.exists() else 0

    try:
        yield host, ledger, turn_starts
    finally:
        for server in servers:
            await server.close()
        ledger.db.close()


async def test_a_task_gets_one_turn_and_its_verified_answer(env):
    make, ledger, turn_starts = env
    host = await make()
    record = await host.submit("tm-1", "Sag OK")
    done = await host.wait("tm-1", timeout=5)
    assert done["state"] == "completed" and done["answer"] == "ANTWORT: Sag OK"
    assert (done["session"], done["thread_id"]) == ("kiros#7", host.thread_id)
    assert done["turn_id"] == record["turn_id"] and done["generation"] == host.generation
    kinds = [item["type"] for item in done["evidence"]["items"]]
    assert kinds == ["userMessage", "agentMessage"] and done["evidence"]["status"] == "completed"
    assert turn_starts() == 1


async def test_duplicate_during_the_turn_keeps_the_running_turn(env):
    make, ledger, turn_starts = env
    host = await make("slow")
    first = await host.submit("tm-2", "Zähle bis drei")
    again = await host.submit("tm-2", "Zähle bis drei")
    assert again["state"] == "running" and again["turn_id"] == first["turn_id"]
    done = await host.wait("tm-2", timeout=5)
    assert done["state"] == "completed" and turn_starts() == 1


async def test_duplicate_after_the_proved_end_returns_the_stored_answer(env):
    make, ledger, turn_starts = env
    host = await make()
    await host.submit("tm-3", "Antworte kurz")
    done = await host.wait("tm-3", timeout=5)
    repeat = await host.submit("tm-3", "Antworte kurz")
    assert repeat["state"] == "completed" and repeat["answer"] == done["answer"]
    await host.server.close()
    later = await make()  # a new process generation: the verified result stays
    stored = await later.submit("tm-3", "Antworte kurz")
    assert stored["state"] == "completed" and stored["answer"] == done["answer"]
    assert turn_starts() == 1
    with pytest.raises(KirosError) as conflict:
        await later.submit("tm-3", "etwas anderes")
    assert conflict.value.key == "codex.task_conflict"


async def test_a_lost_start_answer_is_bound_by_client_id(env, monkeypatch):
    make, ledger, turn_starts = env
    host = await make("lost-response")
    monkeypatch.setattr(codex_host, "RPC_TIMEOUT", 0.3)  # after the start: no answer comes
    with pytest.raises(TimeoutError):
        await host.submit("tm-4", "Antworte kurz")
    bound = ledger.get("tm-4")
    assert bound["turn_id"] == "turn-1" and bound["state"] in {"running", "completed"}
    again = await host.submit("tm-4", "Antworte kurz")  # redelivery: no new turn
    assert again["turn_id"] == "turn-1"
    done = await host.wait("tm-4", timeout=5)
    assert done["state"] == "completed" and turn_starts() == 1


async def test_a_process_abort_before_the_end_stays_unknown(env):
    make, ledger, turn_starts = env
    host = await make("crash-mid-turn")
    await host.submit("tm-5", "Antworte kurz")
    done = await host.wait("tm-5", timeout=5)
    assert done["state"] == "unknown" and done["reason"] == "host_ended"
    later = await make()
    again = await later.submit("tm-5", "Antworte kurz")
    assert again["state"] == "unknown" and turn_starts() == 1


async def test_an_open_task_of_an_ended_generation_never_resends(env):
    make, ledger, turn_starts = env
    host = await make()
    # KirOS stopped after writing the record but before Codex saw the turn.
    assert ledger.claim("tm-6", "kiros#7", host.thread_id, "old-generation", "Hallo")
    record = await host.submit("tm-6", "Hallo")
    assert record["state"] == "unknown" and record["reason"] == "host_ended"
    assert turn_starts() == 0


async def test_a_turn_without_a_proved_answer_is_unknown(env):
    make, ledger, turn_starts = env
    host = await make("no-final")
    await host.submit("tm-7", "Hallo")
    done = await host.wait("tm-7", timeout=5)
    assert done["state"] == "unknown" and done["reason"] == "turn_unverified"


async def test_invalid_task_ids_are_refused(env):
    make, ledger, turn_starts = env
    host = await make()
    for bad in ("", "a b", "x" * 200):
        with pytest.raises(KirosError):
            await host.submit(bad, "Hallo")
    assert turn_starts() == 0


def test_ledger_is_private_and_under_the_state_folder(tmp_path):
    path = state_path({"XDG_STATE_HOME": str(tmp_path)})
    assert path == tmp_path / "kiros" / "codex-host.sqlite3"
    Ledger(path)
    assert oct(path.stat().st_mode & 0o777) == "0o600"


def test_the_bridge_rule_is_the_facade_export():
    from kirabridge import kiros_api

    assert codex_host._answer_rule() is kiros_api.codex_verified_answer


async def test_wait_keeps_waiting_for_the_events_of_an_unconfirmed_start(env, monkeypatch):
    make, ledger, turn_starts = env
    host = await make("lost-response")
    monkeypatch.setattr(codex_host, "RPC_TIMEOUT", 0.0005)
    with pytest.raises(TimeoutError):
        await host.submit("tm-8", "Antworte kurz")
    done = await host.wait("tm-8", timeout=5)  # the events arrive after the timeout
    assert done["state"] == "completed" and done["turn_id"] == "turn-1" and turn_starts() == 1


async def test_a_second_task_during_a_running_turn_is_refused_unsent(env):
    make, ledger, turn_starts = env
    host = await make("slow")
    await host.submit("tm-9", "Zähle bis drei")
    with pytest.raises(KirosError) as busy:
        await host.submit("tm-10", "Noch etwas")
    assert busy.value.key == "codex.busy" and ledger.get("tm-10") is None
    assert turn_starts() == 1
    await host.wait("tm-9", timeout=5)
    later = await host.submit("tm-10", "Noch etwas")  # once the thread is free
    assert later["state"] in {"running", "completed"} and turn_starts() == 2


async def test_input_merged_into_another_turn_proves_neither_task(env):
    make, ledger, turn_starts = env
    host = await make("steer-when-busy")
    await host.submit("tm-11", "Erster Auftrag")
    # Bypass the busy guard as a second client of the same thread would.
    assert ledger.claim("tm-12", host.session, host.thread_id, host.generation, "Zweiter")
    host.bodies["tm-12"] = "Zweiter"
    started = await host.server.call(
        "turn/start",
        {
            "threadId": host.thread_id,
            "clientUserMessageId": "tm-12",
            "input": [{"type": "text", "text": "Zweiter", "text_elements": []}],
        },
    )
    second = host.accept("tm-12", started["turn"]["id"])
    assert second["state"] == "unknown" and second["reason"] in {"turn_shared", "merged_into_turn"}
    assert ledger.get("tm-11")["state"] == "unknown"


async def test_an_oversized_final_is_rejected_without_truncating_the_verification_input(env):
    make, _, starts = env
    from kirabridge.kiros_api import codex_verified_answer

    host = await make("oversized-final", verifier=codex_verified_answer)
    await host.submit("tm-oversize", "Original")
    done = await host.wait("tm-oversize", timeout=5)
    assert done["state"] == "unknown" and done["reason"] == "turn_unverified"
    assert done["answer"] is None and starts() == 1


async def test_completed_answer_can_be_replayed_only_by_its_same_session(env):
    make, _, starts = env
    host = await make()
    await host.submit("tm-session", "Exact")
    assert (await host.wait("tm-session", timeout=5))["state"] == "completed"
    await host.server.close()

    foreign = await make(session="kiros#8")
    for operation in (foreign.submit("tm-session", "Exact"), foreign.wait("tm-session", timeout=1)):
        with pytest.raises(KirosError) as refused:
            await operation
        assert refused.value.key == "codex.task_unknown"
    same = await make()
    assert (await same.submit("tm-session", "Exact"))["answer"] == "ANTWORT: Exact"
    assert (await same.wait("tm-session", timeout=1))["answer"] == "ANTWORT: Exact"
    assert starts() == 1


async def test_missing_turn_id_holds_the_thread_until_its_owned_process_ends(env):
    make, ledger, starts = env
    host = await make("missing-turn-id")
    record = await host.submit("tm-uncertain", "First")
    assert record["state"] == "unknown" and record["reason"] == "turn_id_missing"
    with pytest.raises(KirosError) as blocked:
        await host.submit("tm-next", "Second")
    assert blocked.value.key == "codex.busy"
    assert ledger.get("tm-next") is None and starts() == 1
    await host.server.close()
    after = await make()
    assert (await after.submit("tm-uncertain", "First"))["state"] == "unknown"
    assert starts() == 1


async def test_failed_initialization_reaps_the_owned_child_and_waiters(env, monkeypatch):
    make, _, starts = env
    children = []
    original = AppServer.__init__

    def capture(self, process):
        original(self, process)
        children.append(self)

    monkeypatch.setattr(AppServer, "__init__", capture)
    with pytest.raises(KirosError) as refused:
        await make("reject-initialize")
    assert refused.value.key == "codex.rpc_rejected"
    (server,) = children
    assert server.process.returncode is not None
    assert server.reader.done() and not server.pending and starts() == 0


class _BrokenPipe:
    """stdin whose write (or drain) fails like a pipe the child no longer reads."""

    def __init__(self, failing):
        self.failing = failing

    def write(self, data):
        if self.failing == "write":
            raise BrokenPipeError(32, "Broken pipe")

    async def drain(self):
        raise ConnectionResetError(54, "Connection reset by peer")


@pytest.mark.parametrize("failing", ["write", "drain"])
async def test_a_failed_turn_start_write_ends_the_owned_child_and_never_resends(env, failing):
    make, ledger, turn_starts = env
    host = await make()
    host.server.process.stdin = _BrokenPipe(failing)
    with pytest.raises(KirosError) as ended:
        await host.submit("tm-30", "Hallo")
    assert ended.value.key == "codex.host_ended"
    assert host.server.process.returncode is not None and not host.server.pending
    record = ledger.get("tm-30")
    assert record["state"] == "unknown" and turn_starts() == 0
    again = await host.submit("tm-30", "Hallo")  # unclear execution: the id stays held
    assert again["state"] == "unknown" and turn_starts() == 0
    with pytest.raises(KirosError) as refused:
        await host.submit("tm-31", "Noch etwas")
    assert refused.value.key == "codex.host_ended" and ledger.get("tm-31") is None


async def test_contradicting_evidence_after_the_end_withdraws_the_answer(env):
    make, ledger, turn_starts = env
    host = await make("late-evidence")
    await host.submit("tm-32", "Sag OK")
    await asyncio.sleep(0.3)  # the late events follow the reported end
    record = await host.wait("tm-32", timeout=5)
    assert record["state"] == "unknown" and record["answer"] is None
    assert record["reason"] == "turn_evidence_conflict"
    with pytest.raises(KirosError) as busy:
        await host.submit("tm-33", "Weiter")
    assert busy.value.key == "codex.busy" and ledger.get("tm-33") is None
    assert turn_starts() == 1
