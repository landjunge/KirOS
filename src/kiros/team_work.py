"""Team work and coordinator commands over KiraBridge's existing MCP tools.

``assign``, ``claim``, ``progress`` and ``complete`` call ``team_work_create``,
``team_work_claim``, ``team_work_progress`` and ``team_work_complete``. The
coordinator commands call ``team_coordinator_status`` and
``team_coordinator_handoff``. KirOS adds no state and no second protocol.

A write is sent at most once. Its idempotency key is chosen before the call and
never changes. If the outcome cannot be read (transport failure, timeout,
unreadable reply) KirOS reports the key and sends nothing again; only the
operator may repeat the exact request with ``--key``, which KiraBridge answers
from its own record instead of acting twice.
"""

from __future__ import annotations

import asyncio
import re
import uuid

from kiros import coordinator
from kiros.errors import KirosError
from kiros.i18n import t
from kiros.text import visible

NAME = re.compile(r"[a-z][a-z0-9_-]{0,79}")
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
# KiraBridge's TeamCoordinatorHandoff.session_id. It forbids "#", so a local
# identity such as "claude#2" is not a provider session id and is never sent.
SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,255}")
MAX_TITLE = 256
MAX_BODY = 65536
MAX_SUMMARY = 240
MAX_RESULT = 65536
MAX_STATE = 16384
MAX_GENERATION = 2**63 - 1


def new_key() -> str:
    return "kiros-" + uuid.uuid4().hex


def _key(value: str | None) -> str:
    if value is None:
        return new_key()
    if KEY.fullmatch(value) is None:
        raise KirosError("work.key")
    return value


def _id(value: object, field: str, limit: int = 128) -> str:
    if not isinstance(value, str) or not value or len(value) > limit or not value.isprintable():
        raise KirosError("work.field", field=field)
    if value != value.strip() or " " in value:
        raise KirosError("work.field", field=field)
    return value


def _session(value: object) -> str:
    if not isinstance(value, str) or SESSION.fullmatch(value) is None:
        raise KirosError("work.session")
    return value


def _text(value: object, field: str, limit: int, *, required: bool) -> str:
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise KirosError("work.field", field=field)
    return value


def assign_request(
    team_id: str,
    assignee: str,
    title: str,
    body: str,
    *,
    parent_id: str | None = None,
    assignee_session: str | None = None,
    key: str | None = None,
) -> dict:
    if not isinstance(assignee, str) or NAME.fullmatch(assignee) is None:
        raise KirosError("work.field", field="assignee")
    request = {
        "team_id": _id(team_id, "team"),
        "assignee": assignee,
        "title": _text(title, "title", MAX_TITLE, required=True),
        "body": _text(body, "body", MAX_BODY, required=True),
        "parent_id": None if parent_id is None else _id(parent_id, "parent"),
        "idempotency_key": _key(key),
    }
    if assignee_session is not None:
        if (
            not isinstance(assignee_session, str)
            or LOCAL_SESSION.fullmatch(assignee_session) is None
        ):
            raise KirosError("work.assignee_session")
        request["assignee_session"] = assignee_session
    return {"request": request}


def claim_request(team_id: str, work_id: str, *, key: str | None = None) -> dict:
    return {
        "request": {
            "team_id": _id(team_id, "team"),
            "work_id": _id(work_id, "work"),
            "idempotency_key": _key(key),
        }
    }


def progress_request(
    team_id: str, work_id: str, summary: str, *, blocked: bool = False, key: str | None = None
) -> dict:
    summary = _text(summary, "summary", MAX_SUMMARY, required=True)
    if not summary.isprintable():
        raise KirosError("work.field", field="summary")
    return {
        "request": {
            **claim_request(team_id, work_id, key=key)["request"],
            "summary": summary.strip(),
            "status": "blocked" if blocked else "progress",
        }
    }


def complete_request(
    team_id: str, work_id: str, result: str, *, success: bool = True, key: str | None = None
) -> dict:
    return {
        "request": {
            **claim_request(team_id, work_id, key=key)["request"],
            "result": _text(result, "result", MAX_RESULT, required=False),
            "success": bool(success),
        }
    }


def _unconfirmed(arguments: dict) -> KirosError:
    return KirosError("work.unconfirmed", key=arguments["request"]["idempotency_key"])


async def _write(invoke, tool: str, arguments: dict, sender: dict) -> dict:
    """One call. No retry. An unreadable outcome is reported, never repeated."""
    try:
        result = await invoke(tool, {**arguments, "expected_sender": sender})
    except KirosError:
        raise
    except (Exception, asyncio.CancelledError):
        raise _unconfirmed(arguments) from None
    error = result.get("error")
    if isinstance(error, dict) and error.get("code") == "invalid_response":
        raise _unconfirmed(arguments)
    return result


