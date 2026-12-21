"""Offline contract check with the TollGate source on PYTHONPATH. No providers."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from kiros.project_approval import ApprovalDenied, ProjectApprovals, ProjectOrder


def check(root: Path) -> None:
    os.environ["TOLLGATE_HOME"] = str(root)
    from tollgate.agent_events import AgentEventJournal
    from tollgate.app_config import load_config
    from tollgate.workflow_control import (
        AttemptIdentity,
        ControlError,
        Quote,
        WorkflowControl,
        WorkflowScope,
    )
    from tollgate.workflow_guard import WorkflowGuard

    load_config(force=True, root=root)
    first = Quote("mac", "dummy", "send", "simulation", 60, "fixed")
    second = replace(first, adapter_id="debian")

    def connect(directory=root):
        return WorkflowControl(
            root=directory,
            admission=lambda *_: True,
            registered_quotes={"mac": first, "debian": second},
        )

    owner = "synthetic-user"
    sessions = {"mac-session": owner, "debian-session": owner, "other": "foreign"}
    admin = connect()
    pin = admin.configure_project_budget("p", 100)
    orders = {}
    sent = []
    for name, quote in (("mac", first), ("debian", second)):
        scope = WorkflowScope("p", name)
        admin.configure_budget(scope, name, name, 500)
        for suffix in ("race", "send", "blocked", "resume"):
            key = name + "-" + suffix
            identity = AttemptIdentity(scope, key, name, name, key, "a" * 64)
            orders[key] = ProjectOrder(owner, pin, identity, quote)

    def route(gate):
        return ProjectApprovals(sessions.get, lambda _, key: orders.get(key), gate)

    mac, debian = route(connect()), route(connect())
    try:
        mac.approve("other", "p", "mac-send")
    except ApprovalDenied:
        pass
    else:
        raise AssertionError("foreign user")
    detached = connect(root / "detached")
    detached.configure_project_budget("p", 100)
    detached.configure_budget(WorkflowScope("p", "mac"), "mac", "mac", 500)
    try:
        route(detached).approve("debian-session", "p", "mac-send")
    except ControlError as exc:
        assert exc.code == "PROJECT_BINDING_MISMATCH"
    else:
        raise AssertionError("second ledger accepted")

    start = Barrier(2)

    def approve(pair):
        name, host = pair
        start.wait(timeout=10)
        return host.approve(name + "-session", "p", name + "-race")

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(approve, [("mac", mac), ("debian", debian)]))
    assert sorted(r["state"] for r in results) == ["DENIED", "RESERVED"]
    winner = next(r["attempt_id"] for r in results if r["state"] == "RESERVED")
    assert admin.project_status("p")["reserved"] == 60
    admin.release(orders[winner].identity)
    print("parallel 60+60/100: one reservation, foreign user and detached budget denied")

    # Use new workflows so a prior job-level denial stays final for that job.
    for key in ("mac-send", "debian-blocked", "debian-resume"):
        item = orders[key]
        scope = WorkflowScope("p", key)
        actor = item.identity.actor_id
        admin.configure_budget(scope, actor, actor, 500)
        orders[key] = replace(item, identity=replace(item.identity, scope=scope))
    item = orders["mac-send"]
    assert mac.approve("mac-session", "p", "mac-send")["state"] == "RESERVED"
    assert debian.approve("debian-session", "p", "mac-send")["state"] == "RESERVED"
    assert admin.project_status("p")["reserved"] == 60

    def provider():
        sent.append("mac")
        raise TimeoutError

    def send(order, callback):
        return WorkflowGuard(connect(), AgentEventJournal(root=root)).dispatch(
            order.identity, callback, expected_project_journal_id=pin
        )

    assert send(item, provider)["outcome"] == "UNKNOWN"
    blocked = debian.approve("debian-session", "p", "debian-blocked")
    assert blocked["reason_code"] == "PROJECT_OUTCOME_UNKNOWN"
    assert admin.project_status("p")["reserved"] == 60
    assert sent == ["mac"]
    for _ in range(2):
        connect().settle(item.identity, 40, "bill-1", "verified-final-1")
    assert admin.project_status("p")["spent"] == 40
    assert debian.approve("debian-session", "p", "debian-resume")["state"] == "RESERVED"
    resumed = orders["debian-resume"]
    send(resumed, lambda: sent.append("debian"))
    send(resumed, lambda: sent.append("duplicate"))
    assert sent == ["mac", "debian"]
    connect().settle(resumed.identity, 60, "bill-2", "verified-final-2")
    status = admin.project_status("p")
    assert (status["spent"], status["reserved"], status["unresolved"]) == (100, 0, 0)
    print("timeout blocked, duplicate receipt counted once, final 40+60=100, sends=2")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
