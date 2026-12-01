"""Access to the local KiraBridge daemon: KirOS turns, team channel and MCP.

KirOS opens the same authenticated MCP connection ``kirabridge team`` uses
(``load_bridge_config`` -> ``local_peer`` -> ``MCPClientPool``). KirOS is its own CLI
agent; its model calls run through KiraBridge's OpenRouter agent (kind
``openrouter_api``): one ``agent.execute`` task per turn (``task_request``, then
``task_get`` until it ends), with the chosen model and, when switched on, KiraBridge's
reviewed file tools. KiraBridge holds keys, model list, approvals and the TollGate
budget check. KirOS never forwards prompts to other agents' windows; it reaches them
through the team channel (``team_message_send`` / ``team_messages``).
The principal token stays inside the peer.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from kirabridge.kiros_api import MCPClientPool, load_bridge_config, local_peer

from kiros.errors import KirosError
from kiros.text import visible

MESSAGE_KINDS = ("note", "question", "answer", "work", "result")
CALL_TIMEOUT = 30


ERROR_TEXT_LIMIT = 2000


def _structured(response: Any) -> dict:
    value = getattr(response, "structuredContent", None)
    if isinstance(value, dict):
        return value
    if getattr(response, "isError", False):
        # A rejected call (e.g. argument validation) carries its reason only as
        # text content. Show it bounded and escaped instead of hiding it.
        text = "\n".join(
            part.text
            for part in getattr(response, "content", None) or []
            if isinstance(getattr(part, "text", None), str)
        )
        error = {"code": "tool_error"}
        if text.strip():
            error["message"] = visible(text.strip()[:ERROR_TEXT_LIMIT])
        return {"error": error}
    return {"error": {"code": "invalid_response"}}


async def call(
    tool: str,
    arguments: dict,
    *,
    principal: str = "local",
    config_path: str | None = None,
    pool_factory=None,
) -> dict:
    """One daemon MCP tool call; errors come back as ``{"error": {...}}``."""
    try:
        config = load_bridge_config(config_path)
        peer = local_peer(config, principal)
    except Exception as exc:
        raise _bridge_error(exc) from None
    try:
        async with (pool_factory or MCPClientPool)(call_timeout=CALL_TIMEOUT) as pool:
            await pool.connect(peer)
            return _structured(await pool.call("daemon", tool, arguments))
    except KirosError:
        raise
    except Exception as exc:
        raise _bridge_error(exc, default="coord.unreachable") from None


RECEIVER = "kiros"
ANSWER_LIMIT = 60000
REQUEST_KINDS = frozenset({"question", "work"})


def default_principal(config_path: str | None = None) -> str:
    """KirOS speaks as ``kiros`` once KiraBridge knows that identity, else as the owner."""
    try:
        config = load_bridge_config(config_path)
    except Exception:
        return "local"
    return RECEIVER if RECEIVER in (getattr(config, "principals", None) or {}) else "local"


async def addressed(prompt: str, **options) -> dict | None:
    """The open request KiraBridge just typed into this session, acknowledged.

    KiraBridge delivers only the message body into the visible KirOS prompt. The
    matching unacknowledged request to ``kiros`` with exactly this body is that
    delivery; its acknowledgement tells the sender KirOS took it.
    """
    if options.get("principal") != RECEIVER:
        return None
    result = await call("message_receive", {"after": 0, "limit": 50}, **options)
    for message in result.get("messages") or []:
        if (
            isinstance(message, dict)
            and message.get("recipient") == RECEIVER
            and message.get("body") == prompt
            and message.get("kind") in REQUEST_KINDS
            and message.get("acknowledged") is None
            and isinstance(message.get("receipt"), str)
            and isinstance(message.get("id"), str)
        ):
            acked = await call(
                "message_ack",
                {"message_id": message["id"], "receipt": message["receipt"]},
                **options,
            )
            return None if acked.get("error") else message
    return await _team_request(prompt, **options)


INBOX_PAGES = 20
# KiraBridge's routing note for a team message, on the same line for KirOS.
TEAM_NOTE = re.compile(
    r"(?P<body>.+) \[Team (?P<team>[^,\]]+), Nachricht (?P<id>tm-[0-9a-f]{32}); "
    r"Antwort mit: team send\]"
)


async def _team_request(prompt: str, **options) -> dict | None:
    """A team message to ``kiros`` behind this line, acknowledged.

    KiraBridge types the team body plus its routing note with the message id. Without
    the note, the one inbox is searched for a team request with exactly this body.
    """
    note = TEAM_NOTE.fullmatch(prompt)
    if note:
        found = await call("message_get", {"message_id": note["id"]}, **options)
        if (
            found.get("recipient") != RECEIVER
            or found.get("team_id") != note["team"]
            or found.get("body") != note["body"]
            or found.get("kind") not in REQUEST_KINDS
            or found.get("acknowledged") is not None
        ):
            return None
        return await _team_ack(note["team"], note["id"], found.get("sender"), note["body"], options)
    cursor = {"after": 0, "after_direct": 0}
    for _ in range(INBOX_PAGES):
        page = await call("team_messages", {**cursor, "limit": 50, "body_chars": 4000}, **options)
        for item in page.get("items") or []:
            if (
                isinstance(item, dict)
                and item.get("source") == "team"
                and item.get("to") == RECEIVER
                and item.get("body") == prompt
                and item.get("body_truncated") is False
                and item.get("kind") in REQUEST_KINDS
                and item.get("acknowledged") is False
                and isinstance(item.get("id"), str)
                and isinstance(item.get("thread"), str)
            ):
                return await _team_ack(
                    item["thread"], item["id"], item.get("from"), prompt, options
                )
        following = page.get("next") or {}
        moved = {
            "after": following.get("after_team", cursor["after"]),
            "after_direct": following.get("after_direct", cursor["after_direct"]),
        }
        if not page.get("more") or moved == cursor:
            return None
        cursor = moved
    return None


async def _team_ack(team_id: str, message_id: str, sender, body: str, options) -> dict | None:
    acked = await call(
        "team_message_ack", {"team_id": team_id, "message_id": message_id}, **options
    )
    if acked.get("error") or not isinstance(sender, str):
        return None
    return {
        "id": message_id,
        "sender": sender,
        "team_id": team_id,
        "source": "team",
        "body": body,
    }


async def answer(message: dict, text: str, **options) -> dict:
    """Reply to an acknowledged request; one idempotent answer per message."""
    body = text[:ANSWER_LIMIT] or "-"
    key = "kiros-answer-" + message["id"]
    if message.get("source") == "team":
        request = send_arguments(
            message["team_id"], message["sender"], body, kind="answer", reply_to=message["id"]
        )
        request["request"]["idempotency_key"] = key
        return await call("team_message_send", request, **options)
    request = {
        "recipient": message["sender"],
        "conversation_id": message["conversation_id"],
        "idempotency_key": key,
        "body": body,
        "kind": "answer",
        "reply_to": message["id"],
    }
    return await call("message_send", {"message": request}, **options)


TERMINAL_STATES = {"completed", "failed", "blocked", "unknown", "cancelled"}
POLL_INTERVAL = 1.0


WRITE_OPERATIONS = frozenset({"file.write", "file.mkdir"})


def turn_request(
    agent: str,
    prompt: str,
    *,
    cwd: str,
    timeout: float,
    model: str | None = None,
    tools: tuple[str, ...] = (),
) -> dict:
    task_id = "kiros-" + uuid.uuid4().hex
    arguments: dict[str, Any] = {"agent": agent, "prompt": prompt, "cwd": cwd, "timeout": timeout}
    if model:
        arguments["model"] = model
    if tools:
        arguments["mcp_operations"] = list(tools)
        # Writes need KiraBridge's explicit local-tools scope; reads do not.
        arguments["local_tools"] = bool(WRITE_OPERATIONS & set(tools))
    return {
        "request": {
            "task_id": task_id,
            "idempotency_key": task_id,
            "operation": "agent.execute",
            "arguments": arguments,
        }
    }


async def ask(
    agent: str,
    prompt: str,
    *,
    cwd: str,
    timeout: float,
    principal: str = "local",
    config_path: str | None = None,
    pool_factory=None,
    on_approval=None,
    clock=time.monotonic,
    sleep=asyncio.sleep,
    model: str | None = None,
    tools: tuple[str, ...] = (),
) -> dict:
    """One KirOS turn through KiraBridge; returns the final task (never resent)."""
    try:
        config = load_bridge_config(config_path)
        peer = local_peer(config, principal)
    except Exception as exc:
        raise _bridge_error(exc) from None
    arguments = turn_request(agent, prompt, cwd=cwd, timeout=timeout, model=model, tools=tools)
    task_id = arguments["request"]["task_id"]
    deadline = clock() + timeout + 60
    try:
        async with (pool_factory or MCPClientPool)(call_timeout=CALL_TIMEOUT) as pool:
            await pool.connect(peer)
            task = _structured(await pool.call("daemon", "task_request", arguments))
            if task.get("approval_required") and on_approval is not None:
                on_approval(task.get("local_approval_url") or "")
            while not task.get("error") and task.get("state") not in TERMINAL_STATES:
                if clock() >= deadline:
                    raise KirosError("send.unconfirmed", task=task_id)
                await sleep(POLL_INTERVAL)
                task = _structured(await pool.call("daemon", "task_get", {"task_id": task_id}))
    except KirosError:
        raise
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise _bridge_error(exc, default="coord.unreachable") from None
    return {**task, "id": task.get("id") or task_id}


@dataclass(frozen=True)
class Model:
    id: str
    paid: bool
    tools: bool


@dataclass(frozen=True)
class Engine:
    """KiraBridge's OpenRouter agent that runs KirOS turns, and what it offers."""

    agent: str
    configured_model: str | None
    models: tuple[Model, ...]
    tool_operations: tuple[str, ...]

    def model(self, model_id: str) -> Model | None:
        return next((m for m in self.models if m.id == model_id), None)


