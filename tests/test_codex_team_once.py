"""One real loopback Team store with the existing fake Codex app-server."""

import asyncio
import json
import socket
import sys
from pathlib import Path

import pytest
import pytest_asyncio
import uvicorn
from kirabridge import kiros_api
from kirabridge.bridge_core.bridge import Bridge
from kirabridge.bridge_core.config import Config, PrincipalConfig, TeamConfig, TeamWorkerConfig
from kirabridge.mcp_gateway.http import create_http_app
from kirabridge.session_identity import ENVIRONMENT, end, issue, write_file
from kirabridge.team_manager.models import TeamCreate, TeamMessageSend

from kiros import codex_host, commands, coordinator
from kiros.codex_host import AppServer, Ledger, state_path
from kiros.errors import KirosError

TEAM = "synthetic-codex"


def stored(task_id):
    ledger = Ledger(state_path())
    try:
        return ledger.get(task_id)
    finally:
        ledger.db.close()


FAKE = Path(__file__).with_name("fake_codex_app_server.py")


@pytest_asyncio.fixture
async def route(tmp_path, monkeypatch):
    state = tmp_path.resolve()
    work = state / "work"
    work.mkdir()
    counters = state / "codex-counter.json"
    monkeypatch.setenv("XDG_STATE_HOME", str(state / "kiros-state"))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    config = Config(
        host="127.0.0.1",
        port=sock.getsockname()[1],
        data_dir=str(state / "bridge"),
        team=TeamConfig(
            enabled=True,
            workers={name: TeamWorkerConfig() for name in ("local", "kiros")},
            # Exercise the context route with auto-ACK enabled for ordinary inbox reads.
            auto_ack_on_observe=["kiros"],
        ),
        principals={
            name: PrincipalConfig(
                token_env="TEST_TEAM_" + name.upper(),
                capabilities=["team.read", "team.write", "team.manage"],
                approval_mode="automatic",
            )
            for name in ("local", "kiros")
        },
    )
    for name in config.principals:
        monkeypatch.setenv(config.principals[name].token_env, "synthetic-" + name * 12)
    monkeypatch.setattr(coordinator, "load_bridge_config", lambda _: config)
    bridge = Bridge(config)
    result = bridge.teams.create(
        "local",
        TeamCreate(
            team_id=TEAM,
            name=TEAM,
            members={"kiros": "worker"},
            coordinator="local",
            idempotency_key="test-team",
        ),
    )
    assert result["id"] == TEAM
    server = uvicorn.Server(uvicorn.Config(create_http_app(bridge), log_level="critical"))
    serving = asyncio.create_task(server.serve(sockets=[sock]))

    def session(principal):
        sid, key = issue(bridge.store, principal, "kiros" if principal == "kiros" else principal)
        path = state / f"{sid}.json"
        write_file(path, sid, key)
        return sid, path

    def send(target, sender_session=None):
        return bridge.teams.send(
            "local",
            TeamMessageSend(
                team_id=TEAM,
                recipient="kiros",
                recipient_session=target,
                kind="question",
                body="Synthetic isolated question",
                idempotency_key=f"request-{target}",
            ),
            session=sender_session,
        )["id"]

    async def run(mid, mode="normal"):
        launcher = state / f"codex-{mode}"
        launcher.write_text(
            "#!/bin/sh\n"
            f'exec "{sys.executable}" "{FAKE}" "$@" --state "{counters}" --mode "{mode}"\n'
        )
        launcher.chmod(0o700)
        return await commands._coordinate(
            "team",
            commands._parser("team").parse_args(
                [
                    "codex-once",
                    TEAM,
                    mid,
                    "--codex",
                    str(launcher),
                    "--workdir",
                    str(work),
                ]
            ),
        )

    def starts():
        return json.loads(counters.read_text())["turn_starts"] if counters.exists() else 0

    try:
        async with asyncio.timeout(10):
            while not server.started:
                if serving.done():
                    await serving
                await asyncio.sleep(0.01)
        yield bridge, session, send, run, starts
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, 10)
        sock.close()
        bridge.store.close()


@pytest.fixture
def claiming_host(monkeypatch):
    """Simulate only the proposed one-shot host capability for downstream tests."""
    seen = set()

    async def claim(pool, **binding):
        assert binding["message_id"] not in seen
        seen.add(binding["message_id"])
        return {**binding, "state": "newly_claimed"}

    monkeypatch.setattr(kiros_api, "claim_team_turn", claim, raising=False)


