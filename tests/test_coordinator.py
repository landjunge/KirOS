"""K1 team channel and MCP: KirOS reuses KiraBridge's daemon MCP path (fake pool)."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from kiros import commands, coordinator
from kiros.errors import KirosError


class FakePool:
    calls: list = []
    peers: list = []
    reply: dict = {"ok": True}
    by_tool: dict = {}

    def __init__(self, *, call_timeout):
        assert call_timeout == coordinator.CALL_TIMEOUT

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def connect(self, peer):
        FakePool.peers.append(peer)

    async def call(self, peer_id, tool, arguments):
        assert peer_id == "daemon"
        FakePool.calls.append((tool, arguments))
        reply = FakePool.by_tool.get(tool, FakePool.reply)
        return SimpleNamespace(structuredContent=reply.pop(0) if isinstance(reply, list) else reply)

    async def list_tools(self, peer_id):
        return [SimpleNamespace(name="team_messages"), SimpleNamespace(name="bridge_health")]


@pytest.fixture
def daemon(monkeypatch):
    FakePool.calls, FakePool.peers, FakePool.reply = [], [], {"ok": True}
    FakePool.by_tool = {}
    seen = {}

    def load(path):
        seen["config_path"] = path
        return SimpleNamespace(name="bridge-config")

    def peer(config, principal):
        seen["principal"] = principal
        return SimpleNamespace(id="daemon", principal=principal)

    monkeypatch.setattr(coordinator, "MCPClientPool", FakePool)
    monkeypatch.setattr(coordinator, "load_bridge_config", load)
    monkeypatch.setattr(coordinator, "local_peer", peer)
    return seen


def test_team_send_uses_the_daemon_team_message_tool(daemon, capsys):
    argv = ["send", "core", "coordinator", "--kind", "result", "--", "--done", "now"]
    assert commands.run("team", argv) == 0
    ((tool, arguments),) = FakePool.calls
    assert tool == "team_message_send"
    request = arguments["request"]
    assert request["team_id"] == "core" and request["recipient"] == "coordinator"
    assert request["body"] == "--done now" and request["kind"] == "result"
    assert request["reply_to"] is None and request["idempotency_key"].startswith("kiros-")
    assert "recipient_session" not in request
    assert daemon == {"config_path": None, "principal": "local"}
    assert json.loads(capsys.readouterr().out) == {"ok": True}


def test_each_send_gets_a_fresh_idempotency_key():
    first = coordinator.send_arguments("t", "a", "x")["request"]["idempotency_key"]
    second = coordinator.send_arguments("t", "a", "x")["request"]["idempotency_key"]
    assert first != second
    with pytest.raises(KirosError) as kind:
        coordinator.send_arguments("t", "a", "x", kind="shell")
    assert kind.value.key == "coord.kind"


def test_inbox_reads_the_one_inbox_or_a_team_log(daemon, capsys):
    FakePool.reply = {
        "messages": [
            {"kind": "note", "sender": "codex", "recipient": "kiros", "body": "hi\x1b[31m\nthere"}
        ]
    }
    assert commands.run("team", ["inbox", "core", "--principal", "kiros"]) == 0
    assert FakePool.calls[-1] == ("team_messages", {"team_id": "core"})
    assert daemon["principal"] == "kiros"
    out = capsys.readouterr().out
    assert out == "[note] codex -> kiros: hi\\u001b[31m there\n"
    FakePool.reply = {"items": []}
    assert commands.run("team", ["inbox"]) == 0
    assert FakePool.calls[-1] == ("team_messages", {})


def test_inbox_prefers_exact_session_addresses(daemon, capsys):
    FakePool.reply = {
        "items": [
            {
                "kind": "answer",
                "from": "codex",
                "from_session": "codex#2",
                "to": "kiros",
                "to_session": "kiros#7",
                "body": "one answer",
            }
        ]
    }
    assert commands.run("team", ["inbox"]) == 0
    assert capsys.readouterr().out == "[answer] codex#2 -> kiros#7: one answer\n"


def test_mcp_tools_and_call_reach_every_granted_daemon_tool(daemon, capsys):
    assert commands.run("mcp", ["tools", "--bridge-config", "/tmp/kb.toml"]) == 0
    assert capsys.readouterr().out == "bridge_health\nteam_messages\n"
    assert daemon["config_path"] == "/tmp/kb.toml"
    work = {"request": {"team_id": "core", "assignee": "kiros", "title": "t", "body": "b"}}
    assert commands.run("mcp", ["call", "team_work_create", json.dumps(work)]) == 0
    assert FakePool.calls[-1] == ("team_work_create", work)
    assert commands.run("mcp", ["call", "team_get", "[1]"]) == 2
    assert "JSON" in capsys.readouterr().err


def test_daemon_refusals_exit_2_without_raw_details(daemon, capsys):
    FakePool.reply = {"error": {"code": "forbidden", "message": "Team access denied"}}
    assert commands.run("team", ["send", "core", "eve", "hello"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "forbidden"


def test_missing_bridge_credentials_and_unreachable_daemon(monkeypatch, capsys):
    class Missing(Exception):
        code = "credentials_missing"

    def peer(config, principal):
        raise Missing("token path /secret/credentials.json")

    monkeypatch.setattr(coordinator, "load_bridge_config", lambda path: object())
    monkeypatch.setattr(coordinator, "local_peer", peer)
    assert commands.run("team", ["inbox"]) == 2
    err = capsys.readouterr().err
    assert "credentials_missing" in err and "/secret" not in err

    class Down(FakePool):
        async def connect(self, peer):
            raise ConnectionRefusedError("connect to 127.0.0.1:8765 refused")

    monkeypatch.setattr(coordinator, "local_peer", lambda config, principal: object())
    monkeypatch.setattr(coordinator, "MCPClientPool", Down)
    assert commands.run("mcp", ["tools"]) == 2
    assert "8765" not in capsys.readouterr().err


def test_repl_send_and_inbox(daemon, capsys):
    assert commands.repl_command("/send", "core coordinator status: all green")
    assert FakePool.calls[-1][1]["request"]["body"] == "status: all green"
    assert commands.repl_command("/inbox", "")
    assert FakePool.calls[-1] == ("team_messages", {})
    assert commands.repl_command("/send", "core") and "/send" in capsys.readouterr().err
    assert not commands.repl_command("/model", "")


def test_rejected_call_shows_the_bounded_error_text():
    rejected = SimpleNamespace(
        structuredContent=None,
        isError=True,
        content=[SimpleNamespace(text="content\n  Field required\x1b[31m" + "x" * 3000)],
    )
    error = coordinator._structured(rejected)["error"]
    assert error["code"] == "tool_error"
    assert error["message"].startswith("content\n  Field required\\u001b[31m")
    assert len(error["message"]) <= coordinator.ERROR_TEXT_LIMIT + 10


def test_response_without_structured_content_stays_invalid():
    response = SimpleNamespace(structuredContent=None, isError=False, content=[])
    assert coordinator._structured(response) == {"error": {"code": "invalid_response"}}


class TurnPool(FakePool):
    replies: list = []

    async def call(self, peer_id, tool, arguments):
        FakePool.calls.append((tool, arguments))
        return SimpleNamespace(structuredContent=TurnPool.replies.pop(0))


async def test_ask_submits_one_agent_task_and_waits_for_its_end(daemon, monkeypatch):
    monkeypatch.setattr(coordinator, "MCPClientPool", TurnPool)
    TurnPool.replies = [
        {"id": "x", "state": "created", "approval_required": True, "local_approval_url": "u"},
        {"id": "x", "state": "running"},
        {"id": "x", "state": "completed", "result": {"text": "ok"}},
    ]
    approvals, sleeps = [], []

    async def sleep(seconds):
        sleeps.append(seconds)

    task = await coordinator.ask(
        "openrouter", "hi", cwd="/w", timeout=30, on_approval=approvals.append, sleep=sleep
    )
    assert task["state"] == "completed" and approvals == ["u"] and len(sleeps) == 2
    (tool, arguments), *polls = FakePool.calls
    request = arguments["request"]
    assert tool == "task_request" and request["operation"] == "agent.execute"
    assert request["arguments"] == {
        "agent": "openrouter",
        "prompt": "hi",
        "cwd": "/w",
        "timeout": 30,
    }
    assert request["task_id"] == request["idempotency_key"]
    assert polls == [("task_get", {"task_id": request["task_id"]})] * 2


async def test_ask_gives_up_waiting_but_never_resends(daemon, monkeypatch):
    monkeypatch.setattr(coordinator, "MCPClientPool", TurnPool)
    TurnPool.replies = [{"id": "x", "state": "running"}] * 3
    now = iter([0, 0, 1000])

    async def sleep(_seconds):
        return None

    with pytest.raises(KirosError) as exc:
        await coordinator.ask(
            "qwen", "hi", cwd="/w", timeout=1, clock=lambda: next(now), sleep=sleep
        )
    assert exc.value.key == "send.unconfirmed"
    assert [tool for tool, _ in FakePool.calls].count("task_request") == 1


def _inventory(**extra):
    return {
        "agents": [
            {
                "id": "qwen",
                "kind": "qwen_acp",
                "visible_handoff": {"permission": {"authorized": True}},
            },
            {
                "id": "openrouter",
                "kind": "openrouter_api",
                "configured_model": "particle-ai/particle-1:free",
                "selectable_models": [
                    {"id": "particle-ai/particle-1:free", "paid": False, "tools": True},
                    {"id": "nvidia/x:free", "paid": False, "tools": False},
                ],
                "tool_operations": ["file.read", "file.list"],
                "visible_handoff": {"permission": {"authorized": True}},
                **extra,
            },
            "junk",
        ]
    }


async def test_engine_is_the_permitted_openrouter_agent_with_its_choices(daemon):
    FakePool.reply = _inventory()
    engine = await coordinator.engine()
    assert engine.agent == "openrouter"
    assert engine.configured_model == "particle-ai/particle-1:free"
    assert [m.id for m in engine.models] == ["particle-ai/particle-1:free", "nvidia/x:free"]
    assert engine.model("nvidia/x:free").tools is False
    assert engine.tool_operations == ("file.read", "file.list")


async def test_engine_missing_denied_or_too_old(daemon):
    FakePool.reply = _inventory(visible_handoff={"permission": {"authorized": False}})
    with pytest.raises(KirosError) as exc:
        await coordinator.engine()
    assert exc.value.key == "engine.missing"
    inventory = _inventory()
    del inventory["agents"][1]["selectable_models"]
    FakePool.reply = inventory
    with pytest.raises(KirosError) as exc:
        await coordinator.engine()
    assert exc.value.key == "engine.old"


def test_turn_request_carries_model_and_tool_scope():
    plain = coordinator.turn_request("openrouter", "p", cwd="/w", timeout=5)["request"]
    assert "model" not in plain["arguments"] and "mcp_operations" not in plain["arguments"]
    reads = coordinator.turn_request(
        "openrouter", "p", cwd="/w", timeout=5, model="m:free", tools=("file.read", "file.list")
    )["request"]["arguments"]
    assert reads["model"] == "m:free"
    assert reads["mcp_operations"] == ["file.read", "file.list"]
    assert reads["local_tools"] is False
    writes = coordinator.turn_request(
        "openrouter", "p", cwd="/w", timeout=5, tools=("file.read", "file.write")
    )["request"]["arguments"]
    assert writes["local_tools"] is True


def test_default_principal_is_kiros_once_kirabridge_knows_it(monkeypatch):
    configs = iter([SimpleNamespace(principals={"local": 1, "kiros": 2}), SimpleNamespace()])
    monkeypatch.setattr(coordinator, "load_bridge_config", lambda path: next(configs))
    assert coordinator.default_principal() == "kiros"
    assert coordinator.default_principal() == "local"

    def broken(path):
        raise OSError("no config")

    monkeypatch.setattr(coordinator, "load_bridge_config", broken)
    assert coordinator.default_principal() == "local"


REQUEST = {
    "id": "m1",
    "sender": "local",
    "recipient": "kiros",
    "conversation_id": "c1",
    "kind": "work",
    "body": "Fasse README.md zusammen.",
    "acknowledged": None,
    "receipt": "r1",
}


@pytest.mark.parametrize("principal", ["kiros", "local"])
def test_addressed_plain_input_never_claims_equal_messages(daemon, principal):
    FakePool.reply = {"messages": [REQUEST, {**REQUEST, "id": "m2"}]}
    assert asyncio.run(coordinator.addressed(REQUEST["body"], principal=principal)) is None
    assert FakePool.calls == []


def test_answer_replies_once_to_the_sender(daemon):
    asyncio.run(coordinator.answer(REQUEST, "x" * 70000, principal="kiros"))
    ((tool, arguments),) = FakePool.calls
    message = arguments["message"]
    assert tool == "message_send"
    assert message["recipient"] == "local" and message["reply_to"] == "m1"
    assert message["kind"] == "answer" and message["conversation_id"] == "c1"
    assert message["idempotency_key"] == "kiros-answer-m1"
    assert len(message["body"]) == coordinator.ANSWER_LIMIT


TEAM_ITEM = {
    "source": "team",
    "id": "tm-1",
    "from": "codex",
    "to": "kiros",
    "kind": "question",
    "thread": "kirabridge-team",
    "acknowledged": False,
    "body": "Teamfrage",
    "body_truncated": False,
}


def test_addressed_does_not_search_other_pages_by_text(daemon):
    FakePool.by_tool = {
        "message_receive": {"messages": []},
        "team_messages": [
            {
                "items": [{**TEAM_ITEM, "acknowledged": True}, {**TEAM_ITEM, "source": "direct"}],
                "next": {"after_team": 7, "after_direct": 3},
                "more": True,
            },
            {"items": [TEAM_ITEM], "next": {"after_team": 8, "after_direct": 3}, "more": False},
        ],
        "team_message_ack": {"id": "tm-1"},
    }
    found = asyncio.run(coordinator.addressed("Teamfrage", principal="kiros"))
    assert found is None
    assert FakePool.calls == []


def test_addressed_skips_truncated_or_answered_team_items(daemon):
    FakePool.by_tool = {
        "message_receive": {"messages": []},
        "team_messages": {
            "items": [{**TEAM_ITEM, "body_truncated": True}, {**TEAM_ITEM, "kind": "answer"}],
            "more": False,
        },
    }
    assert asyncio.run(coordinator.addressed("Teamfrage", principal="kiros")) is None


def test_answer_to_a_team_request_goes_back_into_the_team(daemon):
    message = {"id": "tm-1", "sender": "codex", "team_id": "kirabridge-team", "source": "team"}
    asyncio.run(coordinator.answer(message, "7", principal="kiros"))
    ((tool, arguments),) = FakePool.calls
    request = arguments["request"]
    assert tool == "team_message_send"
    assert request["team_id"] == "kirabridge-team" and request["recipient"] == "codex"
    assert request["kind"] == "answer" and request["reply_to"] == "tm-1"
    assert request["idempotency_key"] == "kiros-answer-tm-1" and request["body"] == "7"


TM = "tm-" + "a" * 32
NOTE_LINE = f"Wie viele Tage? [Team kirabridge-team, Nachricht {TM}; Antwort mit: team send]"


@pytest.fixture
def bound_request(daemon, monkeypatch):
    row = dict(
        id=TM,
        team_id="kirabridge-team",
        sender="codex",
        sender_session="codex#1",
        recipient="kiros",
        recipient_session="kiros#1",
        kind="question",
        body="Wie viele Tage?",
        acknowledged=None,
    )
    FakePool.by_tool = {
        "session_whoami": {"principal": "kiros", "session": "kiros#1"},
        "queue_entry": dict(
            id=TM,
            target="kiros",
            state="queued",
            revision="r",
            delivery_active=False,
            counts_toward_pending=False,
            awaiting_ack=False,
            archive=None,
            hold=None,
            withdrawal=None,
        ),
        "message_get": row,
        "team_message_ack": {**row, "acknowledged": 1},
    }

    async def claim(pool, **fields):
        assert len(FakePool.peers) == 1
        assert fields["message_id"] == TM
        assert fields["sender_session"] == "codex#1" and fields["recipient_session"] == "kiros#1"
        assert fields["revision"] == "r"
        FakePool.calls.append(("claim", fields))
        return {**fields, "state": "newly_claimed"}

    monkeypatch.setattr(coordinator.kiros_api, "claim_team_turn", claim, raising=False)
    return row


def test_addressed_claim_before_ack_and_session_reply(bound_request):
    found = asyncio.run(coordinator.addressed(NOTE_LINE, principal="kiros"))
    assert found == {**bound_request, "source": "team"}
    assert [tool for tool, _ in FakePool.calls] == [
        "session_whoami",
        "queue_entry",
        "message_get",
        "claim",
        "team_message_ack",
    ]
    asyncio.run(coordinator.answer(found, "7", principal="kiros"))
    request = FakePool.calls[-1][1]["request"]
    assert request["reply_to"] == TM and request["recipient_session"] == "codex#1"


@pytest.mark.parametrize(
    "change",
    [
        {"body": "anders"},
        {"recipient": "claude"},
        {"acknowledged": 1.0},
        {"kind": "answer"},
        {"id": "other"},
        {"team_id": "other"},
        {"sender_session": None},
        {"recipient_session": "kiros#2"},
    ],
)
def test_addressed_refuses_wrong_binding(bound_request, change):
    bound_request.update(change)
    with pytest.raises(KirosError):
        asyncio.run(coordinator.addressed(NOTE_LINE, principal="kiros"))
    assert not {"claim", "team_message_ack"}.intersection(tool for tool, _ in FakePool.calls)


def test_refused_claim_never_acknowledges(bound_request, monkeypatch):
    monkeypatch.delattr(coordinator.kiros_api, "claim_team_turn")
    with pytest.raises(KirosError):
        asyncio.run(coordinator.addressed(NOTE_LINE, principal="kiros"))
    assert "team_message_ack" not in [tool for tool, _ in FakePool.calls]


def test_refused_ack_is_not_manual_input(bound_request):
    FakePool.by_tool["team_message_ack"] = {"error": {"code": "unknown"}}
    with pytest.raises(KirosError):
        asyncio.run(coordinator.addressed(NOTE_LINE, principal="kiros"))
    assert len([1 for tool, _ in FakePool.calls if tool == "team_message_ack"]) == 1


@pytest.mark.parametrize("stage", ["connect", "task_request", "task_get"])
async def test_shared_turn_deadline_never_resends(daemon, monkeypatch, stage):
    monkeypatch.setattr(coordinator, "TURN_GRACE", 0)
    monkeypatch.setattr(coordinator, "POLL_INTERVAL", 0)
    requests = []

    class SlowPool(FakePool):
        async def connect(self, peer):
            if stage == "connect":
                await asyncio.Event().wait()

        async def call(self, peer_id, tool, arguments):
            requests.append(tool)
            if stage == tool:
                await asyncio.Event().wait()
            return SimpleNamespace(structuredContent={"state": "running"})

    with pytest.raises(KirosError) as error:
        await coordinator.ask("qwen", "hi", cwd="/w", timeout=0.05, pool_factory=SlowPool)
    assert error.value.key == "send.unconfirmed"
    assert requests.count("task_request") == int(stage != "connect")
    assert requests.count("task_get") == int(stage == "task_get")
