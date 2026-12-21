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
    FakePool.by_tool["session_whoami"] = {"principal": "local", "session": None}
    argv = ["call", "team_work_create", json.dumps(work)]
    assert commands.run("mcp", argv) == 2
    assert FakePool.calls == [("session_whoami", {})]

    FakePool.by_tool["session_whoami"]["team_expected_sender_v1"] = True
    assert commands.run("mcp", argv) == 0
    sender = {"principal": "local", "session": None}
    assert FakePool.calls[-1] == ("team_work_create", {**work, "expected_sender": sender})
    work["expected_sender"] = {"principal": "other", "session": None}
    assert commands.run("mcp", ["call", "team_work_create", json.dumps(work)]) == 2
    assert FakePool.calls[-1] == ("session_whoami", {})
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


async def test_order_submits_fixed_task_id_and_returns_if_approval_is_required(daemon, monkeypatch):
    monkeypatch.setattr(coordinator, "MCPClientPool", TurnPool)
    TurnPool.replies = [
        {"principal": "local", "session": None},
        {"state": "created", "approval_required": True},
    ]
    task = await coordinator.ask(
        "openrouter",
        "hi",
        cwd="/w",
        timeout=30,
        task_id="kiros-order-existing",
        wait_for_approval=False,
    )
    identity, (tool, arguments) = FakePool.calls
    assert identity == ("session_whoami", {})
    assert tool == "task_request" and task["approval_required"] is True
    assert task["id"] == arguments["request"]["task_id"] == arguments["request"]["idempotency_key"]


async def test_order_rejects_an_outcome_for_another_task(daemon, monkeypatch):
    monkeypatch.setattr(coordinator, "MCPClientPool", TurnPool)
    TurnPool.replies = [
        {"principal": "local", "session": None},
        {"id": "different", "state": "completed", "result": {"text": "elsewhere"}},
    ]
    with pytest.raises(KirosError) as error:
        await coordinator.ask(
            "openrouter", "hi", cwd="/w", timeout=30, task_id="kiros-order-existing"
        )
    assert error.value.key == "send.unconfirmed"
    assert [tool for tool, _ in FakePool.calls] == ["session_whoami", "task_request"]


async def test_order_rejects_the_wrong_account_before_dispatch(daemon, monkeypatch):
    monkeypatch.setattr(coordinator, "MCPClientPool", TurnPool)
    TurnPool.replies = [{"principal": "local", "session": None}]
    with pytest.raises(KirosError) as error:
        await coordinator.ask(
            "openrouter",
            "hi",
            cwd="/w",
            timeout=30,
            task_id="kiros-order-existing",
            principal="housekeeper",
        )
    assert error.value.key == "work.wrong_account"
    assert FakePool.calls == [("session_whoami", {})]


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


def overview_data():
    FakePool.by_tool = {
        "team_get": {
            "id": "core",
            "coordinator": "alice",
            "members": {
                "alice": {"active": True, "role": "coordinator"},
                "bob": {"active": True, "role": "worker"},
            },
        },
        "team_session_get": {
            "sessions": [
                {
                    "team_id": "core",
                    "principal": "bob",
                    "state": "active",
                    "session_id": "s1",
                    "work_id": "tw-1",
                    "cwd": "PRIVATE",
                },
            ]
        },
        "team_work_list": {
            "compact": True,
            "truncated": False,
            "work": [
                {
                    "team_id": "core",
                    "assignee": "bob",
                    "id": "tw-1",
                    "seq": 7,
                    "state": "blocked",
                    "title": "Check\nlinks\x1b[2J",
                    "parent_id": "tw-0",
                    "body": "PRIVATE",
                    "result": "PRIVATE",
                    "error": "missing_input",
                    "evidence": {
                        "kind": "core_task_observation",
                        "core_task_id": "task-1",
                        "native_evidence": {"prompt": "PRIVATE"},
                    },
                },
            ],
        },
    }


