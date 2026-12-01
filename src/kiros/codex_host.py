"""KirOS as the host of one Codex session: one task id, one turn, one answer.

KirOS starts ``codex app-server`` itself (stdio JSON-RPC) and keeps a durable task
ledger. Every task is written, with its thread and the process generation, before
Codex sees it, so a second delivery of the same id never starts a second turn:

- running: the existing turn keeps running and its state is reported,
- completed: the stored, verified answer is returned (also after the process ended),
- unclear: the task stays ``unknown`` and starts no further turn.

The turn is followed through the app-server's own events (``turn/started``,
``item/completed``, ``turn/completed``). The lost answer of a ``turn/start`` is
reconciled by ``userMessage.clientId`` in the same thread and process generation;
exactly one match is required. The end of a turn is proved by KiraBridge's rule
(``kirabridge.kiros_api.codex_verified_answer``), not re-implemented here.

Limit (Codex 0.172 stdio profile): ``thread/turns/list`` and ``thread/read`` with
turns answer "list_turns is not supported yet" outside the managed daemon. A turn
whose process ended before its end was proved therefore stays ``unknown``; resuming
a lost turn across a Codex restart is not possible in this profile.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from kiros.errors import KirosError

TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
RPC_TIMEOUT = 30.0
PROCESS_END_TIMEOUT = 5.0
READER_DRAIN_TIMEOUT = 5.0
MAX_LINE = 8 * 1024 * 1024
TERMINAL_TURN_STATES = frozenset({"completed", "failed", "interrupted"})
UNCONFIRMED_START_REASONS = frozenset({"start_unconfirmed", "turn_id_missing"})

SCHEMA = """
CREATE TABLE IF NOT EXISTS codex_tasks (
 task_id TEXT PRIMARY KEY, session TEXT, thread_id TEXT NOT NULL, generation TEXT NOT NULL,
 body_sha256 TEXT NOT NULL, state TEXT NOT NULL, turn_id TEXT, answer TEXT, reason TEXT,
 evidence TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL, updated REAL NOT NULL
)
"""


def state_path(env=None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(base) / "kiros" / "codex-host.sqlite3"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Ledger:
    """Durable task records; the row exists before the turn is requested."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute(SCHEMA)
        os.chmod(path, 0o600)

    def get(self, task_id: str) -> dict | None:
        row = self.db.execute("SELECT * FROM codex_tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            return None
        record = dict(row)
        record["evidence"] = json.loads(record["evidence"])
        return record

    def claim(self, task_id, session, thread_id, generation, body) -> bool:
        """True if this call created the record (and may request the turn)."""
        now = time.time()
        try:
            self.db.execute(
                "INSERT INTO codex_tasks(task_id,session,thread_id,generation,body_sha256,state,"
                "created,updated) VALUES(?,?,?,?,?,'submitting',?,?)",
                (task_id, session, thread_id, generation, _sha(body), now, now),
            )
        except sqlite3.IntegrityError:
            return False
        return True

    def update(self, task_id: str, **values) -> dict:
        if "evidence" in values:
            values["evidence"] = json.dumps(values["evidence"], ensure_ascii=False)
        values["updated"] = time.time()
        columns = ",".join(f"{key}=?" for key in values)
        self.db.execute(
            f"UPDATE codex_tasks SET {columns} WHERE task_id=?", (*values.values(), task_id)
        )
        return self.get(task_id)

    def open_in(self, generation: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT task_id FROM codex_tasks WHERE generation=? "
            "AND state IN ('submitting','running')",
            (generation,),
        ).fetchall()
        return [self.get(row["task_id"]) for row in rows]

    def by_turn(self, generation: str, thread_id: str, turn_id: str) -> dict | None:
        row = self.db.execute(
            "SELECT task_id FROM codex_tasks WHERE generation=? AND thread_id=? AND turn_id=?",
            (generation, thread_id, turn_id),
        ).fetchone()
        return self.get(row["task_id"]) if row else None


class AppServer:
    """A Codex app-server child process held by KirOS, spoken to over stdio JSON-RPC."""

    def __init__(self, process: asyncio.subprocess.Process):
        self.process = process
        # One process generation: a restarted Codex never continues an earlier turn.
        self.generation = f"{process.pid}-{time.time_ns()}"
        self.counter = 0
        self.pending: dict[int, asyncio.Future] = {}
        self.listeners: list[Callable[[dict], None]] = []
        self.ended = asyncio.Event()
        self.reader = asyncio.create_task(self._read())

    @classmethod
    async def start(cls, executable: str, cwd: Path, *, extra_args=()) -> AppServer:
        environment = {
            key: os.environ[key]
            for key in ("HOME", "PATH", "CODEX_HOME", "LANG", "TMPDIR", "USER")
            if key in os.environ
        }
        process = await asyncio.create_subprocess_exec(
            executable,
            "app-server",
            *extra_args,
            cwd=str(cwd),
            env=environment,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=MAX_LINE,
        )
        server = cls(process)
        try:
            await server.call(
                "initialize",
                # turn/start's clientUserMessageId sits in the experimental API, as for KiraBridge.
                {
                    "clientInfo": {"name": "kiros", "version": "1"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            await server.notify("initialized", {})
        except BaseException:
            await server.close()
            raise
        return server

    @property
    def pid(self) -> int:
        return self.process.pid

    @property
    def running(self) -> bool:
        return self.process.returncode is None and not self.ended.is_set()

    async def _read(self):
        stream = self.process.stdout
        try:
            while True:
                line = await stream.readline()
                if not line:
                    break
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(message, dict):
                    continue
                if "method" in message:
                    # Events are recorded; server requests (approvals) are never answered.
                    if "id" not in message:
                        for listener in tuple(self.listeners):
                            listener(message)
                    continue
                future = self.pending.pop(message.get("id"), None)
                if future is not None and not future.done():
                    future.set_result(message)
        finally:
            self.ended.set()
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(KirosError("codex.host_ended"))
            self.pending.clear()
            for listener in tuple(self.listeners):
                listener({"method": "kiros/host_ended", "params": {}})

    async def _send(self, payload: dict):
        if not self.running:
            raise KirosError("codex.host_ended")
        self.process.stdin.write(json.dumps(payload).encode() + b"\n")
        await self.process.stdin.drain()

    async def _write(self, payload: dict):
        try:
            await self._send(payload)
        except OSError as error:
            # A failed write or drain may have delivered part of the request, and the
            # child is unusable: end the own child instead of leaving it behind.
            await self.close()
            raise KirosError("codex.host_ended") from error

    async def notify(self, method: str, params: dict):
        await self._write({"method": method, "params": params})

    async def call(self, method: str, params: dict, timeout: float | None = None) -> dict:
        timeout = RPC_TIMEOUT if timeout is None else timeout
        self.counter += 1
        identifier = self.counter
        future = asyncio.get_running_loop().create_future()
        self.pending[identifier] = future
        try:
            async with asyncio.timeout(timeout):
                await self._write({"id": identifier, "method": method, "params": params})
                response = await future
        finally:
            self.pending.pop(identifier, None)
            if future.done() and not future.cancelled():
                future.exception()
            else:
                future.cancel()
        if response.get("error") or not isinstance(response.get("result"), dict):
            error = response.get("error")
            detail = error.get("message") if isinstance(error, dict) else None
            raise KirosError(
                "codex.rpc_rejected",
                method=method,
                detail=str(detail)[:200] if isinstance(detail, str) else "-",
            )
        return response["result"]

    async def close(self) -> bool:
        """End the own child. True only if every event of it was read to the end.

        Both waits are bounded: a pipe that stays open (a helper of the child holds it)
        can block ``process.wait()`` and the reader. That case is reported as False.
        """
        drained = True
        if self.process.returncode is None:
            try:
                self.process.terminate()
            except ProcessLookupError:
                pass
            try:
                async with asyncio.timeout(PROCESS_END_TIMEOUT):
                    await self.process.wait()
            except TimeoutError:
                try:
                    self.process.kill()
                except ProcessLookupError:
                    pass
                try:
                    async with asyncio.timeout(PROCESS_END_TIMEOUT):
                        await self.process.wait()
                except TimeoutError:
                    drained = False
        try:
            async with asyncio.timeout(READER_DRAIN_TIMEOUT):
                await self.reader
        except (TimeoutError, asyncio.CancelledError):
            self.reader.cancel()
            drained = False
        if not drained:
            # Tear the own pipes down now: left open, the transport is only collected
            # after the event loop has closed.
            if self.process.stdin is not None:
                self.process.stdin.close()
            transport = getattr(self.process, "_transport", None)
            if transport is not None:
                transport.close()
        return drained


def _answer_rule() -> Callable[[dict, str], str]:
    """KiraBridge's proof of a finished turn (kirabridge.kiros_api.codex_verified_answer)."""
    from kirabridge import kiros_api

    rule = getattr(kiros_api, "codex_verified_answer", None)
    if rule is None:
        raise KirosError("codex.bridge_old")
    return rule


def _user_item(item: dict) -> dict:
    """Only what proves the user message: its client id and its content."""
    return {"type": "userMessage", "clientId": item.get("clientId"), "content": item.get("content")}


def _final_item(item: dict) -> dict:
    return {"type": "agentMessage", "phase": "final_answer", "text": item.get("text")}


class CodexHost:
    """One Codex thread in a KirOS-held app-server, with idempotent task submission."""

    def __init__(
        self,
        server: AppServer,
        ledger: Ledger,
        thread_id: str,
        *,
        session: str,
        verify: Callable[[dict, str], str] | None = None,
    ):
        if not isinstance(session, str) or not re.fullmatch(r"kiros#[1-9][0-9]{0,6}", session):
            raise KirosError("codex.session_invalid")
        self.server, self.ledger, self.thread_id = server, ledger, thread_id
        self.session = session
        self.verify = verify or _answer_rule()
        self.generation = server.generation
        self.bodies: dict[str, str] = {}
        self.changed = asyncio.Event()
        # Evidence of turns not yet bound to a task (a lost turn/start answer).
        self.loose: dict[str, dict] = {}
        server.listeners.append(self._event)

    @classmethod
    async def open(cls, server: AppServer, ledger: Ledger, cwd: Path, **options) -> CodexHost:
        try:
            started = await server.call(
                "thread/start",
                {"cwd": str(cwd), "approvalPolicy": "never", "sandbox": "read-only"},
            )
            thread = started.get("thread")
            thread_id = thread.get("id") if isinstance(thread, dict) else None
            if not isinstance(thread_id, str) or not thread_id:
                raise KirosError("codex.thread_missing")
            return cls(server, ledger, thread_id, **options)
        except BaseException:
            await server.close()
            raise

    # Events -------------------------------------------------------------------

    def _event(self, message: dict):
        method, params = message.get("method"), message.get("params") or {}
        if method == "kiros/host_ended":
            for record in self.ledger.open_in(self.generation):
                self.ledger.update(record["task_id"], state="unknown", reason="host_ended")
            self.changed.set()
            return
        if params.get("threadId") != self.thread_id:
            return
        if method == "turn/started":
            turn_id = (params.get("turn") or {}).get("id")
            if (
                isinstance(turn_id, str)
                and self.ledger.by_turn(self.generation, self.thread_id, turn_id) is None
            ):
                self.loose.setdefault(turn_id, {"items": []})
        elif method == "item/completed":
            item, turn_id = params.get("item") or {}, params.get("turnId")
            if not isinstance(turn_id, str):
                return
            if item.get("type") == "userMessage":
                self._record(turn_id, _user_item(item))
            elif item.get("type") == "agentMessage" and item.get("phase") == "final_answer":
                self._record(turn_id, _final_item(item))
        elif method == "turn/completed":
            turn = params.get("turn") or {}
            if isinstance(turn.get("id"), str):
                self._record(turn["id"], None, status=turn.get("status"))
        self.changed.set()

    def _record(self, turn_id: str, item: dict | None, *, status: str | None = None):
        record = self.ledger.by_turn(self.generation, self.thread_id, turn_id)
        if record is None and item and item["type"] == "userMessage":
            record = self._bind(turn_id, item)
            if record is not None:
                self._settle(record["task_id"])
                return
        if record is None:
            loose = self.loose.setdefault(turn_id, {"items": []})
            if item:
                loose["items"].append(item)
            if status:
                loose["status"] = status
            return
        evidence = record["evidence"]
        evidence.setdefault("items", [])
        if item and item["type"] == "userMessage" and item.get("clientId") != record["task_id"]:
            # Another task's input landed in this turn: neither task is proved any more.
            other = self.ledger.get(item.get("clientId") or "")
            if (
                other is not None
                and other["generation"] == self.generation
                and other["thread_id"] == self.thread_id
            ):
                self.ledger.update(
                    other["task_id"], state="unknown", reason="merged_into_turn", answer=None
                )
            evidence["items"].append(item)
            self.ledger.update(
                record["task_id"],
                state="unknown",
                reason="merged_into_turn",
                answer=None,
                evidence=evidence,
            )
            return
        if evidence.get("status") in TERMINAL_TURN_STATES and (
            item is not None or status != evidence["status"]
        ):
            # Evidence after the reported end contradicts it: the proof no longer holds.
            if item:
                evidence["items"].append(item)
            if status:
                evidence["conflicting_status"] = status
            self.ledger.update(
                record["task_id"],
                state="unknown",
                reason="turn_evidence_conflict",
                answer=None,
                evidence=evidence,
            )
            return
        if item:
            evidence["items"].append(item)
        if status:
            evidence["status"] = status
        self.ledger.update(record["task_id"], evidence=evidence)
        self._settle(record["task_id"])

    def _bind(self, turn_id: str, user: dict) -> dict | None:
        """A lost turn/start answer: bind by client id, in this thread and generation."""
        client_id = user.get("clientId")
        if not isinstance(client_id, str):
            return None
        record = self.ledger.get(client_id)
        if (
            record is None
            or record["session"] != self.session
            or record["thread_id"] != self.thread_id
            or record["generation"] != self.generation
            or record["turn_id"] is not None
            or record["state"] not in {"submitting", "unknown"}
            or (record["reason"] is not None and record["reason"] not in UNCONFIRMED_START_REASONS)
        ):
            return None
        loose = self.loose.pop(turn_id, {"items": []})
        evidence = {"items": [*loose["items"], user]}
        if "status" in loose:
            evidence["status"] = loose["status"]
        return self.ledger.update(
            client_id, turn_id=turn_id, state="running", reason=None, evidence=evidence
        )

    def _settle(self, task_id: str):
        record = self.ledger.get(task_id)
        evidence = record["evidence"]
        if record["state"] != "running" or evidence.get("status") not in TERMINAL_TURN_STATES:
            return
        body = self.bodies.get(task_id)
        users = [item for item in evidence["items"] if item["type"] == "userMessage"]
        if body is None or len(users) != 1 or users[0].get("clientId") != task_id:
            self.ledger.update(task_id, state="unknown", reason="turn_evidence_mismatch")
            return
        turn = {"id": record["turn_id"], "status": evidence["status"], "items": evidence["items"]}
        try:
            answer = self.verify(turn, body)
        except Exception:
            self.ledger.update(task_id, state="unknown", reason="turn_unverified")
            return
        self.ledger.update(task_id, state="completed", answer=answer, reason=None)

    # Tasks --------------------------------------------------------------------

    def _active(self) -> dict | None:
        """The task whose turn may still run in this thread (at most one at a time)."""
        row = self.ledger.db.execute(
            "SELECT task_id FROM codex_tasks WHERE generation=? AND thread_id=? AND ("
            "state IN ('submitting','running') OR (state='unknown' AND (reason IS NULL OR "
            "reason NOT IN ('turn_evidence_mismatch','turn_unverified','host_ended')))) "
            "LIMIT 1",
            (self.generation, self.thread_id),
        ).fetchone()
        return self.ledger.get(row["task_id"]) if row else None

    def _owned_record(self, task_id: str) -> dict:
        record = self.ledger.get(task_id)
        if record is None or record["session"] != self.session:
            raise KirosError("codex.task_unknown", task=task_id)
        if record["generation"] != self.generation and record["state"] in {"submitting", "running"}:
            return self.ledger.update(task_id, state="unknown", reason="host_ended")
        return record

    async def submit(self, task_id: str, body: str) -> dict:
        """Request one turn for this task id at most once; repeat calls report its state."""
        if not TASK_ID.fullmatch(task_id) or not body.strip():
            raise KirosError("codex.task_invalid")
        existing = self.ledger.get(task_id)
        active = self._active()
        if existing is None and not self.server.running:
            raise KirosError("codex.host_ended")
        if existing is None and active is not None:
            # Codex appends a turn/start sent during a running turn to that turn. One task,
            # one turn: refuse without a record, so a later delivery starts it cleanly.
            raise KirosError("codex.busy", task=active["task_id"])
        if not self.ledger.claim(task_id, self.session, self.thread_id, self.generation, body):
            record = self._owned_record(task_id)
            if record["body_sha256"] != _sha(body):
                raise KirosError("codex.task_conflict", task=task_id)
            return record
        self.bodies[task_id] = body
        try:
            started = await self.server.call(
                "turn/start",
                {
                    "threadId": self.thread_id,
                    "clientUserMessageId": task_id,
                    "input": [{"type": "text", "text": body, "text_elements": []}],
                },
            )
        except BaseException:
            # The turn may exist; only its own events may bind it (clientId).
            if self.ledger.get(task_id)["state"] == "submitting":
                self.ledger.update(task_id, state="unknown", reason="start_unconfirmed")
            raise
        turn = started.get("turn")
        return self.accept(task_id, turn.get("id") if isinstance(turn, dict) else None)

    def accept(self, task_id: str, turn_id) -> dict:
        """Bind the turn id from turn/start's answer (unless its events already did)."""
        record = self._owned_record(task_id)
        if record["thread_id"] != self.thread_id or record["generation"] != self.generation:
            raise KirosError("codex.task_unknown", task=task_id)
        if not isinstance(turn_id, str) or not turn_id:
            if record["state"] == "submitting":
                return self.ledger.update(task_id, state="unknown", reason="turn_id_missing")
            return record
        if record["turn_id"] not in {None, turn_id}:
            return self.ledger.update(task_id, state="unknown", reason="turn_conflict", answer=None)
        owner = self.ledger.by_turn(self.generation, self.thread_id, turn_id)
        if owner is not None and owner["task_id"] != task_id:
            self.ledger.update(owner["task_id"], state="unknown", reason="turn_shared", answer=None)
            return self.ledger.update(task_id, state="unknown", reason="turn_shared", answer=None)
        if record["turn_id"] is None:
            loose = self.loose.pop(turn_id, {"items": []})
            evidence = {"items": loose["items"]}
            if "status" in loose:
                evidence["status"] = loose["status"]
            self.ledger.update(
                task_id, state="running", turn_id=turn_id, reason=None, evidence=evidence
            )
        self._settle(task_id)
        return self.ledger.get(task_id)

    async def wait(self, task_id: str, timeout: float) -> dict:
        """Wait until this task's end is proved or its state becomes unknown."""
        deadline = time.monotonic() + timeout
        while True:
            record = self._owned_record(task_id)
            # An unconfirmed start of this process may still be bound by its own events.
            bindable = (
                record["state"] == "unknown"
                and record["reason"] in UNCONFIRMED_START_REASONS
                and record["generation"] == self.generation
                and self.server.running
            )
            if record["state"] not in {"running", "submitting"} and not bindable:
                return record
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return record
            self.changed.clear()
            try:
                async with asyncio.timeout(min(remaining, 1.0)):
                    await self.changed.wait()
            except TimeoutError:
                pass
