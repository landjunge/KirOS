from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kiros.project_approval import ApprovalDenied, ProjectApprovals, ProjectOrder


def make_host(owner="user", binding="journal"):
    identity = SimpleNamespace(scope=SimpleNamespace(project_id="p"), attempt_id="request")
    record = ProjectOrder(owner, binding, identity, object())
    sessions = {"desktop": "user", "web": "user", "foreign": "someone"}
    return ProjectApprovals(sessions.get, lambda *_: record, Mock())


@pytest.mark.parametrize("session", ["desktop", "web"])
def test_port_receives_only_trusted_order(session):
    host = make_host()
    record = host.pending_order("p", "request")
    host.approve(session, "p", "request")
    host.authority.reserve.assert_called_once_with(
        record.identity, record.quote, expected_project_journal_id="journal"
    )


@pytest.mark.parametrize(
    "session,project,attempt,binding",
    [
        ("foreign", "p", "request", "journal"),
        ("expired", "p", "request", "journal"),
        ("web", "other", "request", "journal"),
        ("web", "p", "different", "journal"),
        ("web", "p", "request", ""),
    ],
)
def test_missing_or_foreign_binding_stops_before_reservation(session, project, attempt, binding):
    host = make_host(binding=binding)
    with pytest.raises(ApprovalDenied):
        host.approve(session, project, attempt)
    host.authority.reserve.assert_not_called()


def test_no_retry_after_lost_reply():
    host = make_host()
    host.authority.reserve.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        host.approve("web", "p", "request")
    assert host.authority.reserve.call_count == 1