def test_overview_reads_only_team_data_and_keeps_states_separate(daemon, capsys):
    from kiros.cli import main

    overview_data()
    assert (
        main(
            [
                "--lang",
                "en",
                "team",
                "overview",
                "core",
                "--principal",
                "alice",
                "--bridge-config",
                "fixture.toml",
            ]
        )
        == 0
    )
    assert daemon == {"principal": "alice", "config_path": "fixture.toml"}
    assert len(FakePool.peers) == 1
    assert FakePool.calls == [
        ("team_get", {"team_id": "core"}),
        ("team_session_get", {"team_id": "core", "member": "*"}),
        ("team_work_list", {"team_id": "core", "compact": True, "limit": 50}),
    ]
    text = capsys.readouterr().out
    assert "Coordinator alice" in text and "alice · Session unknown" in text
    assert "bob · Session active → tw-1" in text
    assert r"[blocked] tw-1 Check links\u001b[2J" in text
    assert "Blocker missing_input" in text and "Parent tw-0" in text
    assert "Dependencies unknown" in text and "Evidence core_task_observation, task-1" in text
    assert "Usage unknown · Budget unknown" in text
    assert "PRIVATE" not in text and "\x1b" not in text


@pytest.mark.parametrize("as_json", [True, False])
def test_overview_one_compact_page_even_with_more_work(daemon, capsys, as_json):
    overview_data()
    page = FakePool.by_tool["team_work_list"]
    first = page["work"][0]
    page.update(truncated=True, next_cursor=50, work=[dict(first, id=f"tw-{i}") for i in range(50)])
    argv = ["overview", "core"] + (["--json"] if as_json else [])
    assert commands.run("team", argv) == 0
    raw = capsys.readouterr().out
    assert "PRIVATE" not in raw
    assert [args for tool, args in FakePool.calls if tool == "team_work_list"] == [
        {"team_id": "core", "compact": True, "limit": 50}
    ]
    if as_json:
        data = json.loads(raw)
        assert data["truncated"] is True
        assert data["tokens"] is None and data["budget"] is None
        assert data["session_scope"] == "team"
        assert data["members"]["bob"]["session"]["session_id"] == "s1"
        assert len(data["members"]["bob"]["work"]) == 50
    else:
        assert "Weitere Aufgaben wurden nicht geladen" in raw
        assert "Keine Aufgabe im Auszug" in raw and "Keine Aufgaben" not in raw


@pytest.mark.parametrize(
    "legacy",
    [
        {"work": [{"body": "PRIVATE"}], "next_cursor": 1},
        {"error": {"code": "invalid_arguments"}},
        {
            "error": {
                "code": "tool_error",
                "message": "unexpected keyword argument 'compact' PRIVATE",
            }
        },
    ],
)
def test_overview_old_host_never_retries_or_displays_history(daemon, capsys, legacy):
    overview_data()
    FakePool.by_tool["team_work_list"] = legacy
    assert commands.run("team", ["overview", "core", "--json"]) == 2
    output = capsys.readouterr()
    assert not output.out and "kompakte Teamübersicht" in output.err
    assert "PRIVATE" not in output.err
    assert [tool for tool, _ in FakePool.calls].count("team_work_list") == 1


@pytest.mark.parametrize("as_json", [True, False])
def test_overview_evidenced_figures_and_bounded_display(daemon, capsys, as_json):
    overview_data()
    page = FakePool.by_tool["team_work_list"]
    row = page["work"][0]
    row.update(
        usage={
            "input_tokens": 42,
            "output_tokens": False,
            "prompt_tokens": -3,
            "completion_tokens": 0,
            "secret": "PRIVATE",
        },
        budget={
            "remaining_usd": 0,
            "spent_usd": float("nan"),
            "limit_usd": 20.25,
            "remaining_tokens": 9,
            "limit_tokens": 100,
            "raw": "PRIVATE",
        },
        title="a" * 200 + "END",
        error="x" * 256 + "END",
        depends_on=["d" * 160] * 20,
    )
    argv = ["overview", "core"] + (["--json"] if as_json else [])
    assert commands.run("team", argv) == 0
    raw = capsys.readouterr().out
    assert "PRIVATE" not in raw and "NaN" not in raw
    if as_json:
        data = json.loads(raw)
        assert data["tokens"] is None and data["budget"] is None
        task = data["members"]["bob"]["work"][0]
        assert task["usage"] == {"input_tokens": 42, "completion_tokens": 0}
        assert task["budget"] == {
            "remaining_usd": 0,
            "limit_usd": 20.25,
            "remaining_tokens": 9,
            "limit_tokens": 100,
        }
    else:
        assert "completion_tokens=0" in raw and "limit_usd=20.25" in raw
        assert "input_tokens=42" in raw and "remaining_usd=0" in raw
        assert "output_tokens" not in raw and "END" not in raw and "…" in raw