async def test_history_without_claim_never_opens_codex(route, monkeypatch):
    bridge, session, send, run, starts = route
    target, file = session("kiros")
    sender, _ = session("local")
    monkeypatch.setenv(ENVIRONMENT, str(file))
    mid = send(target, sender)

    async def unexpected_start(*args, **kwargs):
        pytest.fail("history opened Codex")

    monkeypatch.setattr(AppServer, "start", unexpected_start)
    monkeypatch.delattr(kiros_api, "claim_team_turn", raising=False)
    with pytest.raises(KirosError) as error:
        await run(mid)
    assert error.value.key == "codex.team_claim"
    assert starts() == 0 and stored(mid) is None
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is None
    assert bridge.store.db.execute("SELECT COUNT(*) FROM team_messages").fetchone()[0] == 1


@pytest.mark.parametrize(
    "change",
    [
        {"state": "failed"},
        {"state": "unknown"},
        {"state": "already_claimed"},
        {"nonce": "old"},
        {"revision": "old"},
        {"recipient_session": "kiros#2"},
        {"body_sha256": "wrong"},
        {"message_id": "tm-other"},
        {"error": "ambiguous"},
    ],
)
async def test_claim_rejects_negative_or_mismatched_proof(monkeypatch, change):
    async def claim(pool, **binding):
        return {**binding, "state": "newly_claimed", **change}

    monkeypatch.setattr(kiros_api, "claim_team_turn", claim, raising=False)
    message = dict(
        team_id=TEAM,
        id="tm-one",
        sender_session="local#1",
        recipient_session="kiros#1",
        body="synthetic",
    )
    with pytest.raises(KirosError) as error:
        await coordinator._claim_new_team_turn(None, message, "current")
    assert error.value.key == "codex.team_claim"


@pytest.mark.usefixtures("claiming_host")
async def test_exact_team_reply_precedes_ack_and_recovers_without_second_turn(
    route, monkeypatch, capsys
):
    bridge, session, send, run, starts = route
    target, file = session("kiros")
    sender, _ = session("local")
    monkeypatch.setenv(ENVIRONMENT, str(file))
    mid = send(target, sender)

    original_ack = bridge.teams.ack
    attempts = []

    def interrupted_ack(principal, team_id, message_id, **kwargs):
        replies = bridge.store.db.execute(
            "SELECT id,body,sender_session,recipient_session FROM team_messages WHERE reply_to=?",
            (mid,),
        ).fetchall()
        assert len(replies) == 1
        assert replies[0]["body"] == "ANTWORT: Synthetic isolated question"
        assert replies[0]["sender_session"] == target and replies[0]["recipient_session"] == sender
        attempts.append(replies[0]["id"])
        if len(attempts) == 1:
            return {"error": {"code": "synthetic_reply_ack_disconnect"}}
        return original_ack(principal, team_id, message_id, **kwargs)

    monkeypatch.setattr(bridge.teams, "ack", interrupted_ack)
    with pytest.raises(KirosError) as error:
        await run(mid)
    assert error.value.key == "codex.team_unconfirmed"
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is None
    assert starts() == 1
    assert stored(mid)["evidence"]["reader_drained"] is True
    assert await run(mid) == 0
    assert json.loads(capsys.readouterr().out) == {
        "message_id": mid,
        "reply_id": attempts[0],
        "state": "acknowledged",
    }
    assert attempts[0] == attempts[1]
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is not None
    assert await run(mid) == 0
    assert json.loads(capsys.readouterr().out)["state"] == "already_acknowledged"
    assert len(attempts) == 2 and starts() == 1


@pytest.mark.usefixtures("claiming_host")
async def test_cli_addresses_one_session_and_the_origin_reads_the_reply(route, monkeypatch, capsys):
    bridge, session, _, run, starts = route
    origin, origin_file = session("local")
    target, target_file = session("kiros")
    _, sibling_file = session("kiros")

    async def team_cli(argv, credential):
        monkeypatch.setenv(ENVIRONMENT, str(credential))
        assert await commands._coordinate("team", commands._parser("team").parse_args(argv)) == 0
        return json.loads(capsys.readouterr().out)

    message = await team_cli(
        [
            "send",
            TEAM,
            "kiros",
            "--principal",
            "local",
            "--kind",
            "question",
            "--to-session",
            target,
            "--",
            "Synthetic exact request",
        ],
        origin_file,
    )
    assert message["sender_session"] == origin and message["recipient_session"] == target
    mid = message["id"]
    sibling = await team_cli(["inbox", TEAM, "--json", "--principal", "kiros"], sibling_file)
    assert mid not in {row["id"] for row in sibling["messages"]}
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is None

    monkeypatch.setenv(ENVIRONMENT, str(target_file))
    assert await run(mid) == 0
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["state"] == "acknowledged" and starts() == 1

    inbox = await team_cli(["inbox", TEAM, "--json", "--principal", "local"], origin_file)
    (reply,) = [row for row in inbox["messages"] if row["id"] == outcome["reply_id"]]
    assert reply["sender_session"] == target and reply["recipient_session"] == origin
    assert reply["reply_to"] == mid and reply["body"] == "ANTWORT: Synthetic exact request"
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is not None


