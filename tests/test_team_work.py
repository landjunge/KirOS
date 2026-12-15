"""Team work and coordinator commands: existing MCP tools, one send, no replay."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

from kiros import commands, coordinator, team_work
from kiros.errors import KirosError


class Pool:
    calls: list = []
    order: list = []
    principal = "local"
    replies: dict = {}
    failures: dict = {}
    connect_error: Exception | None = None

    def __init__(self, *, call_timeout):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def connect(self, peer):
        Pool.principal = peer.principal
        if Pool.connect_error is not None:
            raise Pool.connect_error

    async def call(self, peer_id, tool, arguments):
        Pool.order.append(tool)
        if tool == "session_whoami":
            if tool in Pool.failures:
                raise Pool.failures[tool]
            reply = Pool.replies.get(
                tool,
                {"principal": Pool.principal, "session": None, "team_expected_sender_v1": True},
            )
            return SimpleNamespace(structuredContent=reply)
        Pool.calls.append((tool, arguments))
        if tool in Pool.failures:
            raise Pool.failures[tool]
        reply = Pool.replies.get(tool, {"ok": True})
        return SimpleNamespace(structuredContent=reply)


@pytest.fixture
def pool(monkeypatch):
    Pool.calls, Pool.order, Pool.replies, Pool.failures = [], [], {}, {}
    Pool.connect_error = None
    seen = {}
    monkeypatch.setattr(coordinator, "MCPClientPool", Pool)
    monkeypatch.setattr(coordinator, "load_bridge_config", lambda path: SimpleNamespace())

    def peer(config, principal):
        seen["principal"] = principal
        return SimpleNamespace(id="daemon", principal=principal)

    monkeypatch.setattr(coordinator, "local_peer", peer)
    return seen


def run(*argv):
    return commands.run("team", list(argv))


def only_call():
    ((tool, arguments),) = Pool.calls
    return tool, arguments["request"]


def test_assign_calls_team_work_create_once(pool, capsys):
    Pool.replies["team_work_create"] = {"id": "tw-1", "state": "queued"}
    assert run("assign", "core", "claude", "Fix login", "Look", "at", "it", "--parent", "tw-0") == 0
    tool, request = only_call()
    assert tool == "team_work_create"
    assert "assignee_session" not in request
    assert request["team_id"] == "core" and request["assignee"] == "claude"
    assert request["title"] == "Fix login" and request["body"] == "Look at it"
    assert request["parent_id"] == "tw-0" and request["idempotency_key"].startswith("kiros-")
    assert json.loads(capsys.readouterr().out) == {"id": "tw-1", "state": "queued"}


TARGETED = ("assign", "core", "codex", "Review", "Check", "--assignee-session", "codex#2")


def test_target_is_separate_from_sender_and_receipt(pool, capsys):
    Pool.replies["session_whoami"] = {
        "principal": "lead",
        "session": "codex#1",
        "team_expected_sender_v1": True,
    }
    queued = {"state": "queued_manual", "assignee_session": "codex#2", "claimed": None}
    Pool.replies["team_work_create"] = queued
    assert run(*TARGETED, "--principal", "lead", "--parent", "tw-0") == 0
    assert pool["principal"] == "lead"
    assert Pool.order == ["session_whoami", "team_work_create"]
    _, request = only_call()
    assert request["assignee"] == "codex" and request["assignee_session"] == "codex#2"
    assert request["parent_id"] == "tw-0"
    assert json.loads(capsys.readouterr().out) == queued


@pytest.mark.parametrize("sid", ["", "codex#0", "codex#01", " codex#1", "thread", "x#12345678"])
def test_invalid_assignment_target_never_connects(pool, capsys, sid):
    assert run(*TARGETED[:-1], sid) == 2
    assert "--assignee-session" in capsys.readouterr().err
    assert not pool and not Pool.order


def test_targeted_assignment_checks_sender_account(pool):
    Pool.replies["session_whoami"] = {"principal": "codex", "session": "codex#2"}
    assert run(*TARGETED, "--principal", "lead") == 2
    assert Pool.order == ["session_whoami"]


@pytest.mark.parametrize("outcome", ["timeout", "session_unauthorized", "invalid_response"])
def test_targeted_assignment_never_falls_back(pool, capsys, outcome):
    if outcome == "timeout":
        Pool.failures["team_work_create"] = TimeoutError()
    else:
        Pool.replies["team_work_create"] = {"error": {"code": outcome}}
    assert run(*TARGETED, "--key", "only-once") == 2
    assert Pool.order == ["session_whoami", "team_work_create"]
    _, request = only_call()
    assert request["assignee_session"] == "codex#2" and request["idempotency_key"] == "only-once"
    output = capsys.readouterr()
    if outcome == "session_unauthorized":
        assert json.loads(output.out)["error"]["code"] == outcome
    else:
        assert "only-once" in output.err


def test_claim_progress_and_complete_send_their_own_tool(pool):
    assert run("claim", "core", "tw-1", "--principal", "claude") == 0
    assert run("progress", "core", "tw-1", "half", "done", "--principal", "claude") == 0
    assert run("progress", "core", "tw-1", "waiting", "--blocked") == 0
    assert run("complete", "core", "tw-1", "all", "good") == 0
    assert run("complete", "core", "tw-1", "no", "luck", "--failed") == 0
    assert run("complete", "core", "tw-1") == 0
    tools = [tool for tool, _ in Pool.calls]
    assert tools == ["team_work_claim"] + ["team_work_progress"] * 2 + ["team_work_complete"] * 3
    requests = [arguments["request"] for _, arguments in Pool.calls]
    assert requests[1]["summary"] == "half done" and requests[1]["status"] == "progress"
    assert requests[2]["status"] == "blocked"
    assert (requests[3]["result"], requests[3]["success"]) == ("all good", True)
    assert (requests[4]["result"], requests[4]["success"]) == ("no luck", False)
    assert (requests[5]["result"], requests[5]["success"]) == ("", True)
    assert all(r["team_id"] == "core" and r["work_id"] == "tw-1" for r in requests)


def test_the_principal_option_selects_the_identity(pool):
    assert run("claim", "core", "tw-1", "--principal", "claude") == 0
    assert pool == {"principal": "claude"}


def test_every_write_gets_its_own_fresh_key(pool):
    assert run("claim", "core", "tw-1") == 0
    assert run("claim", "core", "tw-1") == 0
    first, second = (a["request"]["idempotency_key"] for _, a in Pool.calls)
    assert first != second


def test_an_explicit_key_is_used_unchanged(pool):
    assert run("complete", "core", "tw-1", "done", "--key", "again:1") == 0
    assert only_call()[1]["idempotency_key"] == "again:1"


@pytest.mark.parametrize("key", ["", " x", "a b", "x" * 129, "ü", "a\nb"])
def test_an_invalid_key_sends_nothing(pool, capsys, key):
    assert run("claim", "core", "tw-1", "--key", key) == 2
    assert Pool.calls == []
    assert capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [
        ("assign", "core", "Claude", "t", "b"),
        ("assign", "core", "1x", "t", "b"),
        ("assign", "core", "x" * 81, "t", "b"),
        ("assign", "core", "claude", " ", "b"),
        ("assign", "core", "claude", "t" * 257, "b"),
        ("assign", "core", "claude", "t", " "),
        ("assign", "core", "claude", "t", "b" * 65537),
        ("assign", "core", "claude", "t", "b", "--parent", "a b"),
        ("assign", "x" * 129, "claude", "t", "b"),
        ("claim", "core", ""),
        ("claim", "core", "tw 1"),
        ("progress", "core", "tw-1", "a\nb"),
        ("progress", "core", "tw-1", "x" * 241),
        ("progress", "core", "tw-1", "  "),
        ("progress", "core", "tw-1", "bell\x07"),
        ("complete", "core", "tw-1", "r" * 65537),
    ],
)
def test_invalid_input_never_reaches_the_bridge(pool, capsys, argv):
    assert run(*argv) == 2
    assert Pool.calls == []
    assert capsys.readouterr().err


def test_a_transport_failure_is_reported_with_its_key_and_never_resent(pool, capsys):
    Pool.failures["team_work_complete"] = TimeoutError()
    assert run("complete", "core", "tw-1", "done") == 2
    assert len(Pool.calls) == 1
    key = Pool.calls[0][1]["request"]["idempotency_key"]
    err = capsys.readouterr().err
    assert key in err and "--key" in err


def test_an_unreadable_reply_is_unconfirmed_and_never_resent(pool, capsys):
    Pool.replies["team_work_create"] = {"error": {"code": "invalid_response"}}
    assert run("assign", "core", "claude", "t", "b") == 2
    assert len(Pool.calls) == 1
    assert "--key" in capsys.readouterr().err


def test_a_refusal_is_final_not_unconfirmed(pool, capsys):
    Pool.replies["team_work_claim"] = {"error": {"code": "team_assignee_denied"}}
    assert run("claim", "core", "tw-1") == 2
    assert len(Pool.calls) == 1
    out = json.loads(capsys.readouterr().out)
    assert out == {"error": {"code": "team_assignee_denied"}}


def test_a_failure_before_sending_is_not_reported_as_unconfirmed(pool, capsys):
    Pool.connect_error = OSError("down")
    assert run("claim", "core", "tw-1") == 2
    assert Pool.calls == []
    err = capsys.readouterr().err
    assert "--key" not in err


def test_the_same_key_repeated_by_hand_is_the_same_request(pool):
    first = team_work.complete_request("core", "tw-1", "done", key="k1")
    second = team_work.complete_request("core", "tw-1", "done", key="k1")
    assert first == second


STATUS = {
    "coordinator": "codex",
    "revision": 7,
    "can_manage": True,
    "pending": None,
    "candidates": [
        {"principal": "claude", "session_id": "claude-2", "generation": 3, "state": "idle"},
        {"principal": "qwen", "session_id": "qwen-1", "generation": 0, "state": "idle"},
    ],
    "session": None,
}


def test_coordinator_status_prints_text_and_json(pool, capsys):
    Pool.replies["team_coordinator_status"] = STATUS
    assert run("coordinator", "status", "core") == 0
    text = capsys.readouterr().out
    assert "coordinator codex  revision 7  manage yes" in text
    assert "candidate claude claude-2 generation 3 idle" in text
    assert run("coordinator", "status", "core", "--json") == 0
    assert json.loads(capsys.readouterr().out) == STATUS
    assert [tool for tool, _ in Pool.calls] == ["team_coordinator_status"] * 2
    assert Pool.calls[0][1] == {"team_id": "core"}


def test_coordinator_status_escapes_untrusted_text(pool, capsys):
    Pool.replies["team_coordinator_status"] = {
        **STATUS,
        "candidates": [{"principal": "evil\x1b[31m", "session_id": "x", "generation": 1}],
    }
    assert run("coordinator", "status", "core") == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\\u001b" in out


def test_coordinator_status_error_exits_nonzero(pool, capsys):
    Pool.replies["team_coordinator_status"] = {"error": {"code": "not_found"}}
    assert run("coordinator", "status", "core", "--json") == 2


def test_handoff_binds_to_the_listed_session_revision_and_generation(pool):
    Pool.replies["team_coordinator_status"] = STATUS
    assert run("coordinator", "handoff", "core", "claude", "claude-2", "--state", "plan") == 0
    assert [tool for tool, _ in Pool.calls] == [
        "team_coordinator_status",
        "team_coordinator_handoff",
    ]
    request = Pool.calls[1][1]["request"]
    assert request == {
        "team_id": "core",
        "principal": "claude",
        "session_id": "claude-2",
        "generation": 3,
        "expected_revision": 7,
        "idempotency_key": request["idempotency_key"],
        "work_state": "plan",
    }
    assert request["idempotency_key"].startswith("kiros-")


def test_generation_zero_is_a_valid_listed_generation(pool):
    Pool.replies["team_coordinator_status"] = STATUS
    assert run("coordinator", "handoff", "core", "qwen", "qwen-1") == 0
    assert Pool.calls[1][1]["request"]["generation"] == 0


@pytest.mark.parametrize(
    "change",
    [
        {"can_manage": False},
        {"can_manage": None},
        {"pending": {"principal": "qwen", "session_id": "qwen-1"}},
        {"revision": 0},
        {"revision": True},
        {"revision": "7"},
        {"candidates": []},
        {"candidates": None},
        {"candidates": [{"principal": "claude", "session_id": "claude#9", "generation": 1}]},
        {"candidates": [{"principal": "claude", "session_id": "claude-2", "generation": "3"}]},
        {"candidates": [{"principal": "claude", "session_id": "claude-2", "generation": True}]},
        {"candidates": [{"principal": "claude", "session_id": "claude-2", "generation": -1}]},
        {
            "candidates": [
                {"principal": "claude", "session_id": "claude-2", "generation": 1},
                {"principal": "claude", "session_id": "claude-2", "generation": 2},
            ]
        },
    ],
)
def test_handoff_refuses_when_the_status_does_not_prove_the_target(pool, capsys, change):
    Pool.replies["team_coordinator_status"] = {**STATUS, **change}
    assert run("coordinator", "handoff", "core", "claude", "claude-2") == 2
    assert [tool for tool, _ in Pool.calls] == ["team_coordinator_status"]
    assert capsys.readouterr().err


def test_handoff_stops_when_the_status_is_an_error(pool, capsys):
    Pool.replies["team_coordinator_status"] = {"error": {"code": "team_role_denied"}}
    assert run("coordinator", "handoff", "core", "claude", "claude-2") == 2
    assert [tool for tool, _ in Pool.calls] == ["team_coordinator_status"]


@pytest.mark.parametrize("principal", ["Claude", "1x", "", "a b"])
def test_handoff_rejects_a_malformed_principal_before_any_call(pool, principal):
    assert run("coordinator", "handoff", "core", principal, "claude-2") == 2
    assert Pool.calls == []


def test_a_failed_handoff_is_unconfirmed_and_sent_once(pool, capsys):
    Pool.replies["team_coordinator_status"] = STATUS
    Pool.failures["team_coordinator_handoff"] = TimeoutError()
    assert run("coordinator", "handoff", "core", "claude", "claude-2") == 2
    assert [tool for tool, _ in Pool.calls] == [
        "team_coordinator_status",
        "team_coordinator_handoff",
    ]
    key = Pool.calls[1][1]["request"]["idempotency_key"]
    assert key in capsys.readouterr().err


def test_a_repeated_handoff_with_the_same_key_reuses_it(pool):
    Pool.replies["team_coordinator_status"] = STATUS
    assert run("coordinator", "handoff", "core", "claude", "claude-2", "--key", "h-1") == 0
    assert Pool.calls[1][1]["request"]["idempotency_key"] == "h-1"


def test_no_command_retries_on_its_own(pool):
    for tool in (
        "team_work_create",
        "team_work_claim",
        "team_work_progress",
        "team_work_complete",
    ):
        Pool.failures[tool] = ConnectionError()
    for argv in (
        ("assign", "core", "claude", "t", "b"),
        ("claim", "core", "tw-1"),
        ("progress", "core", "tw-1", "s"),
        ("complete", "core", "tw-1", "r"),
    ):
        Pool.calls.clear()
        assert run(*argv) == 2
        assert len(Pool.calls) == 1


@pytest.mark.parametrize(
    "session",
    [
        "claude#2",
        "#2",
        "codex#1",
        ".x",
        "_x",
        ":x",
        "a b",
        "a/b",
        "a\nb",
        "ü",
        "",
        "x" * 257,
    ],
)
def test_a_session_id_the_bridge_forbids_never_reaches_it(pool, capsys, session):
    Pool.replies["team_coordinator_status"] = STATUS
    assert run("coordinator", "handoff", "core", "claude", session) == 2
    assert Pool.calls == []
    assert capsys.readouterr().err


def test_a_session_id_starting_with_a_dash_is_rejected():
    with pytest.raises(KirosError):
        team_work._session("-x")


@pytest.mark.parametrize("session", ["claude-2", "a", "9", "a.b_c:d-e", "x" * 256])
def test_valid_provider_session_ids_pass_the_local_check(session):
    assert team_work._session(session) == session


def test_a_listed_session_with_a_hash_is_never_offered(pool):
    hashed = {"principal": "claude", "session_id": "claude#2", "generation": 3}
    Pool.replies["team_coordinator_status"] = {**STATUS, "candidates": [hashed]}
    assert run("coordinator", "handoff", "core", "claude", "claude#2") == 2
    assert [tool for tool, _ in Pool.calls] == []


def _real_models():
    models = pytest.importorskip("kirabridge.team_manager.models")
    for name in ("TeamWorkProgress", "TeamCoordinatorHandoff"):
        if not hasattr(models, name):
            pytest.skip("the installed KiraBridge predates " + name)
    return models


def test_every_request_validates_against_the_real_bridge_models():
    models = _real_models()
    models.TeamWorkCreate.model_validate(
        team_work.assign_request("core", "claude", "t", "b", parent_id="tw-0")["request"]
    )
    models.TeamWorkCreate.model_validate(
        team_work.assign_request("core", "claude", "t", "b")["request"]
    )
    models.TeamWorkClaim.model_validate(team_work.claim_request("core", "tw-1")["request"])
    for blocked in (False, True):
        models.TeamWorkProgress.model_validate(
            team_work.progress_request("core", "tw-1", "half done", blocked=blocked)["request"]
        )
    for success in (True, False):
        models.TeamWorkComplete.model_validate(
            team_work.complete_request("core", "tw-1", "", success=success)["request"]
        )
    handoff = team_work.handoff_request("core", STATUS, "claude", "claude-2", work_state="plan")
    parsed = models.TeamCoordinatorHandoff.model_validate(handoff["request"])
    assert (parsed.session_id, parsed.generation, parsed.expected_revision) == ("claude-2", 3, 7)


def test_the_real_handoff_model_forbids_the_hash_that_kiros_rejects_first():
    models = _real_models()
    base = {
        "team_id": "core",
        "principal": "claude",
        "generation": 3,
        "expected_revision": 7,
        "idempotency_key": "k",
    }
    with pytest.raises(ValueError):
        models.TeamCoordinatorHandoff.model_validate({**base, "session_id": "claude#2"})
    models.TeamCoordinatorHandoff.model_validate({**base, "session_id": "claude-2"})
    with pytest.raises(KirosError):
        team_work.handoff_request("core", STATUS, "claude", "claude#2")


@pytest.mark.parametrize("length", [1, 256])
def test_session_id_limits_match_the_real_model(length):
    models = _real_models()
    session = "a" * length
    models.TeamCoordinatorHandoff.model_validate(
        {
            "team_id": "core",
            "principal": "claude",
            "session_id": session,
            "generation": 0,
            "expected_revision": 1,
            "idempotency_key": "k",
        }
    )
    assert team_work._session(session) == session


THREAD = {
    "principal": "codex",
    "source": "native",
    "cli_session_id": "codex#2",
    "provider_session_id": "provider-1",
    "thread_id": "thread-7",
    "generation": 0,
    "observed_at": 123.25,
    "work_id": "tw-01",
    "live_state": "unknown",
}


def test_thread_history_is_read_once_and_never_used_for_handoff(pool, capsys):
    status = {
        **STATUS,
        "codex_threads": [THREAD, dict(THREAD, source="cli", thread_id=None)],
        "codex_threads_truncated": True,
    }
    Pool.replies["team_coordinator_status"] = status
    assert run("coordinator", "status", "core") == 0
    text = capsys.readouterr().out
    assert "historisch, Live-Status unbekannt" in text
    assert "codex native  cli=codex#2  provider=provider-1  thread=thread-7" in text
    assert "gen=0  at=123.25  work=tw-01" in text
    assert "codex cli  cli=codex#2  provider=provider-1  thread=?" in text
    assert "gekürzt" in text
    assert Pool.calls == [("team_coordinator_status", {"team_id": "core"})]
    assert run("coordinator", "status", "core", "--json") == 0
    assert json.loads(capsys.readouterr().out) == status
    with pytest.raises(KirosError) as error:
        team_work.handoff_request("core", status, "codex", "provider-1")
    assert error.value.key == "work.handoff_candidate"


def test_thread_history_distinguishes_unavailable_empty_and_partial():
    from kiros.i18n import set_language

    set_language("en")
    assert "information unavailable" in team_work.format_status(STATUS)[-1]
    empty = dict(STATUS, codex_threads=[], codex_threads_truncated=False)
    assert "no observations reported" in team_work.format_status(empty)[-1]
    partial = dict(THREAD, generation=None, observed_at=None, cli_session_id=None, thread_id=None)
    lines = team_work.format_status(dict(STATUS, codex_threads=[partial]))
    assert "historical, live state unknown" in lines[-3]
    assert "cli=?  provider=provider-1  thread=?  gen=?  at=?" in lines[-2]
    assert "completeness unknown" in lines[-1]


def test_thread_history_bounds_rows_and_rejects_untrusted_fields():
    bad = dict(
        THREAD,
        source=["cli"],
        principal="evil\x1b[31m",
        work_id="tw-1\nforged",
        cli_session_id="claude#2",
        thread_id="evil\u202e",
        provider_session_id={"nested": "SECRET"},
        generation=True,
        observed_at=float("inf"),
        live_state="running",
        raw="SECRET",
    )
    rows = [bad, None] + [dict(THREAD, thread_id="x" * 255)] * 18 + [THREAD]
    status = dict(STATUS, codex_threads=rows, codex_threads_truncated=False)
    lines = team_work.format_status(status)[len(team_work.format_status(STATUS)) - 1 :]
    assert len(lines) == 22
    assert "cli=?  provider=?  thread=?  gen=?  at=?  work=?" in lines[1]
    assert lines[2] == "  ?" and "…" in lines[3] and "gekürzt" in lines[-1]
    for value in ("evil", "forged", "SECRET", "running", "thread-7", "\x1b", "\u202e"):
        assert value not in "\n".join(lines)


def test_every_write_checks_the_account_first_on_the_same_connection(pool):
    assert run("claim", "core", "tw-1", "--principal", "claude") == 0
    assert Pool.order == ["session_whoami", "team_work_claim"]
    Pool.order.clear()
    Pool.replies["team_coordinator_status"] = STATUS
    assert run("coordinator", "handoff", "core", "claude", "claude-2") == 0
    assert Pool.order == [
        "session_whoami",
        "team_coordinator_status",
        "team_coordinator_handoff",
    ]


@pytest.mark.parametrize(
    "argv",
    [
        ("assign", "core", "claude", "t", "b"),
        ("claim", "core", "tw-1"),
        ("progress", "core", "tw-1", "x"),
        ("complete", "core", "tw-1", "x"),
        ("coordinator", "handoff", "core", "claude", "claude-2"),
    ],
)
def test_a_wrong_account_stops_every_write_before_it_is_sent(pool, capsys, argv):
    Pool.replies["session_whoami"] = {"principal": "qwen", "session": "qwen#3"}
    Pool.replies["team_coordinator_status"] = STATUS
    assert run(*argv, "--principal", "claude") == 2
    assert Pool.order == ["session_whoami"] and Pool.calls == []
    err = capsys.readouterr().err
    assert "qwen" in err and "claude" in err and "nichts gesendet" in err.lower()


def test_the_wrong_account_message_is_english_on_request(pool, capsys):
    Pool.replies["session_whoami"] = {"principal": "qwen", "session": None}
    assert commands.run("team", ["claim", "core", "tw-1", "--principal", "claude"]) == 2
    assert "Es wurde nichts gesendet" in capsys.readouterr().err
    from kiros.i18n import set_language

    set_language("en")
    try:
        assert run("claim", "core", "tw-1", "--principal", "claude") == 2
        err = capsys.readouterr().err
        assert "Wrong account" in err and "Nothing was sent" in err
    finally:
        set_language("de")


@pytest.mark.parametrize(
    "reply",
    [
        {"error": {"code": "session_unauthorized"}},
        {"error": "boom"},
        {},
        {"principal": "claude"},
        {"principal": ""},
        {"principal": 7},
        {"principal": "claude", "session": 5},
        {"principal": "claude", "session": "claude-2"},
        {"principal": "claude", "session": "claude#0"},
        {"principal": "claude", "session": "x" * 80 + "#1"},
        [],
    ],
)
def test_an_unreadable_or_refused_whoami_sends_nothing(pool, capsys, reply):
    Pool.replies["session_whoami"] = reply
    assert run("claim", "core", "tw-1", "--principal", "claude") == 2
    assert Pool.calls == []
    assert "nichts gesendet" in capsys.readouterr().err.lower()


def test_a_refused_whoami_names_the_code_and_is_not_unconfirmed(pool, capsys):
    Pool.replies["session_whoami"] = {"error": {"code": "session_unauthorized"}}
    assert run("claim", "core", "tw-1", "--principal", "claude") == 2
    err = capsys.readouterr().err
    assert "session_unauthorized" in err and "--key" not in err


def test_a_whoami_transport_failure_sends_nothing_and_is_not_unconfirmed(pool, capsys):
    Pool.failures["session_whoami"] = ConnectionError("down")
    assert run("claim", "core", "tw-1", "--principal", "claude") == 2
    assert Pool.calls == []
    assert "--key" not in capsys.readouterr().err


def test_a_valid_local_session_passes_and_the_write_follows(pool):
    Pool.replies["session_whoami"] = {
        "principal": "claude",
        "session": "claude#2",
        "team_expected_sender_v1": True,
    }
    assert run("claim", "core", "tw-1", "--principal", "claude") == 0
    assert [tool for tool, _ in Pool.calls] == ["team_work_claim"]


def test_untrusted_account_text_is_escaped_and_bounded(pool, capsys):
    Pool.replies["session_whoami"] = {"principal": "evil\x1b[31m\nname" + "x" * 500}
    assert run("claim", "core", "tw-1", "--principal", "claude") == 2
    err = capsys.readouterr().err
    assert "\x1b" not in err and len(err) < 400


def test_reads_do_not_need_the_account_check(pool):
    Pool.replies["team_coordinator_status"] = STATUS
    assert run("coordinator", "status", "core") == 0
    assert Pool.order == ["team_coordinator_status"]


def test_a_missing_session_field_is_rejected_before_any_write(pool, capsys):
    Pool.replies["session_whoami"] = {"principal": "claude"}
    assert run("claim", "core", "tw-1", "--principal", "claude") == 2
    assert Pool.order == ["session_whoami"] and Pool.calls == []
    assert "nichts gesendet" in capsys.readouterr().err.lower()


@pytest.mark.parametrize(
    "argv",
    [
        ("assign", "core", "claude", "t", "b"),
        ("progress", "core", "tw-1", "x"),
        ("complete", "core", "tw-1", "x"),
        ("coordinator", "handoff", "core", "claude", "claude-2"),
    ],
)
def test_every_write_rejects_a_missing_session_field(pool, argv):
    Pool.replies["session_whoami"] = {"principal": "claude"}
    Pool.replies["team_coordinator_status"] = STATUS
    assert run(*argv, "--principal", "claude") == 2
    assert Pool.calls == []


def test_an_explicit_null_session_keeps_the_legacy_path(pool):
    Pool.replies["session_whoami"] = {
        "principal": "claude",
        "session": None,
        "team_expected_sender_v1": True,
    }
    assert run("claim", "core", "tw-1", "--principal", "claude") == 0
    assert [tool for tool, _ in Pool.calls] == ["team_work_claim"]
    assert Pool.order == ["session_whoami", "team_work_claim"]


def test_verify_account_distinguishes_missing_from_null():
    async def ask(reply):
        async def invoke(tool, arguments):
            return reply

        return await team_work.verify_account(invoke, "claude")

    import asyncio

    assert asyncio.run(ask({"principal": "claude", "session": None})) is None
    assert asyncio.run(ask({"principal": "claude", "session": "claude#2"})) == "claude#2"
    with pytest.raises(KirosError):
        asyncio.run(ask({"principal": "claude"}))


@pytest.mark.parametrize("session", ["kiros#2", None])
@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize(
    "argv",
    [
        TARGETED,
        ("claim", "core", "tw-1"),
        ("progress", "core", "tw-1", "update"),
        ("complete", "core", "tw-1", "result"),
        ("coordinator", "handoff", "core", "claude", "claude-2"),
        ("send", "core", "claude", "hello"),
    ],
)
def test_bound_sender_stops_before_writing(
    pool, monkeypatch, tmp_path, capsys, session, explicit, argv
):
    path = tmp_path / "sender.json"
    previous = str(tmp_path / "other.json") if explicit else str(path)
    monkeypatch.setenv("KIRABRIDGE_SESSION_FILE", previous)
    seen = []

    def peer(config, principal):
        seen.append(os.environ["KIRABRIDGE_SESSION_FILE"])
        return SimpleNamespace(principal=principal, session="kiros#1:private-key")

    monkeypatch.setattr(coordinator, "local_peer", peer)
    Pool.replies["session_whoami"] = {"principal": "local", "session": session}
    options = ["--session-file", str(path)] if explicit else []
    assert run(*argv, *options) == 2
    assert seen == [str(path)]
    assert os.environ["KIRABRIDGE_SESSION_FILE"] == previous
    assert Pool.order == ["session_whoami"] and not Pool.calls
    output = capsys.readouterr()
    assert "Absendersitzung" in output.err and not output.out
    assert "private-key" not in output.err and str(path) not in output.err


@pytest.mark.parametrize("header", [None, "", "kiros#0:private-key", "kiros#1:", "private-key"])
def test_configured_file_never_degrades_to_unbound(pool, monkeypatch, capsys, header):
    monkeypatch.setenv("KIRABRIDGE_SESSION_FILE", "fixture")
    monkeypatch.setattr(coordinator, "local_peer", lambda *_: SimpleNamespace(session=header))
    assert run(*TARGETED) == 2
    assert not Pool.order
    assert "private-key" not in capsys.readouterr().err


def test_handoff_uses_original_peer_identity_once(pool, monkeypatch):
    peer = SimpleNamespace(principal="local", session="kiros#1:private-key")
    monkeypatch.setattr(coordinator, "local_peer", lambda *_: peer)
    Pool.replies["session_whoami"] = {
        "principal": "local",
        "session": "kiros#1",
        "team_expected_sender_v1": True,
    }
    Pool.replies["team_coordinator_status"] = STATUS
    assert run("coordinator", "handoff", "core", "claude", "claude-2") == 0
    assert Pool.order == ["session_whoami", "team_coordinator_status", "team_coordinator_handoff"]
    assert "private-key" not in str(Pool.calls)


WRITE_ROUTES = [
    (TARGETED, "team_work_create"),
    (("claim", "core", "tw-1"), "team_work_claim"),
    (("progress", "core", "tw-1", "ready"), "team_work_progress"),
    (("complete", "core", "tw-1", "done"), "team_work_complete"),
    (("coordinator", "handoff", "core", "claude", "claude-2"), "team_coordinator_handoff"),
]


@pytest.mark.parametrize("argv,tool", WRITE_ROUTES)
@pytest.mark.parametrize("session", [None, "kiros#1"])
def test_writes_pin_the_verified_sender_beside_request(pool, capsys, argv, tool, session):
    Pool.replies["session_whoami"] = {
        "principal": "lead",
        "session": session,
        "extra": "private",
        "team_expected_sender_v1": True,
    }
    Pool.replies["team_coordinator_status"] = STATUS
    Pool.replies[tool] = {"error": {"code": "session_unauthorized"}}
    assert run(*argv, "--principal", "lead") == 2
    assert Pool.order.count("session_whoami") == 1
    assert Pool.order.count(tool) == 1
    assert Pool.calls[-1][0] == tool
    arguments = Pool.calls[-1][1]
    assert set(arguments) == {"request", "expected_sender"}
    assert arguments["expected_sender"] == {"principal": "lead", "session": session}
    assert "expected_sender" not in arguments["request"]
    assert "private" not in str(Pool.calls)
    assert json.loads(capsys.readouterr().out) == Pool.replies[tool]


@pytest.mark.parametrize("argv,tool", WRITE_ROUTES)
@pytest.mark.parametrize(
    "marker",
    [
        {},
        *[
            {"team_expected_sender_v1": value}
            for value in (False, None, 1, "true", [True], {"v": True})
        ],
    ],
)
def test_no_write_without_sender_contract(pool, capsys, argv, tool, marker):
    Pool.replies["session_whoami"] = {"principal": "local", "session": None, **marker}
    assert run(*argv) == 2
    assert Pool.order == ["session_whoami"] and not Pool.calls
    err = capsys.readouterr().err
    assert "expected_sender" in err and "--key" not in err


def test_coordinator_status_prints_exact_kiros_direct_session():
    selected = {"session_id": "codex#15", "addressing": "recipient_session"}
    result = team_work.format_status(dict(STATUS, session=None, kiros_coordinator=selected))
    direct = [line.strip() for line in result if "codex#15" in line]
    assert len(direct) == 1
    assert direct[0] in {
        "KirOS session for direct messages · codex#15",
        "KirOS-Sitzung für direkte Nachrichten · codex#15",
    }