LOCAL_SESSION = re.compile(r"[a-z][a-z0-9_-]{0,40}#[1-9][0-9]{0,6}")


def _who(value: object) -> str:
    return visible(" ".join(str(value).split()))[:80]


async def verify_account(invoke, principal: str, *, require_sender_v1: bool = False) -> str | None:
    """Ask KiraBridge who this connection is before any write; nothing is sent otherwise.

    ``session_whoami`` is a read. Its principal must be the one requested, and a session
    it names must be a well-formed local id (the server has already verified the key).
    Returns that session id, or None for an explicit null (a client without a session).
    """
    try:
        who = await invoke("session_whoami", {})
    except KirosError:
        raise
    except Exception:
        raise KirosError("work.account_unreadable") from None
    if not isinstance(who, dict):
        raise KirosError("work.account_unreadable")
    expected = getattr(invoke, "expected_session", None)
    error = who.get("error")
    if error is not None:
        if expected is not None:
            raise KirosError("work.sender_mismatch")
        code = error.get("code") if isinstance(error, dict) else None
        raise KirosError("work.account_refused", code=_who(code if code else "?"))
    actual = who.get("principal")
    if not isinstance(actual, str) or not actual:
        raise KirosError("work.account_unreadable")
    # A missing "session" is an unreadable answer; an explicit null is the legacy path
    # of a client that carries no session and stays allowed.
    if "session" not in who:
        raise KirosError("work.account_unreadable")
    session = who["session"]
    if expected is not None and (session != expected or actual != principal):
        raise KirosError("work.sender_mismatch")
    if actual != principal:
        raise KirosError("work.wrong_account", expected=_who(principal), actual=_who(actual))
    if session is not None and (
        not isinstance(session, str) or LOCAL_SESSION.fullmatch(session) is None
    ):
        raise KirosError("work.account_unreadable")
    # Older FastMCP servers may ignore unknown top-level arguments and still write.
    if require_sender_v1 and who.get("team_expected_sender_v1") is not True:
        raise KirosError("work.sender_unsupported")
    return session


async def write(tool: str, arguments: dict, **options) -> dict:
    async with coordinator.connection(**options) as invoke:
        sender = await invoke.verified_sender(options.get("principal", "local"))
        return await _write(invoke, tool, arguments, sender)


async def assign(
    team_id: str,
    assignee: str,
    title: str,
    body: str,
    *,
    parent_id: str | None = None,
    assignee_session: str | None = None,
    key: str | None = None,
    **options,
) -> dict:
    arguments = assign_request(
        team_id,
        assignee,
        title,
        body,
        parent_id=parent_id,
        assignee_session=assignee_session,
        key=key,
    )
    return await write("team_work_create", arguments, **options)


async def claim(team_id: str, work_id: str, *, key: str | None = None, **options) -> dict:
    return await write("team_work_claim", claim_request(team_id, work_id, key=key), **options)


async def progress(
    team_id: str,
    work_id: str,
    summary: str,
    *,
    blocked: bool = False,
    key: str | None = None,
    **options,
) -> dict:
    arguments = progress_request(team_id, work_id, summary, blocked=blocked, key=key)
    return await write("team_work_progress", arguments, **options)


async def complete(
    team_id: str,
    work_id: str,
    result: str,
    *,
    success: bool = True,
    key: str | None = None,
    **options,
) -> dict:
    arguments = complete_request(team_id, work_id, result, success=success, key=key)
    return await write("team_work_complete", arguments, **options)


async def coordinator_status(team_id: str, **options) -> dict:
    return await coordinator.call(
        "team_coordinator_status", {"team_id": _id(team_id, "team")}, **options
    )


def handoff_request(
    team_id: str,
    status: dict,
    target: str,
    session_id: str,
    *,
    work_state: str = "",
    key: str | None = None,
) -> dict:
    """Bind a handoff to what KiraBridge currently reports. Nothing is guessed."""
    if not isinstance(target, str) or NAME.fullmatch(target) is None:
        raise KirosError("work.field", field="principal")
    session_id = _session(session_id)
    work_state = _text(work_state, "state", MAX_STATE, required=False)
    if status.get("can_manage") is not True:
        raise KirosError("work.handoff_denied")
    if status.get("pending"):
        raise KirosError("work.handoff_pending")
    revision = status.get("revision")
    if type(revision) is not int or revision < 1:
        raise KirosError("work.handoff_unreadable")
    matches = [
        item
        for item in status.get("candidates") or []
        if isinstance(item, dict)
        and item.get("principal") == target
        and item.get("session_id") == session_id
    ]
    if len(matches) != 1:
        raise KirosError("work.handoff_candidate")
    generation = matches[0].get("generation")
    if type(generation) is not int or not 0 <= generation <= MAX_GENERATION:
        raise KirosError("work.handoff_unreadable")
    return {
        "request": {
            "team_id": _id(team_id, "team"),
            "principal": target,
            "session_id": session_id,
            "generation": generation,
            "expected_revision": revision,
            "idempotency_key": _key(key),
            "work_state": work_state,
        }
    }


