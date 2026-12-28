import os
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest

from kiros import direct, direct_board, direct_plan, direct_runner, host
from kiros.errors import KirosError
from kiros.worker_store import Journal


def test_strict_mirror(monkeypatch):
    row = dict(id="mac", mirror_id="server", context_sha256="hash", metadata_conflict_count=0)
    monkeypatch.setattr(direct_board, "settings", lambda: {"owner_ssh": "peer"})
    monkeypatch.setattr(direct_board, "local", lambda *a: row)
    other = {**row, "id": "server"}
    monkeypatch.setattr(direct_board, "owner", lambda *a: other)
    assert direct_board.context("mac")["owner"]["id"] == "server"
    other["context_sha256"] = "stale"
    with pytest.raises(KirosError):
        direct_board.context("mac")


def test_unknown_cost_or_tokens_never_releases_successor():
    step = {"state": "completed", "usage": {"completion_tokens": 12}}
    job = {"direct": {"max_tokens": 20, "max_microusd": 0}, "steps": [step]}
    with pytest.raises(KirosError):
        direct_runner.remaining(job)
    step["free"] = True
    assert direct_runner.remaining(job)["max_tokens"] == 8
    step["usage"].clear()
    with pytest.raises(KirosError):
        direct_runner.remaining(job)


@pytest.fixture()
def board(monkeypatch, tmp_path):
    pytest.importorskip("threaddesk")
    from threaddesk.api.service import ThreadService
    from threaddesk.services.commands import CommandApplication
    from threaddesk.storage.json_store import JsonStore

    svc = ThreadService(JsonStore(tmp_path / "data"))
    monkeypatch.setattr("threaddesk.api.service.ThreadService", lambda: svc)
    app = CommandApplication(svc)
    tid = app.call(
        dict(
            version=1,
            workspace_id=app.workspace_id,
            command="thread_manage",
            arguments=dict(action="create", data=dict(title="Test", parent_thread_id=None)),
            expected_revision=0,
            operation_id=uuid4().hex,
        )
    )["result"]["thread"]["id"]
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("KIROS_WORKSPACE_FILE", str(tmp_path / "host.json"))
    monkeypatch.setattr(host, "team_role_profiles", lambda: None)
    monkeypatch.setattr(direct_plan, "checkout", lambda s: "commit")
    policy = {
        "grants": {
            "demo": dict(
                owner=app.workspace_id,
                thread=tid,
                team_id=str(uuid4()),
                team="Team",
                member_id=str(uuid4()),
                name="Example",
                api="openrouter",
                model="sample",
                device=os.uname().nodename,
                cli="kiros",
                role="worker",
                currency="USD",
                mode="bridge",
                max_steps=3,
                max_tokens=900,
                max_microusd=0,
                tools=[],
                cwd="/test",
                branch="demo",
            )
        }
    }
    for mod in (direct_board, direct_plan, direct):
        monkeypatch.setattr(mod, "settings", lambda: policy)
    data = dict(
        work_id="Work",
        grant="demo",
        order="Find",
        acceptance="Proof",
        thread=tid,
        context=direct_board.context(tid),
    )
    direct.dispatch("configure", None, data)
    store = Journal("Work")
    return store, data


def test_binding_and_controls(board):
    store, data = board
    job = store.read()
    assert direct.dispatch("configure", None, data)["session_id"] == job["session_id"]
    with pytest.raises(KirosError):
        direct.dispatch("configure", None, {**data, "order": "Different"})
    with pytest.raises(KirosError):
        direct_board.clean("password: confidential")
    direct_board.publish(job, "assigned", "Task")
    job["pty"] = {"session_id": "kiros#1"}
    for kind in ("delivered", "accepted", "active"):
        direct_board.publish(job, kind, kind)
    payload = dict(
        operation_id="x", generation=1, session_id=job["session_id"], text="Include source"
    )
    change = direct.control(job, "change", payload)
    direct_runner.changes(store, job, running=True)
    assert direct_board.history(job)["last"]["event"] == "received"
    assert len(job["steps"]) == 1
    direct_runner.changes(store, job)
    assert direct_board.history(job)["last"]["event"] == "applied"
    assert direct.control(job, "change", payload) == change
    direct_runner.changes(store, job)
    assert len(job["steps"]) == 2
    with pytest.raises(KirosError):
        direct.control(job, "pause", {**payload, "generation": 2})
    for action in ("pause", "resume", "stop"):
        direct.control(job, action, {**payload, "operation_id": action})
        direct_runner.changes(store, job)
        assert job["paused"] == (action == "pause")
    assert job["stop"]