def test_overview_repl_restricted_member_sees_only_own_session(daemon, capsys):
    overview_data()
    FakePool.by_tool["team_session_get"] = [
        {"error": {"code": "team_role_denied"}},
        {"session": {"team_id": "core", "principal": "alice", "state": "idle"}},
    ]
    assert commands.repl_command("/overview", "core")
    text = capsys.readouterr().out
    assert "nur eigene Sitzung sichtbar" in text and "alice · Sitzung idle" in text
    assert "bob · Sitzung unbekannt" in text and "Tokens unbekannt · Budget unbekannt" in text
    assert FakePool.calls[2] == ("team_session_get", {"team_id": "core"})


@pytest.mark.parametrize(
    "bad",
    [
        {"error": {"code": "forbidden", "message": "PRIVATE"}},
        {"work": [{"team_id": "foreign", "id": "PRIVATE"}], "truncated": False},
        {"work": [], "truncated": "false"},
        {"work": [{"team_id": "core", "assignee": "bob", "id": "tw"}] * 51, "truncated": True},
        {"work": "PRIVATE", "truncated": False},
    ],
)
def test_overview_fails_without_partial_or_raw_output(daemon, capsys, bad):
    overview_data()
    FakePool.by_tool["team_work_list"] = bad
    assert commands.run("team", ["overview", "core"]) == 2
    out = capsys.readouterr()
    assert not out.out and out.err and "PRIVATE" not in out.err


def test_overview_preserves_compact_host_selection(daemon, capsys):
    overview_data()
    page = FakePool.by_tool["team_work_list"]
    first = page["work"][0]
    first["state"] = "completed"
    first["error"] = None
    page["work"].extend(
        [
            {"team_id": "core", "assignee": "bob", "id": "tw-2", "state": "completed"},
            {
                "team_id": "core",
                "assignee": "bob",
                "id": "tw-3",
                "state": "blocked",
                "evidence": {"reason": "session_not_available"},
            },
            {
                "team_id": "core",
                "assignee": "bob",
                "id": "tw-4",
                "state": "running",
                "depends_on": ["tw-3"],
            },
            {
                "team_id": "core",
                "assignee": "bob",
                "id": "tw-5",
                "state": "completed",
                "evidence": {"kind": "assignee_report", "result_sha256": "a" * 64},
            },
        ]
    )
    assert commands.run("team", ["overview", "core"]) == 0
    text = capsys.readouterr().out
    assert "[completed] tw-1" in text and "tw-2" in text
    assert "[blocked] tw-3" in text and "Blocker session_not_available" in text
    assert "[running] tw-4" in text and "Abhängigkeiten tw-3" in text
    assert "[completed] tw-5" in text and "assignee_report, result_sha256=aaaaaaaaaaaa…" in text


def test_overview_empty_board_and_no_session_are_not_zero_usage(daemon, capsys):
    overview_data()
    FakePool.by_tool["team_session_get"] = {"sessions": []}
    FakePool.by_tool["team_work_list"] = {"work": [], "truncated": False}
    assert commands.run("team", ["overview", "core"]) == 0
    text = capsys.readouterr().out
    assert text.count("Keine Aufgaben") == 2 and text.count("Sitzung unbekannt") == 2
    assert "Tokens unbekannt" in text and "Budget unbekannt" in text


@pytest.mark.parametrize("route", ["task", "ack", "mcp", "codex-once"])
async def test_bound_connection_refuses_another_window_before_dispatch(
    daemon, monkeypatch, tmp_path, route
):
    peer = SimpleNamespace(session="kiros#1:private-key")
    monkeypatch.setattr(coordinator, "local_peer", lambda *_: peer)
    FakePool.by_tool["session_whoami"] = {"principal": "kiros", "session": "kiros#2"}
    with pytest.raises(KirosError) as error:
        if route == "task":
            await coordinator.ask("fake", "test", cwd=str(tmp_path), timeout=1, principal="kiros")
        elif route == "codex-once":
            await coordinator.codex_team_once(
                "core", "tm-test", executable=tmp_path / "absent", cwd=tmp_path, config_path=None
            )
        else:
            tool = "message_ack" if route == "ack" else "team_work_create"
            await coordinator.call(tool, {}, principal="kiros")
    assert error.value.key in {"work.sender_mismatch", "codex.session_invalid"}
    assert FakePool.calls == [("session_whoami", {})]