@pytest.mark.usefixtures("claiming_host")
async def test_wrong_ended_and_held_requests_do_not_start_or_ack(route, monkeypatch):
    bridge, session, send, run, starts = route
    target, target_file = session("kiros")
    _, sibling_file = session("kiros")
    sender, _ = session("local")
    mid = send(target, sender)
    monkeypatch.setenv(ENVIRONMENT, str(sibling_file))
    with pytest.raises(KirosError):
        await run(mid)
    monkeypatch.setenv(ENVIRONMENT, str(target_file))
    bridge.store.db.execute(
        "INSERT INTO queue_holds(queue_id,item_id,actor,reason,created) VALUES(?,?,?,?,?)",
        ("team-messages", mid, "local", "synthetic", 0),
    )
    with pytest.raises(KirosError):
        await run(mid)
    assert end(bridge.store, target)
    with pytest.raises(KirosError):
        await run(mid)
    assert starts() == 0
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is None


@pytest.mark.usefixtures("claiming_host")
async def test_unverified_codex_turn_is_not_replayed_or_reported(route, monkeypatch):
    bridge, session, send, run, starts = route
    target, file = session("kiros")
    monkeypatch.setenv(ENVIRONMENT, str(file))
    sender, _ = session("local")
    mid = send(target, sender)
    for _ in range(2):
        with pytest.raises(KirosError) as error:
            await run(mid, mode="no-final")
        assert error.value.key == "codex.team_unconfirmed"
    assert starts() == 1
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is None
    assert bridge.store.db.execute("SELECT COUNT(*) FROM team_messages").fetchone()[0] == 1


@pytest.mark.usefixtures("claiming_host")
async def test_missing_origin_session_does_not_start_or_ack(route, monkeypatch):
    bridge, session, send, run, starts = route
    target, file = session("kiros")
    monkeypatch.setenv(ENVIRONMENT, str(file))
    mid = send(target)
    with pytest.raises(KirosError) as error:
        await run(mid)
    assert error.value.key == "codex.team_request"
    assert starts() == 0
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is None
    assert bridge.store.db.execute("SELECT COUNT(*) FROM team_messages").fetchone()[0] == 1


@pytest.mark.usefixtures("claiming_host")
async def test_concurrent_calls_do_not_open_a_second_host_or_change_the_winner(route, monkeypatch):
    bridge, session, send, run, starts = route
    target, file = session("kiros")
    sender, _ = session("local")
    monkeypatch.setenv(ENVIRONMENT, str(file))
    mid = send(target, sender)
    reached_start, continue_start = asyncio.Event(), asyncio.Event()
    start = AppServer.start
    openings = 0

    async def pause_start(*args, **kwargs):
        nonlocal openings
        openings += 1
        reached_start.set()
        await continue_start.wait()
        return await start(*args, **kwargs)

    monkeypatch.setattr(AppServer, "start", pause_start)
    winner = asyncio.create_task(run(mid))
    try:
        await asyncio.wait_for(reached_start.wait(), 5)
        with pytest.raises(KirosError) as error:
            await asyncio.wait_for(run(mid), 5)
        assert error.value.key == "codex.team_busy"
        assert openings == 1 and starts() == 0
        assert bridge.teams._message(TEAM, mid)["acknowledged"] is None
    finally:
        continue_start.set()
        assert await asyncio.wait_for(winner, 10) == 0
    assert openings == starts() == 1
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is not None
    assert bridge.store.db.execute("SELECT COUNT(*) FROM team_messages").fetchone()[0] == 2


@pytest.mark.usefixtures("claiming_host")
async def test_a_contradiction_while_closing_withdraws_the_read_answer_without_reply_or_ack(
    route, monkeypatch
):
    bridge, session, send, run, starts = route
    target, file = session("kiros")
    sender, _ = session("local")
    monkeypatch.setenv(ENVIRONMENT, str(file))
    mid = send(target, sender)
    for _ in range(2):  # a second call must neither answer nor start another turn
        with pytest.raises(KirosError) as error:
            await run(mid, mode="conflict-on-close")
        assert error.value.key == "codex.team_unconfirmed"
    record = stored(mid)
    assert record["state"] == "unknown" and record["answer"] is None
    assert record["reason"] == "turn_evidence_conflict"
    assert starts() == 1
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is None
    assert bridge.store.db.execute("SELECT COUNT(*) FROM team_messages").fetchone()[0] == 1