async def engine(**options) -> Engine:
    """The permitted ``openrouter_api`` agent (``openrouter`` first) from the inventory."""
    result = await call("agent_inventory", {}, **options)
    if result.get("error"):
        raise _bridge_error(SimpleNamespace(code=result["error"].get("code")))
    candidates = []
    for item in result.get("agents") or []:
        if not isinstance(item, dict) or item.get("kind") != "openrouter_api":
            continue
        handoff = item.get("visible_handoff")
        permission = handoff.get("permission") if isinstance(handoff, dict) else None
        if not isinstance(permission, dict) or permission.get("authorized") is not True:
            continue
        if isinstance(item.get("id"), str):
            candidates.append(item)
    if not candidates:
        raise KirosError("engine.missing")
    item = min(candidates, key=lambda c: (c["id"] != "openrouter", c["id"]))
    rows = item.get("selectable_models")
    if not isinstance(rows, list):
        raise KirosError("engine.old")
    models = tuple(
        Model(visible(row["id"])[:128], row.get("paid") is True, row.get("tools") is True)
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    )
    operations = tuple(
        op for op in item.get("tool_operations") or [] if isinstance(op, str) and op.isascii()
    )
    configured = item.get("configured_model")
    return Engine(
        agent=item["id"],
        configured_model=configured if isinstance(configured, str) else None,
        models=models,
        tool_operations=operations,
    )