async def test_other_bound_tools_do_not_require_team_sender_support(daemon, monkeypatch):
    peer = SimpleNamespace(session="kiros#1:private-key")
    monkeypatch.setattr(coordinator, "local_peer", lambda *_: peer)
    FakePool.by_tool["session_whoami"] = {"principal": "local", "session": "kiros#1"}
    assert await coordinator.call("message_ack", {"message_id": "test"}) == {"ok": True}
    assert FakePool.calls == [("session_whoami", {}), ("message_ack", {"message_id": "test"})]


WORK_ID = "tw-" + "0a" * 16
DETAIL = ["overview", "core", "--work-id", WORK_ID, "--json"]
GET_WORK = ("team_work_get", {"team_id": "core", "work_id": WORK_ID})


def work_row(**changes):
    return {
        "team_id": "core",
        "id": WORK_ID,
        "state": "accepted_manual",
        "assignee": "codex",
        "assignee_session": "codex#2",
        "claimed": 10.0,
        "session_generation": 0,
        "error": None,
        "title": "PRIVATE",
        "result": "PRIVATE",
        "body": "PRIVATE",
        "progress": {"summary": "PRIVATE"},
        "evidence": {
            "kind": "assignee_receipt",
            "principal": "codex",
            "worker_session": "codex#2",
            "session_generation": 0,
            "native_evidence": {"token": "PRIVATE"},
        },
        **changes,
    }


def detail_json(capsys, row):
    FakePool.by_tool = {"team_work_get": row}
    assert commands.run("team", DETAIL) == 0
    assert FakePool.calls == [GET_WORK]
    captured = capsys.readouterr()
    assert "PRIVATE" not in captured.out + captured.err
    return json.loads(captured.out)


def test_overview_direct_outside_page(daemon, capsys):
    assert detail_json(capsys, work_row()) == {
        "team_id": "core",
        "work_id": WORK_ID,
        "state": "accepted_manual",
        "assignee_session": "codex#2",
        "worker_session": "codex#2",
        "session_generation": 0,
        "acceptance": "recorded",
        "activity": "unknown",
        "live": "unknown",
        "evidence_status": "recorded",
    }


def test_overview_direct_repl_target_only(daemon, capsys):
    FakePool.by_tool["team_work_get"] = work_row(state="queued_manual", claimed=None, evidence={})
    assert commands.repl_command("/overview", f"core --work-id {WORK_ID}")
    assert FakePool.calls == [GET_WORK]
    out = capsys.readouterr().out
    assert out.count("codex#2") == 1 and WORK_ID in out and "PRIVATE" not in out
    assert "Annahme  unbekannt" in out and "Arbeit  unbekannt" in out


@pytest.mark.parametrize(
    ("proof", "status"),
    [
        ({"worker_session": "codex#1"}, "inconsistent"),
        ({"principal": "claude"}, "inconsistent"),
        ({"session_generation": False}, "inconsistent"),
        ({"worker_session": None}, "missing"),
        ({"session_generation": None}, "missing"),
        ({"session_generation": 1}, "stale"),
        ({"stale": True}, "stale"),
    ],
)
def test_overview_direct_unproved_worker(daemon, capsys, proof, status):
    row = work_row()
    row["evidence"].update(proof)
    data = detail_json(capsys, row)
    assert data["assignee_session"] == "codex#2"
    assert data["worker_session"] is data["session_generation"] is None
    assert data["acceptance"] == data["activity"] == data["live"] == "unknown"
    assert data["evidence_status"] == status


def test_overview_direct_role_only(daemon, capsys):
    data = detail_json(capsys, work_row(assignee_session=None, evidence={}, started=8))
    assert data["worker_session"] is data["assignee_session"] is None
    assert data["activity"] == data["acceptance"] == "unknown"


@pytest.mark.parametrize("claimed", [10, None, 21])
def test_overview_direct_terminal_report(daemon, capsys, claimed):
    row = work_row(state="failed", finished=20, claimed=claimed, error="PRIVATE")
    row["evidence"].update(kind="assignee_report", project_completion_verified=False)
    data = detail_json(capsys, row)
    assert data["live"] == "unknown"
    assert data["activity"] == ("worker_report" if claimed == 10 else "unknown")
    assert data["evidence_status"] == ("historical" if claimed == 10 else "inconsistent")


