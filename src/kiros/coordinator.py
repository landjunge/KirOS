"""Access to the local KiraBridge daemon: KirOS turns, team channel and MCP.

KirOS opens the same authenticated MCP connection ``kirabridge team`` uses
(``load_bridge_config`` -> ``local_peer`` -> ``MCPClientPool``). KirOS is its own CLI
agent; its model calls run through a KiraBridge API profile: one
``agent.execute`` task per turn (``task_request``, then
``task_get`` until it ends), with the chosen model and, when switched on, KiraBridge's
reviewed file tools. KiraBridge holds keys, model list, approvals and the TollGate
budget check. KirOS never forwards prompts to other agents' windows; it reaches them
through the team channel (``team_message_send`` / ``team_messages``).
The principal token stays inside the peer.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, replace
from decimal import Decimal, localcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from kirabridge import kiros_api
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


SESSION_ENVIRONMENT = "KIRABRIDGE_SESSION_FILE"
SENDER_TOOLS = frozenset(
    {
        "team_work_create",
        "team_work_claim",
        "team_work_progress",
        "team_work_complete",
        "team_coordinator_handoff",
    }
)


def _expected_session(peer) -> str | None:
    """Pin only the public ID from the exact peer about to connect. Never reopen the file."""
    from kiros.team_work import LOCAL_SESSION

    header = getattr(peer, "session", None)
    if header is None and not os.environ.get(SESSION_ENVIRONMENT):
        return None
    if not isinstance(header, str):
        raise KirosError("work.sender_mismatch")
    identity, _, credential = header.partition(":")
    if not LOCAL_SESSION.fullmatch(identity) or not credential:
        raise KirosError("work.sender_mismatch")
    return identity


@dataclass(frozen=True, repr=False)
class _Invocation:
    pool: Any
    expected_session: str | None

    async def __call__(self, tool: str, arguments: dict) -> dict:
        return _structured(await self.pool.call("daemon", tool, arguments))

    async def verified_sender(self, principal: str) -> dict:
        from kiros.team_work import verify_account

        session = await verify_account(self, principal, require_sender_v1=True)
        return {"principal": principal, "session": session}

    async def verify_bound(self, principal: str, *, require_account: bool = False) -> None:
        if require_account or self.expected_session is not None:
            from kiros.team_work import verify_account

            await verify_account(self, principal)

    async def budget_pause_supported(self, principal: str) -> bool:
        if self.expected_session is None:
            return False
        who = await self("session_whoami", {})
        if (
            who.get("error")
            or who.get("principal") != principal
            or who.get("session") != self.expected_session
        ):
            raise KirosError("work.sender_mismatch")
        return who.get("tollgate_budget_resume_v1") is True


@asynccontextmanager
async def connection(
    *,
    principal: str = "local",
    config_path: str | None = None,
    pool_factory=None,
):
    """Share one authenticated daemon connection across related reads."""
    try:
        config = load_bridge_config(config_path)
        peer = local_peer(config, principal)
    except Exception as exc:
        raise _bridge_error(exc) from None
    try:
        async with (pool_factory or MCPClientPool)(call_timeout=CALL_TIMEOUT) as pool:
            invoke = _Invocation(pool, _expected_session(peer))
            await pool.connect(peer)
            yield invoke
    except KirosError:
        raise
    except Exception as exc:
        raise _bridge_error(exc, default="coord.unreachable") from None


async def call(tool: str, arguments: dict, **options) -> dict:
    """One daemon MCP tool call; errors come back as ``{"error": {...}}``."""
    async with connection(**options) as invoke:
        # Generic MCP calls may write, including message sends and acknowledgements.
        if tool in SENDER_TOOLS:
            sender = await invoke.verified_sender(options.get("principal", "local"))
            if "expected_sender" in arguments and arguments["expected_sender"] != sender:
                raise KirosError("work.sender_mismatch")
            arguments = {**arguments, "expected_sender": sender}
        elif tool not in {"session_whoami", "team_coordinator_status", "agent_inventory"}:
            await invoke.verify_bound(options.get("principal", "local"))
        return await invoke(tool, arguments)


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


@contextmanager
def _reserve_codex_ledger(path: Path):
    # A separate SQLite writer lock serializes independent CLI invocations
    # without holding a write transaction on the durable task ledger.
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = path.with_suffix(".lock.sqlite3")
    fd = os.open(lock, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    connection = sqlite3.connect(lock, timeout=0)
    try:
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            raise KirosError("codex.team_busy") from None
        yield
    finally:
        connection.close()


def _team_entry_available(entry: dict) -> bool:
    """Check availability only. Neither host format proves a new delivery."""
    # rc83 has no archive/pending flags. This only permits requesting a
    # claim. A host without the claim capability still cannot start a turn.
    if not any(k in entry for k in ("archive", "counts_toward_pending", "awaiting_ack")):
        return (
            entry.get("delivery_active") is True
            and entry.get("hold", False) is None
            and entry.get("withdrawal", False) is None
            and entry.get("history_preserved") is True
            and entry.get("execution_state") == "queued"
        )
    if any(entry.get(key, False) is not None for key in ("hold", "withdrawal", "archive")):
        return False
    # Older hosts track pending mail. Direct hosts track only the in-flight
    # transfer, which must not race the explicitly requested local turn.
    active = entry.get("delivery_active")
    pending = entry.get("counts_toward_pending")
    awaiting = entry.get("awaiting_ack")
    # Current team inboxes keep unread mail pending after transport completion.
    # This still requires the separate revision-bound, single-use turn claim.
    if active is False and pending is True and awaiting is True:
        return (
            entry.get("execution_state") == "queued"
            and entry.get("state") == "queued"
            and entry.get("history_preserved") is True
            and bool(entry.get("revision"))
        )
    return (active is True and pending is True and awaiting is True) or (
        active is False and pending is False and awaiting is False
    )


async def _claim_new_team_turn(pool, message: dict, revision: str) -> None:
    """Require a single-use host claim. Never infer freshness from queue flags."""
    claim = getattr(kiros_api, "claim_team_turn", None)
    if not callable(claim) or not isinstance(revision, str) or not revision.strip():
        raise KirosError("codex.team_claim")
    binding = {
        "team_id": message["team_id"],
        "message_id": message["id"],
        "sender_session": message["sender_session"],
        "recipient_session": message["recipient_session"],
        "body_sha256": hashlib.sha256(message["body"].encode("utf-8")).hexdigest(),
        "revision": revision,
        "nonce": uuid.uuid4().hex,
    }
    try:
        proof = await claim(pool, **binding)
    except Exception:
        raise KirosError("codex.team_claim") from None
    if not isinstance(proof, dict) or proof != {**binding, "state": "newly_claimed"}:
        raise KirosError("codex.team_claim")


async def codex_team_once(
    team_id: str,
    message_id: str,
    *,
    executable: Path,
    cwd: Path,
    config_path: str | None,
) -> dict:
    """Process one explicitly addressed Team request in one owned Codex event loop."""
    from kiros.codex_host import TASK_ID, AppServer, CodexHost, Ledger, state_path
    from kiros.session import MAX_PROMPT_BYTES

    if not TASK_ID.fullmatch(message_id) or not message_id.startswith("tm-"):
        raise KirosError("codex.team_request")
    try:
        config = load_bridge_config(config_path)
        peer = local_peer(config, RECEIVER)
        expected = _expected_session(peer)
        async with MCPClientPool(call_timeout=CALL_TIMEOUT) as pool:
            await pool.connect(peer)

            async def tool(name, arguments):
                return _structured(await pool.call("daemon", name, arguments))

            identity = await tool("session_whoami", {})
            session = identity.get("session")
            if (
                identity.get("principal") != RECEIVER
                or (expected is not None and session != expected)
                or not isinstance(session, str)
                or not re.fullmatch(r"kiros#[1-9][0-9]{0,6}", session)
            ):
                raise KirosError("codex.session_invalid")

            # team_context reads without the inbox's automatic acknowledgement hook.
            context = await tool("team_context", {"team_id": team_id})
            matches = [
                row
                for row in context.get("messages", [])
                if isinstance(row, dict) and row.get("id") == message_id
            ]
            if len(matches) != 1:
                raise KirosError("codex.team_request")
            message = matches[0]
            body, sender = message.get("body"), message.get("sender")
            origin_session = message.get("sender_session")
            if (
                message.get("team_id") != team_id
                or message.get("recipient") != RECEIVER
                or message.get("recipient_session") != session
                or message.get("kind") not in REQUEST_KINDS
                or message.get("body_truncated") is not False
                or not isinstance(body, str)
                or not body.strip()
                or len(body.encode("utf-8")) > MAX_PROMPT_BYTES
                or not isinstance(sender, str)
                or not sender
                or not isinstance(origin_session, str)
                or not origin_session.strip()
            ):
                raise KirosError("codex.team_request")
            if message.get("acknowledged") is not None:
                return {"message_id": message_id, "state": "already_acknowledged"}

            # The command names one request. A context read alone never starts work.
            queue_entry = await tool(
                "queue_entry", {"queue_id": "team-messages", "item_id": message_id, "max_chars": 1}
            )
            if (
                queue_entry.get("id") != message_id
                or queue_entry.get("target") != RECEIVER
                or queue_entry.get("state") != "queued"
                or not _team_entry_available(queue_entry)
            ):
                raise KirosError("codex.team_request")

            ledger_path = state_path()
            with _reserve_codex_ledger(ledger_path):
                ledger = Ledger(ledger_path)
                try:
                    drained = False
                    if ledger.get(message_id) is None:
                        await _claim_new_team_turn(pool, message, queue_entry.get("revision"))
                        server = await AppServer.start(str(executable), cwd)
                        try:
                            host = await CodexHost.open(server, ledger, cwd, session=session)
                            await host.submit(message_id, body)
                            await host.wait(message_id, timeout=300)
                        finally:
                            # Also on an error: an unread end never leaves a sendable answer.
                            try:
                                drained = await server.close()
                            finally:
                                if not drained and ledger.get(message_id) is not None:
                                    ledger.update(
                                        message_id,
                                        state="unknown",
                                        reason="reader_incomplete",
                                        answer=None,
                                    )
                    # Closing the own process still processes its last events, and a late
                    # contradiction withdraws the answer: judge the stored state after
                    # the close, never the record read before it.
                    record = ledger.get(message_id)
                    if (
                        record is None
                        or record["session"] != session
                        or record["body_sha256"] != hashlib.sha256(body.encode("utf-8")).hexdigest()
                        or record["state"] != "completed"
                        or not isinstance(record["answer"], str)
                        or not record["answer"].strip()
                    ):
                        raise KirosError("codex.team_unconfirmed")
                    if drained:
                        # Commit the positive close only after checking the final row.
                        record = ledger.update(
                            message_id, evidence={**record["evidence"], "reader_drained": True}
                        )
                    elif record["evidence"].get("reader_drained") is not True:
                        ledger.update(
                            message_id, state="unknown", reason="reader_incomplete", answer=None
                        )
                        raise KirosError("codex.team_unconfirmed")
                finally:
                    ledger.db.close()

            # An ambiguous send must leave the original unacknowledged. Re-running the
            # same ID reuses the proved answer and the same session-scoped reply key.
            reply = await tool(
                "team_message_send",
                {
                    "request": {
                        "team_id": team_id,
                        "recipient": sender,
                        "recipient_session": origin_session,
                        "body": record["answer"],
                        "kind": "answer",
                        "reply_to": message_id,
                        "idempotency_key": "kiros-codex-answer-"
                        + hashlib.sha256(message_id.encode("utf-8")).hexdigest(),
                    }
                },
            )
            reply_id = reply.get("id")
            if (
                reply.get("error")
                or not isinstance(reply_id, str)
                or not reply_id.startswith("tm-")
                or reply.get("team_id") != team_id
                or reply.get("sender") != RECEIVER
                or reply.get("sender_session") != session
                or reply.get("recipient") != sender
                or reply.get("recipient_session") != origin_session
                or reply.get("reply_to") != message_id
                or reply.get("kind") != "answer"
                or reply.get("body") != record["answer"]
            ):
                raise KirosError("codex.team_unconfirmed")
            ack = await tool("team_message_ack", {"team_id": team_id, "message_id": message_id})
            if (
                ack.get("error")
                or ack.get("team_id") != team_id
                or ack.get("id") != message_id
                or ack.get("recipient") != RECEIVER
                or ack.get("recipient_session") != session
                or ack.get("acknowledged") is None
            ):
                raise KirosError("codex.team_unconfirmed")
            return {"message_id": message_id, "reply_id": reply_id, "state": "acknowledged"}
    except KirosError:
        raise
    except Exception:
        raise KirosError("codex.team_unconfirmed") from None


TEAM_NOTE = re.compile(
    r"(?P<body>.+) \[Team (?P<team>[^,\]]+), Nachricht (?P<id>tm-[0-9a-f]{32}); "
    r"Antwort mit: team send\]"
)


async def addressed(prompt: str, **options) -> dict | None:
    """Plain input is local. A routing note identifies a candidate, never a grant."""
    note = TEAM_NOTE.fullmatch(prompt)
    if not note:
        if "[Team " in prompt and "Nachricht " in prompt:
            raise KirosError("repl.origin_unknown")
        return None
    if options.get("principal") != RECEIVER:
        raise KirosError("repl.origin_unknown")
    try:
        config = load_bridge_config(options.get("config_path"))
        async with MCPClientPool(call_timeout=CALL_TIMEOUT) as pool:
            await pool.connect(local_peer(config, RECEIVER))

            async def read(tool, arguments):
                response = await pool.call("daemon", tool, arguments)
                row = _structured(response)
                if getattr(response, "isError", False) or "error" in row:
                    raise KirosError("repl.origin_unknown")
                return row

            identity = await read("session_whoami", {})
            session = identity.get("session")
            if identity.get("principal") != RECEIVER or not isinstance(session, str) or not session:
                raise KirosError("repl.origin_unknown")
            mid = note["id"]
            team = note["team"]
            entry = await read(
                "queue_entry", {"queue_id": "team-messages", "item_id": mid, "max_chars": 1}
            )
            if (
                entry.get("id") != mid
                or entry.get("target") != RECEIVER
                or entry.get("state") != "queued"
                or not _team_entry_available(entry)
            ):
                raise KirosError("repl.origin_unknown")
            found = await read("message_get", {"message_id": mid})
            if (
                found.get("id") != mid
                or found.get("team_id") != team
                or found.get("recipient") != RECEIVER
                or found.get("recipient_session") != session
                or found.get("kind") not in REQUEST_KINDS
                or found.get("body") != note["body"]
                or found.get("acknowledged", False) is not None
                or not all(
                    isinstance(found.get(k), str) and found[k].strip()
                    for k in ("sender", "sender_session")
                )
            ):
                raise KirosError("repl.origin_unknown")
            await _claim_new_team_turn(pool, found, entry.get("revision"))
            ack = await read("team_message_ack", {"team_id": team, "message_id": mid})
            if not ack.get("acknowledged") or any(
                ack.get(key) != found[key]
                for key in (
                    "team_id",
                    "id",
                    "sender",
                    "sender_session",
                    "recipient",
                    "recipient_session",
                )
            ):
                raise KirosError("repl.origin_unknown")
            return {**found, "source": "team"}
    except KirosError:
        raise
    except Exception:
        raise KirosError("repl.origin_unknown") from None


async def answer(message: dict, text: str, **options) -> dict:
    """Reply to an acknowledged request; one idempotent answer per message."""
    body = text[:ANSWER_LIMIT] or "-"
    key = "kiros-answer-" + message["id"]
    if message.get("source") == "team":
        request = send_arguments(
            message["team_id"],
            message["sender"],
            body,
            kind="answer",
            reply_to=message["id"],
            recipient_session=message.get("sender_session"),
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
    task_id: str | None = None,
    housekeeper_order: str | None = None,
) -> dict:
    task_id = task_id or "kiros-" + uuid.uuid4().hex
    arguments: dict[str, Any] = {"agent": agent, "prompt": prompt, "cwd": cwd, "timeout": timeout}
    if model:
        arguments["model"] = model
    if housekeeper_order is not None:
        arguments["housekeeper_order"] = housekeeper_order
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


TURN_GRACE = 60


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
    on_budget_pause=None,
    clock=time.monotonic,
    sleep=asyncio.sleep,
    model: str | None = None,
    tools: tuple[str, ...] = (),
    task_id: str | None = None,
    wait_for_approval: bool = True,
    housekeeper_order: str | None = None,
) -> dict:
    """One KirOS turn through KiraBridge; returns the final task (never resent)."""
    fixed_task_id = task_id
    arguments = turn_request(
        agent,
        prompt,
        cwd=cwd,
        timeout=timeout,
        model=model,
        tools=tools,
        task_id=task_id,
        housekeeper_order=housekeeper_order,
    )
    task_id = arguments["request"]["task_id"]
    duration = timeout + TURN_GRACE
    deadline = clock() + duration
    guard = asyncio.timeout(duration)
    paused = 0.0
    try:
        async with guard:
            async with connection(
                principal=principal, config_path=config_path, pool_factory=pool_factory
            ) as invoke:
                supports_pause = False
                if on_budget_pause is not None and invoke.expected_session is not None:
                    supports_pause = await invoke.budget_pause_supported(principal)
                else:
                    await invoke.verify_bound(principal, require_account=fixed_task_id is not None)
                if supports_pause:
                    arguments["request"]["arguments"]["pause_on_budget"] = True
                if clock() >= deadline:
                    raise KirosError("send.unconfirmed", task=task_id)
                task = await invoke("task_request", arguments)
                handled_pauses = set()
                if task.get("approval_required") and on_approval is not None:
                    on_approval(task.get("local_approval_url") or "")
                while not task.get("error") and task.get("state") not in TERMINAL_STATES:
                    if task.get("approval_required") and not wait_for_approval:
                        break
                    if clock() >= deadline:
                        raise KirosError("send.unconfirmed", task=task_id)
                    evidence = task.get("evidence")
                    if (
                        supports_pause
                        and task.get("id") == task_id
                        and isinstance(evidence, dict)
                        and evidence.get("event") == "tollgate_budget_paused"
                    ):
                        pause_id = evidence.get("pause_id")
                        if (
                            not isinstance(pause_id, str)
                            or re.fullmatch(r"[a-f0-9]{32}", pause_id) is None
                        ):
                            raise KirosError("send.unconfirmed", task=task_id)
                        if pause_id not in handled_pauses:
                            handled_pauses.add(pause_id)
                            started = clock()
                            on_budget_pause()
                            elapsed = max(0.0, clock() - started)
                            paused += elapsed
                            deadline += elapsed
                            guard.reschedule(guard.when() + elapsed)
                            resume = await invoke(
                                "task_resume_budget", {"task_id": task_id, "pause_id": pause_id}
                            )
                            if resume.get("resumed") is not True or resume.get("id") != task_id:
                                raise KirosError("send.unconfirmed", task=task_id)
                    await sleep(min(POLL_INTERVAL, max(0.0, deadline - clock())))
                    if clock() >= deadline:
                        raise KirosError("send.unconfirmed", task=task_id)
                    task = await invoke("task_get", {"task_id": task_id})
            if fixed_task_id is not None and task.get("id") not in (None, fixed_task_id):
                raise KirosError("send.unconfirmed", task=task_id)
    except TimeoutError:
        raise KirosError("send.unconfirmed", task=task_id) from None
    if paused:
        task = {**task, "budget_pause_seconds": paused}
    return {**task, "id": task.get("id") or task_id}


@dataclass(frozen=True)
class Model:
    id: str
    paid: bool
    tools: bool
    price_per_million: tuple[str, str] | None = None


def _model_price(row: dict) -> tuple[str, str] | None:
    prices = row.get("prices")
    if not isinstance(prices, list):
        return None
    scale = {"1M_tokens": 0, "1k_tokens": 3, "token": 6}
    amounts = {}
    for price in prices:
        if not isinstance(price, dict):
            return None
        component, amount = price.get("component"), price.get("amount")
        unit = price.get("unit")
        if (
            not isinstance(component, str)
            or component in amounts
            or price.get("currency") != "USD"
            or not isinstance(unit, str)
            or unit not in scale
            or price.get("status") not in ("official", "current", "ok")
            or not isinstance(amount, str)
            or not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,24})?", amount)
        ):
            return None
        with localcontext(prec=48):
            amounts[component] = Decimal(amount).scaleb(scale[unit]).normalize()
    nonzero = {component for component, amount in amounts.items() if amount}
    if not {"input", "output"} <= amounts.keys() or nonzero - {"input", "output"}:
        return None
    if bool(nonzero) != (row.get("paid") is True):
        return None
    return format(amounts["input"], "f"), format(amounts["output"], "f")


@dataclass(frozen=True)
class Engine:
    """An API profile granted by the KiraBridge agent inventory."""

    agent: str
    configured_model: str | None
    models: tuple[Model, ...]
    tool_operations: tuple[str, ...]
    kind: str = "openrouter_api"
    dispatch_error: str | None = None

    def model(self, model_id: str) -> Model | None:
        return next((m for m in self.models if m.id == model_id), None)


_AGENT_ID = re.compile(r"[a-z][a-z0-9_-]{0,40}")
_API_KINDS = frozenset({"openrouter_api", "groq_api"})


def legacy_route(path, engine):
    """RC101's unscoped macOS Keychain route can silently fall back to OpenCode."""
    if engine.kind != "openrouter_api":
        return False
    config = load_bridge_config(path)
    agent = getattr(config, "agents", {}).get(engine.agent)
    return (
        getattr(agent, "openrouter_credential_source", None) == "macos_keychain"
        and getattr(agent, "openrouter_credential_routes", None) is None
    )