async def coordinator_handoff(
    team_id: str,
    target: str,
    session_id: str,
    *,
    work_state: str = "",
    key: str | None = None,
    **options,
) -> dict:
    """Read the status once, then offer the exact listed session once."""
    team_id = _id(team_id, "team")
    key = _key(key)
    if not isinstance(target, str) or NAME.fullmatch(target) is None:
        raise KirosError("work.field", field="principal")
    _session(session_id)
    _text(work_state, "state", MAX_STATE, required=False)
    async with coordinator.connection(**options) as invoke:
        tool = "team_coordinator_handoff"
        sender = await invoke.verified_sender(options.get("principal", "local"))
        status = await invoke("team_coordinator_status", {"team_id": team_id})
        if "error" in status:
            return status
        arguments = handoff_request(
            team_id, status, target, session_id, work_state=work_state, key=key
        )
        return await _write(invoke, tool, arguments, sender)


THREAD_LIMIT = 20
CODEX_CLI = re.compile(r"codex#[1-9][0-9]{0,6}")


def _history_id(value: object, pattern: re.Pattern = SESSION) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        return "?"
    return value if len(value) <= 36 else value[:23] + "…" + value[-12:]


def _thread_history(status: dict) -> list[str]:
    """Only historical fields from the response. Never infer a live or eligible session."""
    rows = status.get("codex_threads")
    if not isinstance(rows, list):
        return [t("work.threads.unavailable")]
    lines = [t("work.threads.header")] if rows else [t("work.threads.empty")]
    for item in rows[:THREAD_LIMIT]:
        if not isinstance(item, dict):
            lines.append("  ?")
            continue
        source = item.get("source")
        if source not in ("cli", "native"):
            source = "unknown"
        generation = item.get("generation")
        if type(generation) is not int or not 0 <= generation <= MAX_GENERATION:
            generation = "?"
        at = item.get("observed_at")
        if type(at) not in (int, float) or not 0 < at < 2**63:
            at = "?"
        lines.append(
            f"  {_history_id(item.get('principal'), NAME)} {source}"
            f"  cli={_history_id(item.get('cli_session_id'), CODEX_CLI)}"
            f"  provider={_history_id(item.get('provider_session_id'))}"
            f"  thread={_history_id(item.get('thread_id'))}"
            f"  gen={generation}  at={at}  work={_history_id(item.get('work_id'))}"
        )
    truncated = status.get("codex_threads_truncated")
    if truncated is True or len(rows) > THREAD_LIMIT:
        lines.append(t("work.threads.truncated"))
    elif truncated is not False:
        lines.append(t("work.threads.incomplete"))
    return lines


def format_status(status: dict) -> list[str]:
    def shown(value) -> str:
        return visible(" ".join(str(value).split()))

    lines = [
        f"coordinator {shown(status.get('coordinator') or '-')}"
        f"  revision {shown(status.get('revision'))}"
        f"  manage {'yes' if status.get('can_manage') is True else 'no'}"
    ]
    session = status.get("session")
    if isinstance(session, dict):
        lines.append(
            f"  session {shown(session.get('principal'))} {shown(session.get('session_id'))}"
            f" generation {shown(session.get('generation'))}"
        )
    selected = status.get("kiros_coordinator")
    if isinstance(selected, dict) and selected.get("addressing") == "recipient_session":
        selected_id = selected.get("session_id")
        if isinstance(selected_id, str) and LOCAL_SESSION.fullmatch(selected_id):
            lines.append("  " + t("work.kiros_coordinator", session=selected_id))
    pending = status.get("pending")
    if isinstance(pending, dict):
        lines.append(
            f"  pending {shown(pending.get('principal'))} {shown(pending.get('session_id'))}"
            f" generation {shown(pending.get('generation'))} work {shown(pending.get('work_id'))}"
        )
    for item in status.get("candidates") or []:
        if isinstance(item, dict):
            lines.append(
                f"  candidate {shown(item.get('principal'))} {shown(item.get('session_id'))}"
                f" generation {shown(item.get('generation'))} {shown(item.get('state'))}"
            )
    lines.extend(_thread_history(status))
    return lines