@pytest.mark.usefixtures("claiming_host")
async def test_an_unfinished_reader_after_the_child_ended_keeps_the_task_unknown(
    route, monkeypatch
):
    bridge, session, send, run, starts = route
    target, file = session("kiros")
    sender, _ = session("local")
    monkeypatch.setenv(ENVIRONMENT, str(file))
    monkeypatch.setattr(codex_host, "PROCESS_END_TIMEOUT", 0.3)
    monkeypatch.setattr(codex_host, "READER_DRAIN_TIMEOUT", 0.3)
    mid = send(target, sender)
    for _ in range(2):  # a repeat neither answers nor starts a second turn
        with pytest.raises(KirosError) as error:
            await run(mid, mode="hold-stdout")
        assert error.value.key == "codex.team_unconfirmed"
    record = stored(mid)
    assert record["state"] == "unknown" and record["answer"] is None
    assert record["reason"] == "reader_incomplete"
    assert starts() == 1
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is None
    assert bridge.store.db.execute("SELECT COUNT(*) FROM team_messages").fetchone()[0] == 1


@pytest.mark.usefixtures("claiming_host")
async def test_an_error_before_the_close_still_keeps_an_unread_end_unknown(route, monkeypatch):
    bridge, session, send, run, starts = route
    target, file = session("kiros")
    sender, _ = session("local")
    monkeypatch.setenv(ENVIRONMENT, str(file))
    monkeypatch.setattr(codex_host, "PROCESS_END_TIMEOUT", 0.3)
    monkeypatch.setattr(codex_host, "READER_DRAIN_TIMEOUT", 0.3)

    async def broken_wait(self, task_id, timeout):
        raise RuntimeError("synthetic failure after the turn was started")

    monkeypatch.setattr(codex_host.CodexHost, "wait", broken_wait)
    mid = send(target, sender)
    for _ in range(2):
        with pytest.raises(KirosError) as error:
            await run(mid, mode="hold-stdout")
        assert error.value.key == "codex.team_unconfirmed"
    record = stored(mid)
    assert record["state"] == "unknown" and record["answer"] is None
    assert record["reason"] == "reader_incomplete"
    assert starts() == 1
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is None
    assert bridge.store.db.execute("SELECT COUNT(*) FROM team_messages").fetchone()[0] == 1


async def test_restart_refuses_completed_record_without_durable_reader_proof(route, monkeypatch):
    bridge, session, send, run, starts = route
    target, file = session("kiros")
    sender, _ = session("local")
    monkeypatch.setenv(ENVIRONMENT, str(file))
    mid = send(target, sender)
    ledger = Ledger(state_path())
    try:
        assert ledger.claim(
            mid, target, "synthetic-thread", "ended-process", "Synthetic isolated question"
        )
        ledger.update(mid, state="completed", answer="An unsealed answer")
    finally:
        ledger.db.close()

    for _ in range(2):
        with pytest.raises(KirosError) as error:
            await run(mid)
        assert error.value.key == "codex.team_unconfirmed"
    record = stored(mid)
    assert record["state"] == "unknown" and record["answer"] is None
    assert record["reason"] == "reader_incomplete"
    assert starts() == 0
    assert bridge.teams._message(TEAM, mid)["acknowledged"] is None
    assert bridge.store.db.execute("SELECT COUNT(*) FROM team_messages").fetchone()[0] == 1


def test_explicit_turn_excludes_inflight_or_unavailable_mail():
    direct = dict(
        delivery_active=False,
        counts_toward_pending=False,
        awaiting_ack=False,
        hold=None,
        withdrawal=None,
        archive=None,
    )
    assert coordinator._team_entry_available(direct)
    for field in direct:
        assert not coordinator._team_entry_available({**direct, field: True})
        assert not coordinator._team_entry_available(
            {k: v for k, v in direct.items() if k != field}
        )


def test_old_queue_shape_only_admits_an_active_request_to_claim():
    entry = dict(
        delivery_active=True,
        hold=None,
        withdrawal=None,
        history_preserved=True,
        execution_state="queued",
    )
    assert coordinator._team_entry_available(entry)
    for field in entry:
        assert not coordinator._team_entry_available({k: v for k, v in entry.items() if k != field})
    for field in ("archive", "counts_toward_pending", "awaiting_ack"):
        assert not coordinator._team_entry_available({**entry, field: None})


def test_pending_team_mail_after_transport_requires_intact_queue():
    row = dict(
        delivery_active=False,
        counts_toward_pending=True,
        awaiting_ack=True,
        hold=None,
        withdrawal=None,
        archive=None,
        history_preserved=True,
        state="queued",
        execution_state="queued",
        revision="original",
    )
    assert coordinator._team_entry_available(row)
    for field in row:
        assert not coordinator._team_entry_available({k: v for k, v in row.items() if k != field})
