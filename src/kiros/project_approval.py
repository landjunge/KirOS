"""Host-side reservation for an explicitly approved KirOS order.

The authenticated host supplies both lookups and one authoritative TollGate
client. Neither a device name nor client-supplied identity/price fields are
accepted. This helper cannot dispatch, release or settle work.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol


class ApprovalDenied(ValueError):
    """No authoritative match for this session and order."""


@dataclass(frozen=True)
class ProjectOrder:
    """Immutable host record for one reviewed attempt. Never deserialize from UI input."""

    owner_id: str
    project_journal_id: str
    identity: Any
    quote: Any


class ReservationPort(Protocol):
    def reserve(
        self, identity: Any, quote: Any, *, expected_project_journal_id: str
    ) -> dict[str, Any]: ...


@dataclass(frozen=True)
class ProjectApprovals:
    current_user: Callable[[str], str | None]
    pending_order: Callable[[str, str], ProjectOrder | None]
    authority: ReservationPort

    def approve(self, session: str, project_id: str, attempt_id: str) -> dict[str, Any]:
        """Resolve the current authenticated user for each explicit approval."""
        if not all(isinstance(s, str) and s.strip() for s in (session, project_id, attempt_id)):
            raise ApprovalDenied("approval_unavailable")
        user = self.current_user(session)
        if not isinstance(user, str) or not user.strip():
            raise ApprovalDenied("approval_unavailable")
        order = self.pending_order(project_id, attempt_id)
        if (
            order is None
            or order.owner_id != user
            or order.identity.scope.project_id != project_id
            or order.identity.attempt_id != attempt_id
            or not isinstance(order.project_journal_id, str)
            or not order.project_journal_id.strip()
        ):
            raise ApprovalDenied("approval_unavailable")
        # No fallback to a local balance or a second call after an ambiguous response.
        return self.authority.reserve(
            order.identity,
            order.quote,
            expected_project_journal_id=order.project_journal_id,
        )