@pytest.mark.parametrize(
    ("state", "core", "activity"),
    [
        ("running", "team-" + WORK_ID, "core_running"),
        ("running", "PRIVATE", "unknown"),
        ("accepted", "team-" + WORK_ID, "unknown"),
        ("processing_result", "team-" + WORK_ID, "core_completed"),
    ],
)
def test_overview_direct_core(daemon, capsys, state, core, activity):
    row = work_row(
        state=state,
        assignee_session=None,
        claimed=None,
        started=1,
        core_task_id="team-" + WORK_ID,
        evidence={
            "kind": "core_task_observation",
            "core_task_id": core,
            "core_state": "completed" if state == "processing_result" else state,
        },
    )
    data = detail_json(capsys, row)
    assert data["worker_session"] is None and data["activity"] == activity
    assert data["live"] == "unknown"


@pytest.mark.parametrize(
    "changes",
    [
        {"team_id": "other"},
        {"id": "tw-" + "b" * 32},
        {"state": "PRIVATE"},
        {"error": {"message": "PRIVATE"}},
    ],
)
def test_overview_direct_bad_response(daemon, capsys, changes):
    FakePool.by_tool["team_work_get"] = work_row(**changes)
    assert commands.run("team", DETAIL) == 2
    assert FakePool.calls == [GET_WORK]
    captured = capsys.readouterr()
    assert not captured.out and "PRIVATE" not in captured.err


@pytest.mark.parametrize("value", ["", "tw-abc", WORK_ID + "0", "tw-" + "A" * 32])
def test_overview_direct_invalid_id(daemon, value):
    assert commands.run("team", ["overview", "core", "--work-id", value]) == 2
    assert not FakePool.peers


@pytest.mark.parametrize("session", ["codex#1", "codex#2", None])
def test_overview_direct_bound_reader(daemon, monkeypatch, session, capsys):
    monkeypatch.setattr(
        coordinator, "local_peer", lambda *_: SimpleNamespace(session="codex#1:PRIVATE")
    )
    FakePool.by_tool = {
        "session_whoami": {"principal": "local", "session": session},
        "team_work_get": work_row(),
    }
    ok = session == "codex#1"
    assert commands.run("team", [*DETAIL, "--principal", "local"]) == (0 if ok else 2)
    assert FakePool.calls == [("session_whoami", {})] + ([GET_WORK] if ok else [])
    captured = capsys.readouterr()
    assert "PRIVATE" not in captured.out + captured.err


def test_overview_direct_no_retry(daemon, monkeypatch, capsys):
    async def lost(self, peer, tool, arguments):
        FakePool.calls.append((tool, arguments))
        raise TimeoutError("PRIVATE")

    monkeypatch.setattr(FakePool, "call", lost)
    assert commands.run("team", DETAIL) == 2
    assert FakePool.calls == [GET_WORK]
    assert "PRIVATE" not in capsys.readouterr().err


def progress_proof(**changes):
    return {
        "seq": 17,
        "principal": "codex",
        "worker_session": "codex#2",
        "session_generation": 0,
        "status": "progress",
        "summary": "PRIVATE",
        "history": ["PRIVATE"],
        **changes,
    }


@pytest.mark.parametrize(
    ("status", "activity", "de", "en"),
    [
        ("progress", "reported_progress", "Fortschritt gemeldet", "Progress reported"),
        ("blocked", "reported_blocker", "Blocker gemeldet", "Blocker reported"),
    ],
)
def test_overview_direct_targeted_report(daemon, capsys, status, activity, de, en):
    from kiros import i18n, overview_work

    data = detail_json(capsys, work_row(progress_evidence=progress_proof(status=status)))
    assert data["activity"] == activity and data["live"] == "unknown"
    assert data["state"] == "accepted_manual" and data["acceptance"] == "recorded"
    assert "progress_evidence" not in data
    for language, label in (("de", de), ("en", en)):
        i18n.set_language(language)
        text = overview_work.render(data)
        assert label in text and "PRIVATE" not in text


@pytest.mark.parametrize(
    "proof",
    [
        None,
        [],
        {},
        progress_proof(stale=True),
        progress_proof(principal="claude"),
        progress_proof(worker_session="codex#1"),
        progress_proof(worker_session=None),
        progress_proof(session_generation=1),
        progress_proof(session_generation=False),
        progress_proof(session_generation=0.0),
        progress_proof(status="completed"),
        progress_proof(status=["blocked"]),
        progress_proof(seq=0),
        progress_proof(seq=-1),
        progress_proof(seq=True),
        progress_proof(seq="17"),
        progress_proof(seq=1.5),
    ],
)
def test_overview_direct_invalid_report_preserves_receipt(daemon, capsys, proof):
    data = detail_json(capsys, work_row(progress_evidence=proof))
    assert data["activity"] == data["live"] == "unknown"
    assert data["acceptance"] == "recorded" and data["worker_session"] == "codex#2"