async def test_one_admission_and_verification(monkeypatch, board):
    store, _ = board
    job = store.read()
    direct_board.publish(job, "assigned", "Task")
    job["pty"] = {"session_id": "kiros#1"}
    direct_board.publish(job, "delivered", "Observed")
    calls = []

    async def preflight(*a):
        return dict(state="ready", session="kiros#1", budget={}, free_confirmed=True)

    @asynccontextmanager
    async def connection(**options):
        async def invoke(op, args):
            calls.append(op)
            task = args["request"]["task_id"]
            return dict(
                id=task,
                state="completed",
                result={
                    "text": "Proof provided",
                    "evidence": {
                        "selected_model": "sample",
                        "reported_cost_usd": "0",
                        "prompt_tokens": 12,
                        "completion_tokens": 3,
                    },
                },
            )

        yield invoke

    async def verify(*a):
        return "kiros#1"

    async def profile(*a):
        from types import SimpleNamespace

        return SimpleNamespace(agent="openrouter"), "sample"

    monkeypatch.setattr(direct_runner.direct_access, "preflight", preflight)
    monkeypatch.setattr(direct_runner.coordinator, "connection", connection)
    monkeypatch.setattr(direct_runner.team_work, "verify_account", verify)
    monkeypatch.setattr(direct_runner.worker, "profile", profile)
    await direct_runner.execute(store, job)
    last = direct_board.history(job)["last"]
    assert last["event"] == "result" and last["tokens"] == 15
    direct.control(
        job,
        "verify",
        dict(
            operation_id="verify",
            session_id=job["session_id"],
            generation=1,
            acceptance="Proof",
            assessment="Checked",
            reply_to=last["event_id"],
            evidence_ref="test:receipt",
        ),
    )
    assert direct_board.history(job)["last"]["event"] == "verified"
    events = direct_board.trace(job)["events"]
    assert events[-1]["action"] == "worker.verified"
    assert events[-1]["previous_event_hash"] == events[-2]["event_hash"]
    assert calls == ["task_request"]


def test_reconcile_reads_only_original_task(board, monkeypatch):
    from kiros import direct_recovery

    store, _ = board
    job = store.read()
    direct_board.publish(job, "assigned", "Task")
    job["pty"] = {"session_id": "kiros#1"}
    for kind in ("delivered", "accepted", "active", "unknown"):
        direct_board.publish(job, kind, kind)
    step = job["steps"][0]
    step.update(state="uncertain")
    job.update(state="unknown")
    store.save(job)
    calls = []

    @asynccontextmanager
    async def connection(**options):
        async def invoke(op, args):
            calls.append((op, args))
            return dict(
                id=step["task_id"],
                operation="agent.execute",
                state="completed",
                result={"text": "Recovered", "evidence": {"selected_model": "sample"}},
            )

        yield invoke

    async def verify(*a):
        pass

    monkeypatch.setattr(direct_recovery.coordinator, "connection", connection)
    monkeypatch.setattr(direct_recovery.team_work, "verify_account", verify)
    monkeypatch.setattr(direct_recovery, "settings", lambda: {})
    monkeypatch.setattr(direct.host_session, "read_registry", lambda **kw: [])
    assert direct.dispatch("reconcile", "Work", {})["state"] == "result"
    assert direct.dispatch("reconcile", "Work", {})["state"] == "result"
    assert calls == [("task_get", {"task_id": step["task_id"]})]
    assert direct_board.history(job)["last"]["content"] == "Recovered"