async def engines(**options) -> tuple[Engine, ...]:
    """Read granted API aliases. KiraBridge retains endpoint and credential selection."""
    from kiros.catalog_probe import probe

    inventory = await call("agent_inventory", {}, **options)
    path = options.get("config_path")
    if not os.environ.get(SESSION_ENVIRONMENT):
        inventory = probe(inventory, path)
    granted = inventory_engines(inventory)
    diagnostic = {
        row.get("id")
        for row in inventory["agents"]
        if isinstance(row, dict) and row.get("diagnostic_only") is True
    }
    result = []
    for engine in granted:
        error = "worker.catalog" if engine.agent in diagnostic else None
        try:
            if legacy_route(path, engine):
                error = "worker.vault"
        except Exception:
            error = "coord.config"
        result.append(replace(engine, dispatch_error=error))
    return tuple(result)


def inventory_engines(result: dict) -> tuple[Engine, ...]:
    """Parse the same grants on a connection already authenticated by the worker."""
    if result.get("error"):
        raise _bridge_error(SimpleNamespace(code=result["error"].get("code")))
    candidates = []
    missing_models = False
    for item in result.get("agents") or []:
        if not isinstance(item, dict):
            continue
        agent, kind = item.get("id"), item.get("kind")
        if not (
            isinstance(agent, str)
            and _AGENT_ID.fullmatch(agent)
            and isinstance(kind, str)
            and kind in _API_KINDS
        ):
            continue
        handoff = item.get("visible_handoff")
        permission = handoff.get("permission") if isinstance(handoff, dict) else None
        if not isinstance(permission, dict) or permission.get("authorized") is not True:
            continue
        configured = item.get("configured_model")
        configured = configured if isinstance(configured, str) else None
        if kind == "groq_api":
            # The Groq inventory reports its configured model, with no list of choices.
            if configured:
                candidates.append(Engine(agent, configured, (), (), kind))
            continue
        rows = item.get("selectable_models")
        if not isinstance(rows, list):
            missing_models = True
            continue
        # RC101 may expose the unfiltered local allowlist after a catalogue timeout.
        # Legacy peers omit the catalog entirely. A reported failure is not a grant.
        if "model_catalog" in item:
            catalog = item["model_catalog"]
            sync = catalog.get("sync") if isinstance(catalog, dict) else None
            if (
                not isinstance(sync, dict)
                or catalog.get("status") != "available"
                or sync.get("synced") is not True
                or sync.get("stale_warning") is not False
                or catalog.get("selection_source") == "local_route_policy_fallback"
            ):
                rows = []
        models = tuple(
            Model(
                visible(row["id"])[:128],
                row.get("paid") is True,
                row.get("tools") is True,
                _model_price(row),
            )
            for row in rows
            if isinstance(row, dict) and isinstance(row.get("id"), str)
        )
        operations = tuple(
            op for op in item.get("tool_operations") or [] if isinstance(op, str) and op.isascii()
        )
        candidates.append(Engine(agent, configured, models, operations, kind))
    if not candidates:
        raise KirosError("engine.old" if missing_models else "engine.missing")
    return tuple(
        sorted(
            candidates, key=lambda e: (e.kind != "openrouter_api", e.agent != "openrouter", e.agent)
        )
    )


