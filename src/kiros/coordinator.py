"""Coordinator access to the local KiraBridge daemon (SPEC K1): team channel and MCP.

KirOS opens the same authenticated MCP connection ``kirabridge team`` and
``kirabridge message`` use (``load_bridge_config`` -> ``local_peer`` ->
``MCPClientPool``). There is no second message store: ``/send`` is the daemon's
``team_message_send``, ``/inbox`` its ``team_messages``, and every other tool the
principal is granted (``team_work_create`` to hand work to a worker, ...) is
reachable through ``kiros mcp call``. The principal token stays inside the peer.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from kirabridge.kiros_api import MCPClientPool, load_bridge_config, local_peer

from kiros.provider import KirosError
from kiros.tools import visible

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