def test_recovery_requires_confirmed_end(board, monkeypatch):
    store, _ = board
    job = store.read()
    data = dict(session_id=job["session_id"], generation=1, grant="demo")
    monkeypatch.setattr(direct.host_session, "read_registry", lambda **kw: [])
    with pytest.raises(KirosError):
        direct.dispatch("recover", "Work", data)
    direct_board.publish(job, "assigned", "Task")
    end = direct_board.publish(job, "failed", "Before dispatch")
    job["state"] = "failed"
    store.save(job)
    new = direct.dispatch("recover", "Work", data)
    assert new["generation"] == 2 and new["session_id"] != data["session_id"]
    assert new["worker_id"] == job["worker_id"]
    direct_board.publish(store.read(), "reassigned", "Task", reply_to=end["event_id"])
    with pytest.raises(KirosError):
        direct.dispatch("recover", "Work", data)


def test_pending_step_separation(board):
    store, _ = board
    job = store.read()
    job["steps"].extend(direct.worker.make_steps(["Followup one", "Followup two"]))
    assert "Followup" not in direct_runner.instructions(job)
    job["steps"][0].update(state="completed", answer="First answer")
    prompt = direct_runner.instructions(job)
    assert "First answer" in prompt and "Followup one" in prompt and "Followup two" not in prompt


def test_stale_assignment_does_not_lock_job(board, monkeypatch):
    store, _ = board
    job = store.read()
    monkeypatch.setattr(direct, "check", lambda j: dict(state="prepared", budget={}))
    monkeypatch.setattr(direct, "history", lambda j: dict(found=False, revision=999))
    with pytest.raises(KirosError) as err:
        direct.launch(store, job)
    assert err.value.key == "worker.context_changed"
    assert store.read()["state"] == "configured"


def test_invalid_credential_is_never_projected(board):
    store, _ = board
    job = store.read()
    job["direct"]["credential_ref"] = "sensitive-reference"
    assert "sensitive-reference" not in str(direct.public(job))


async def test_change_during_final_read_prevents_premature_result(board, monkeypatch):
    store, _ = board
    job = store.read()
    job.update(accepted=True, state="checkpoint")
    job["steps"][0].update(state="completed", answer="Test")
    for kind in ("assigned", "delivered", "accepted", "active"):
        direct_board.publish(job, kind, kind)
    original = direct_runner.history
    inserted = False

    def read(job):
        nonlocal inserted
        status = original(job)
        if not inserted:
            inserted = True
            direct.control(
                job,
                "stop",
                dict(
                    operation_id="interrupt",
                    session_id=job["session_id"],
                    generation=job["generation"],
                ),
            )
        return status

    monkeypatch.setattr(direct_runner, "history", read)
    await direct_runner.execute(store, job)
    assert job["state"] == "stopped"
    assert [r["event"] for r in original(job)["events"]][-4:] == [
        "change",
        "received",
        "applied",
        "stopped",
    ]


def test_local_account_grant_preserves_exact_reference(board, monkeypatch):
    from kiros import accounts

    _, data = board
    monkeypatch.setattr(accounts, "_clipboard", lambda: b"test-only")
    monkeypatch.setattr(accounts, "_item", lambda *args: True)
    receipt = accounts.add("openrouter", "work", "clipboard")
    policy = direct_plan.settings()["grants"]["demo"]
    policy.update(provider="openrouter", access_id="work", credential_ref=receipt["credential_ref"])
    assert direct_plan.grant("demo", data["context"])["credential_ref"] == "kiros:openrouter:work"
    for ref in ("kiros:openrouter:someone", "4allpass:openrouter", "env:OPENROUTER_API_KEY"):
        policy["credential_ref"] = ref
        with pytest.raises(KirosError):
            direct_plan.grant("demo", data["context"])