async def list_tools(
    *, principal: str = "local", config_path: str | None = None, pool_factory=None
) -> list[str]:
    try:
        config = load_bridge_config(config_path)
        peer = local_peer(config, principal)
    except Exception as exc:
        raise _bridge_error(exc) from None
    try:
        async with (pool_factory or MCPClientPool)(call_timeout=CALL_TIMEOUT) as pool:
            await pool.connect(peer)
            tools = await pool.list_tools("daemon")
    except Exception as exc:
        raise _bridge_error(exc, default="coord.unreachable") from None
    return sorted(getattr(tool, "name", str(tool)) for tool in tools)


def send_arguments(
    team_id: str, recipient: str, body: str, *, kind: str = "note", reply_to: str | None = None
) -> dict:
    if kind not in MESSAGE_KINDS:
        raise KirosError("coord.kind", kinds=", ".join(MESSAGE_KINDS))
    if not body.strip():
        raise KirosError("err.prompt_empty")
    return {
        "request": {
            "team_id": team_id,
            "recipient": recipient,
            "body": body,
            "kind": kind,
            "reply_to": reply_to,
            "idempotency_key": "kiros-" + uuid.uuid4().hex,
        }
    }


async def send(team_id: str, recipient: str, body: str, **options) -> dict:
    kind = options.pop("kind", "note")
    reply_to = options.pop("reply_to", None)
    arguments = send_arguments(team_id, recipient, body, kind=kind, reply_to=reply_to)
    return await call("team_message_send", arguments, **options)


async def inbox(team_id: str | None = None, **options) -> dict:
    """Without a team: the principal's one inbox; with a team: that team's log."""
    return await call("team_messages", {"team_id": team_id} if team_id else {}, **options)


def format_messages(result: dict) -> list[str]:
    """One line per message; message bodies are data and are printed as text only."""
    messages = result.get("messages", result.get("items"))
    if not isinstance(messages, list):
        return [json.dumps(result, ensure_ascii=False, indent=2)]
    lines = []
    for item in messages:
        if not isinstance(item, dict):
            continue
        body = " ".join(str(item.get("body") or "").split())
        sender = item.get("sender", item.get("from", "?"))
        recipient = item.get("recipient", item.get("to", "?"))
        lines.append(f"[{item.get('kind', '?')}] {sender} -> {recipient}: {visible(body)}")
    return lines


def _bridge_error(exc: Exception, *, default: str = "coord.config") -> KirosError:
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code.replace("_", "").isalnum():
        return KirosError("coord.failed_code", code=code)
    return KirosError(default)