@pytest.mark.parametrize(
    "changes",
    [
        {"assignee_session": None},
        {"evidence": {}},
        {"claimed": None},
        {"state": "queued_manual"},
        {"state": "completed"},
        {"session_generation": 1},
        {"assignee_session": "codex#1"},
        {"stale": True},
    ],
)
def test_overview_direct_report_needs_targeted_receipt(daemon, capsys, changes):
    data = detail_json(capsys, work_row(progress_evidence=progress_proof(), **changes))
    assert data["activity"] == data["live"] == "unknown"


async def test_engines_only_offers_granted_api_aliases(daemon):
    inventory = _inventory()
    authorized = {"visible_handoff": {"permission": {"authorized": True}}}
    inventory["agents"].extend(
        [
            {**inventory["agents"][1], "id": "openrouter-project"},
            {"id": "groq", "kind": "groq_api", "configured_model": "groq-model", **authorized},
            {"id": "groq-unconfigured", "kind": "groq_api", **authorized},
            {"id": "groq-denied", "kind": "groq_api", "configured_model": "different"},
            {"id": "broken", "kind": {}},
        ]
    )
    FakePool.reply = inventory
    primary, alternate, groq = await coordinator.engines()
    assert (primary.agent, alternate.agent, groq.agent) == (
        "openrouter",
        "openrouter-project",
        "groq",
    )
    assert alternate.models == primary.models
    assert groq.configured_model == "groq-model" and not groq.tool_operations
    assert FakePool.calls == [("agent_inventory", {})]


@pytest.mark.parametrize("supports_pause", [True, False])
async def test_budget_resume_uses_the_same_task_and_pause_once(daemon, monkeypatch, supports_pause):
    async def no_wait(_):
        pass

    pause_id = "1" * 32

    class BudgetPool(FakePool):
        reads = 0

        async def call(self, peer_id, tool, arguments):
            FakePool.calls.append((tool, arguments))
            if tool == "session_whoami":
                reply = {"principal": "local", "session": "kiros#42"}
                if supports_pause:
                    reply["tollgate_budget_resume_v1"] = True
            elif tool == "task_request":
                assert arguments["request"]["idempotency_key"] == "same-task"
                assert arguments["request"]["arguments"].get("pause_on_budget") is (
                    True if supports_pause else None
                )
                reply = {"id": "same-task", "state": "running"}
            elif tool == "task_get":
                self.reads += 1
                if supports_pause and self.reads <= 2:
                    reply = {
                        "id": "same-task",
                        "state": "running",
                        "evidence": {"event": "tollgate_budget_paused", "pause_id": pause_id},
                    }
                else:
                    reply = {"id": "same-task", "state": "completed", "result": {"text": "ok"}}
            elif tool == "task_resume_budget":
                assert arguments == {"task_id": "same-task", "pause_id": pause_id}
                reply = {"id": "same-task", "resumed": True}
            else:
                pytest.fail(tool)
            return SimpleNamespace(structuredContent=reply)

    monkeypatch.setattr(coordinator, "_expected_session", lambda _: "kiros#42")
    prompts = []

    def prompt():
        prompts.append("continue")

    result = await coordinator.ask(
        "openrouter",
        "hi",
        cwd="/w",
        timeout=30,
        task_id="same-task",
        sleep=no_wait,
        pool_factory=BudgetPool,
        on_budget_pause=prompt,
        clock=lambda: 120.0 * len(prompts),
    )
    assert result["state"] == "completed"
    tools = [tool for tool, _ in FakePool.calls]
    assert tools.count("task_request") == 1
    assert result.get("budget_pause_seconds", 0) == 120 * int(supports_pause)
    assert tools.count("task_resume_budget") == len(prompts) == int(supports_pause)


def test_model_prices_are_shown_only_for_confirmed_matching_quotes():
    prices = [
        {
            "component": component,
            "amount": amount,
            "currency": "USD",
            "unit": unit,
            "status": "current",
        }
        for component, amount, unit in (
            ("input", "0.001", "1k_tokens"),
            ("output", "2.50", "1M_tokens"),
        )
    ]
    assert coordinator._model_price({"paid": True, "prices": prices}) == ("1", "2.5")
    assert coordinator._model_price({"paid": False, "prices": prices}) is None
    assert coordinator._model_price({"paid": True, "prices": prices + prices[:1]}) is None
    assert coordinator._model_price({"paid": True, "prices": prices[:1]}) is None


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