def default_engine(offered: tuple[Engine, ...]) -> Engine | None:
    return next((profile for profile in offered if profile.kind == "openrouter_api"), None)


async def engine(*, agent: str | None = None, **options) -> Engine:
    """Choose an exact authorized alias or the existing OpenRouter default."""
    offered = await engines(**options)
    if agent is None:
        selected = default_engine(offered)
    else:
        selected = next((profile for profile in offered if profile.agent == agent), None)
    if selected is None:
        raise KirosError("engine.missing" if agent is None else "repl.api_unknown")
    return selected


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
    team_id: str,
    recipient: str,
    body: str,
    *,
    kind: str = "note",
    reply_to: str | None = None,
    recipient_session: str | None = None,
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
            **({"recipient_session": recipient_session} if recipient_session is not None else {}),
        }
    }


async def send(team_id: str, recipient: str, body: str, **options) -> dict:
    kind = options.pop("kind", "note")
    reply_to = options.pop("reply_to", None)
    recipient_session = options.pop("recipient_session", None)
    arguments = send_arguments(
        team_id,
        recipient,
        body,
        kind=kind,
        reply_to=reply_to,
        recipient_session=recipient_session,
    )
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
        sender = item.get("sender_session") or item.get("from_session")
        recipient = item.get("recipient_session") or item.get("to_session")
        sender = sender or item.get("sender", item.get("from", "?"))
        recipient = recipient or item.get("recipient", item.get("to", "?"))
        lines.append(
            f"[{item.get('kind', '?')}] {visible(str(sender))} -> {visible(str(recipient))}: "
            f"{visible(body)}"
        )
    return lines


def _bridge_error(exc: Exception, *, default: str = "coord.config") -> KirosError:
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code.replace("_", "").isalnum():
        return KirosError("coord.failed_code", code=code)
    return KirosError(default)
