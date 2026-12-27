"""Negative paths through the public command parser; no network or user files."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest

from kiros import cli, coordinator, worker
from kiros.errors import KirosError
from kiros.worker_store import Journal


class Daemon:
    expected_session = "kiros#1"
    result = "completed"
    cost = "0.025"
    pause = "a" * 32
    session = expected_session
    proof_session = "codex#3"
    writes = 0
    resumes = 0
    operations = ("file.read",)
    choices = True

    def __init__(self):
        self.admissions = []
        self.reads = []

    async def verified_sender(self, principal):
        return {"principal": principal, "session": self.session}

    async def budget_pause_supported(self, principal):
        return True

    async def __call__(self, name, params):
        if name == "session_whoami":
            return {"principal": "local", "session": self.session}
        if name == "agent_inventory":
            return {
                "agents": [
                    {
                        "id": "openrouter",
                        "kind": "openrouter_api",
                        "visible_handoff": {"permission": {"authorized": True}},
                        "tool_operations": self.operations,
                        "configured_model": "example/test",
                        "selectable_models": [{"id": "example/test", "tools": True}]
                        if self.choices
                        else [],
                    }
                ]
            }
        if name == "team_work_create":
            self.writes += 1
            self.sent = params
            return {"id": "tw-1"}
        if name == "team_work_get":
            return {
                "id": "tw-1",
                "team_id": "project",
                "assignee": "codex",
                "assigned_by": "local",
                "assignee_session": self.proof_session,
                "state": "claimed",
                "result": "private-fixture-result",
            }
        if name == "task_resume_budget":
            self.resumes += 1
            assert params["pause_id"] == self.pause
            self.result = "completed"
            return {"id": params["task_id"], "resumed": True}
        if name == "task_request":
            request = params["request"]
            tid = request["task_id"]
            if request["operation"] == "tollgate.worker_budget.status":
                target = request["arguments"]
                return {
                    "id": tid,
                    "state": "completed",
                    "result": {
                        **target,
                        "consumer_id": "bound",
                        "stopped": False,
                        "budget": {
                            "consumer_id": "bound",
                            "actor_id": target["member_id"],
                            "limit": 3000000,
                            "reserved": 300,
                            "spent": 700,
                            "available": 2999000,
                        },
                    },
                }
            self.admissions.append(request)
            if self.result == "disconnect":
                raise KirosError("coord.unreachable")
        else:
            assert name == "task_get"
            tid = params["task_id"]
            self.reads.append(tid)
        if self.result == "pause":
            return {
                "id": tid,
                "state": "running",
                "evidence": {"event": "tollgate_budget_paused", "pause_id": self.pause},
            }
        if self.result == "mismatch":
            return {"id": "unrelated", "state": "completed", "result": {"text": "wrong"}}
        if self.result != "completed":
            return {"id": tid, "state": self.result}
        return {
            "id": tid,
            "state": "completed",
            "result": {
                "success": True,
                "text": "answer",
                "evidence": {
                    "selected_model": "example/test",
                    "prompt_tokens": 4,
                    "completion_tokens": 2,
                    "reported_cost_usd": self.cost,
                    "tool_call_count": 1,
                    "private": "discard-this",
                },
            },
        }


@pytest.fixture
def daemon(monkeypatch, tmp_path):
    d = Daemon()

    @asynccontextmanager
    async def connect(**kw):
        yield d

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(coordinator, "connection", connect)
    monkeypatch.setattr(coordinator, "POLL_INTERVAL", 0)
    monkeypatch.setattr(
        coordinator,
        "load_bridge_config",
        lambda _: SimpleNamespace(principals={}, host="localhost", port=8080, tls_cert=None),
    )
    return d


@pytest.fixture
def run(daemon, capsys):
    def call(*args, code=0):
        assert cli.main([*args, "--json"]) == code
        return json.loads(capsys.readouterr().out)

    return call


PLAN = ("task", "run", "check", "--step", "A", "--step", "B")


def test_preview_is_offline_and_private(run, daemon):
    assert run("task", "preview", "check", "--step", "A")["steps"] == ["A"]
    assert run("task", "list")["jobs"] == []
    assert not daemon.admissions
    run(*PLAN)
    store = Journal("check")
    assert store.path.stat().st_mode & 0o777 == 0o600
    assert "discard-this" not in store.path.read_text()
    with store.writer():
        assert run("task", "resume", "check", code=2)["error"] == "worker.busy"
        assert run("task", "status", "check")["done"] == 2
    assert run(*PLAN, code=2)["error"] == "worker.exists"
    assert run("task", "resume", "check")["done"] == 2
    assert run("task", "extend", "check", "--step", "C")["done"] == 3
    assert len(daemon.admissions) == 3
    assert "answer" in daemon.admissions[-1]["arguments"]["prompt"]


@pytest.mark.parametrize("outcome", ["mismatch", "disconnect"])
def test_uncertain_never_submits_twice(run, daemon, outcome):
    daemon.result = outcome
    run(*PLAN, code=2)
    assert run("task", "status", "check")["state"] == "uncertain"
    daemon.result = "completed"
    assert run("task", "status", "check", "--refresh")["state"] == "ready"
    assert len(daemon.admissions) == 1
    assert run("task", "resume", "check")["state"] == "completed"
    assert len(daemon.admissions) == 2
    assert daemon.reads == [daemon.admissions[0]["task_id"]]


@pytest.mark.parametrize("state", ["failed", "cancelled", "blocked", "unknown", "created"])
def test_non_success_stops_chain(run, daemon, state):
    daemon.result = state
    code = 3 if state in ("unknown", "created") else 2
    row = run(*PLAN, code=code)
    assert row["state"] == ("approval" if state == "created" else state)
    run("task", "resume", "check", code=code)
    assert len(daemon.admissions) == 1


def test_paused_requires_explicit_same_session(run, daemon):
    daemon.result = "pause"
    assert run(*PLAN, code=3)["state"] == "paused"
    daemon.session = daemon.expected_session = "kiros#2"
    assert run("task", "resume", "check", "--continue-budget", code=2)["error"] == "worker.binding"
    daemon.session = daemon.expected_session = "kiros#1"
    run("task", "resume", "check", code=3)
    assert not daemon.resumes
    assert run("task", "resume", "check", "--continue-budget")["state"] == "completed"
    assert daemon.resumes == 1 and len(daemon.admissions) == 2


@pytest.mark.parametrize("cost", ["0.025", None, "NaN", "-1", True])
def test_threshold_does_not_authorize_another_turn(run, daemon, cost):
    daemon.cost = cost
    row = run(*PLAN, "--stop-usd", "0.025", code=3)
    assert row["state"] == "threshold"
    assert len(daemon.admissions) == 1
    assert row["usage"]["reported_cost_usd"] == ("0.025" if cost == "0.025" else None)


def test_diagnose_permissions_and_budget(run, daemon):
    a, b = str(uuid4()), str(uuid4())
    assert run("doctor", "--worker-budget", a, b)["budget"]["available"] == 2999000
    assert run("doctor", "--allow-tool", "file.write", code=2)["state"] == "blocked"
    run(*PLAN, "--allow-tool", "file.write", code=2)
    daemon.choices = False
    assert run("doctor", code=2)["error"] == "worker.catalog"
    run(*PLAN, code=2)
    assert not daemon.admissions


def test_target_readback_and_no_replay(run, daemon):
    run(*PLAN)
    cmd = (
        "task",
        "handoff",
        "check",
        "--team",
        "project",
        "--to",
        "codex",
        "--to-session",
        "codex#3",
        "--note",
        "take over",
    )
    preview = run(*cmd)
    assert not daemon.writes and "answer" not in preview["body"]
    daemon.proof_session = "codex#4"
    assert run(*cmd, "--send", code=2)["error"] == "worker.sent"
    run(*cmd, "--send", code=2)
    assert daemon.writes == 1
    assert daemon.sent["request"] == preview
    assert daemon.sent["expected_sender"]["session"] == "kiros#1"
    daemon.proof_session = "codex#3"
    assert run("task", "receipt", "check")["state"] == "claimed"
    assert "private-fixture-result" not in Journal("check").path.read_text()


def test_jsonl_order(capsys, daemon):
    assert cli.main([*PLAN, "--jsonl"]) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["event"] for r in events[:-1]].count("dispatch") == 2
    assert events[-1]["done"] == 2
    assert events[-1]["usage"]["reported_cost_usd"] == "0.050"


def test_reject_wrong_budget_identity():
    async def foreign(name, args):
        return {"id": args["request"]["task_id"], "state": "completed", "result": {"budget": {}}}

    import asyncio

    with pytest.raises(KirosError) as caught:
        asyncio.run(worker.budget(foreign, [str(uuid4()), str(uuid4())]))
    assert caught.value.key == "worker.budget"


def test_budget_approval_cannot_move_to_new_pause(run, daemon):
    daemon.result = "pause"
    run(*PLAN, code=3)
    daemon.pause = "b" * 32
    assert run("task", "resume", "check", "--continue-budget", code=2)["error"] == "worker.pause"
    assert not daemon.resumes and len(daemon.admissions) == 1


def test_budget_approval_cannot_move_to_successor(run, daemon):
    daemon.result = "pause"
    run(*PLAN, code=3)
    daemon.result = "completed"
    run("task", "resume", "check", "--continue-budget", code=2)
    assert not daemon.resumes and len(daemon.admissions) == 1
    assert run("task", "status", "check")["state"] == "ready"


def test_handoff_freezes_local_execution(run, daemon):
    run(*PLAN, "--stop-usd", "0.01", code=3)
    run(
        "task",
        "handoff",
        "check",
        "--team",
        "project",
        "--to",
        "codex",
        "--to-session",
        "codex#3",
        "--note",
        "take over",
        "--send",
    )
    assert run("task", "resume", "check", code=2)["error"] == "worker.sent"
    assert len(daemon.admissions) == 1


def test_rejection_requires_bound_negative_evidence():
    step = {"task_id": "job"}
    diagnostic = {
        "task_id": "job",
        "operation": "agent.execute",
        "accepted": False,
        "started": False,
        "completed": False,
        "state": "not_submitted",
        "error_code": "forbidden",
    }
    rejection = {"diagnostic": diagnostic, "error": {"code": "forbidden"}}
    for key, value in (
        ("task_id", "other"),
        ("accepted", True),
        ("started", None),
        ("error_code", "other"),
    ):
        with pytest.raises(KirosError):
            worker.observe(step, {**rejection, "diagnostic": {**diagnostic, key: value}})
    worker.observe(step, rejection)
    assert step["state"] == "blocked" and step["error"] == "forbidden"


def test_approval_exposes_only_known_local_page():
    step = {"task_id": "job"}
    receipt = {"id": "job", "state": "created", "local_approval_url": "http://127.0.0.1:8766/"}
    worker.observe(step, {**receipt, "local_approval_url": "https://untrusted.invalid"})
    assert "approval_url" not in step
    worker.observe(step, receipt)
    assert step["approval_url"] == receipt["local_approval_url"]
    worker.observe(step, {"id": "job", "state": "queued"})
    assert "approval_url" not in step


def test_receipt_never_rewrites_history(run, daemon):
    run(*PLAN)
    run(
        "task",
        "handoff",
        "check",
        "--team",
        "project",
        "--to",
        "codex",
        "--to-session",
        "codex#3",
        "--note",
        "take over",
        "--send",
    )
    events = run("task", "log", "check")["events"]
    requested = next(e["handoff"] for e in events if e["event"] == "handoff_requested")
    assert requested["state"] == "uncertain" and "work_id" not in requested
    assert events[-1]["handoff"]["state"] == "claimed"


def test_repl_shares_binding_without_changing_chat(monkeypatch, daemon, capsys):
    lines = iter(
        [
            "/doctor --json",
            "/task run review --step 'first step' --json",
            "/task extend review --step second --json",
            "/task status review --principal other",
            "/cost",
            "/quit",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _: next(lines))
    assert cli.main([]) == 0
    output = capsys.readouterr()
    assert "Ursprünglichen" in output.err
    assert len(daemon.admissions) == 2
    assert "first step" in daemon.admissions[1]["arguments"]["prompt"]
    assert json.loads(output.out.splitlines()[2])["done"] == 2


def test_recover_from_explicit_threshold_with_known_cost_only(run, daemon):
    run(*PLAN, "--stop-usd", "0.02", code=3)
    run("task", "resume", "check", "--stop-usd", "0.019", code=2)
    assert len(daemon.admissions) == 1
    assert run("task", "resume", "check", "--stop-usd", "0.06")["done"] == 2
    assert len(daemon.admissions) == 2


def test_catalog_diagnostics_count_only():
    data = worker.catalog_status(
        {
            "model_catalog": {
                "status": "available",
                "catalog_revision": {"revision": 16},
                "sync": {"synced": True, "stale_warning": False},
                "unknown_model_ids": ["one", "two", "three"],
                "missing_model_ids": [],
            }
        }
    )
    assert data["unknown_models"] == 3 and data["missing_models"] == 0 and data["synced"]
    assert "three" not in str(data) and data["revision"] == 16


def test_stale_local_fallback_is_not_a_catalog_grant(run, daemon, monkeypatch):
    original = Daemon.__call__

    async def stale(self, name, params):
        result = await original(self, name, params)
        if name == "agent_inventory":
            result["agents"][0]["model_catalog"] = {
                "status": "stale",
                "sync": {"synced": True, "stale_warning": False},
                "selection_source": "local_route_policy_fallback",
            }
        return result

    monkeypatch.setattr(Daemon, "__call__", stale)
    assert run("doctor", code=2)["profiles"][0]["selectable"] == []
    run(*PLAN, code=2)
    assert not daemon.admissions


def test_model_choice_is_distinct_from_legacy_dispatch(run, daemon, monkeypatch):
    config = coordinator.load_bridge_config(None)
    config.agents = {"openrouter": SimpleNamespace(openrouter_credential_source="macos_keychain")}
    monkeypatch.setattr(coordinator, "load_bridge_config", lambda _: config)
    result = run("doctor", "--model", "example/test", code=2)
    assert result["selection_verified"] and not result["dispatch_verified"]
    assert result["error"] == "worker.vault"
    assert result["profiles"][0]["model_options"][0]["tools"]
    assert run(*PLAN, code=2)["error"] == "worker.vault"
    assert not daemon.admissions
