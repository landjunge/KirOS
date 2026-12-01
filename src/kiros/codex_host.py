"""KirOS as the host of one Codex session: one task id, one turn, one answer.

KirOS starts ``codex app-server`` itself (stdio JSON-RPC) and keeps a durable task
ledger. Every task id is written before Codex sees it, so a second delivery of the same
id never starts a second turn:

- running: the existing turn keeps running and its state is reported,
- completed: the stored answer is returned,
- unclear start: the original turn is looked up by ``userMessage.clientId``; if it
  still cannot be found, the task stops as ``unknown`` for clarification.

The end of a turn is proved by KiraBridge's own rule (exactly one user message with
exactly this text and exactly one final answer); KirOS does not re-implement it.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sqlite3
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from kiros.errors import KirosError

TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
RPC_TIMEOUT = 30.0
POLL_INTERVAL = 1.0
MAX_LINE = 8 * 1024 * 1024
TERMINAL = frozenset({"completed", "unknown", "failed"})

SCHEMA = """
CREATE TABLE IF NOT EXISTS codex_tasks (
 task_id TEXT PRIMARY KEY, session TEXT, thread_id TEXT NOT NULL, body_sha256 TEXT NOT NULL,
 state TEXT NOT NULL, turn_id TEXT, answer TEXT, reason TEXT,
 created REAL NOT NULL, updated REAL NOT NULL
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
        return dict(row) if row else None

    def claim(self, task_id: str, session: str | None, thread_id: str, body: str) -> bool:
        """True if this call created the record (and may request the turn)."""
        now = time.time()
        try:
            self.db.execute(
                "INSERT INTO codex_tasks(task_id,session,thread_id,body_sha256,state,created,"
                "updated) VALUES(?,?,?,?,'submitting',?,?)",
                (task_id, session, thread_id, _sha(body), now, now),
            )
        except sqlite3.IntegrityError:
            return False
        return True

    def update(self, task_id: str, **values) -> dict:
        values["updated"] = time.time()
        columns = ",".join(f"{key}=?" for key in values)
        self.db.execute(
            f"UPDATE codex_tasks SET {columns} WHERE task_id=?", (*values.values(), task_id)
        )
        return self.get(task_id)


class AppServer:
    """A Codex app-server child process held by KirOS, spoken to over stdio JSON-RPC."""

    def __init__(self, process: asyncio.subprocess.Process):
        self.process = process
        self.counter = 0
        self.pending: dict[int, asyncio.Future] = {}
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
        await server.call(
            "initialize",
            {"clientInfo": {"name": "kiros", "version": "1"}, "capabilities": {}},
        )
        await server.notify("initialized", {})
        return server

    @property
    def pid(self) -> int:
        return self.process.pid

    @property
    def running(self) -> bool:
        return self.process.returncode is None and not self.reader.done()

    async def _read(self):
        stream = self.process.stdout
        while True:
            line = await stream.readline()
            if not line:
                break
            try:
                message = json.loads(line)
            except ValueError:
                continue
            # Notifications and server requests (e.g. approvals) are never answered here.
            if not isinstance(message, dict) or "method" in message:
                continue
            future = self.pending.pop(message.get("id"), None)
            if future is not None and not future.done():
                future.set_result(message)
        for future in self.pending.values():
            if not future.done():
                future.set_exception(KirosError("codex.host_ended"))
        self.pending.clear()

    async def _send(self, payload: dict):
        if not self.running:
            raise KirosError("codex.host_ended")
        self.process.stdin.write(json.dumps(payload).encode() + b"\n")
        await self.process.stdin.drain()

    async def notify(self, method: str, params: dict):
        await self._send({"method": method, "params": params})

    async def call(self, method: str, params: dict, timeout: float = RPC_TIMEOUT) -> dict:
        self.counter += 1
        identifier = self.counter
        future = asyncio.get_running_loop().create_future()
        self.pending[identifier] = future
        await self._send({"id": identifier, "method": method, "params": params})
        try:
            async with asyncio.timeout(timeout):
                response = await future
        finally:
            self.pending.pop(identifier, None)
        if response.get("error") or not isinstance(response.get("result"), dict):
            raise KirosError("codex.rpc_rejected", method=method)
        return response["result"]

    async def close(self):
        if self.process.returncode is None:
            self.process.terminate()
            try:
                async with asyncio.timeout(5):
                    await self.process.wait()
            except TimeoutError:
                self.process.kill()
                await self.process.wait()
        self.reader.cancel()


def _answer_rule() -> Callable[[dict, str], str]:
    """KiraBridge's proof of a finished turn (kirabridge.kiros_api.codex_verified_answer)."""
    from kirabridge import kiros_api

    rule = getattr(kiros_api, "codex_verified_answer", None)
    if rule is None:
        raise KirosError("codex.bridge_old")
    return rule


class CodexHost:
    """One Codex thread in a KirOS-held app-server, with idempotent task submission."""

    def __init__(
        self,
        server: AppServer,
        ledger: Ledger,
        thread_id: str,
        *,
        session: str | None = None,
        verify: Callable[[dict, str], str] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.server, self.ledger, self.thread_id = server, ledger, thread_id
        self.session = session
        self.verify = verify or _answer_rule()
        self.sleep = sleep

    @classmethod
    async def open(cls, server: AppServer, ledger: Ledger, cwd: Path, **options) -> CodexHost:
        started = await server.call(
            "thread/start",
            {"cwd": str(cwd), "approvalPolicy": "never", "sandbox": "read-only"},
        )
        thread_id = (started.get("thread") or {}).get("id")
        if not isinstance(thread_id, str) or not thread_id:
            raise KirosError("codex.thread_missing")
        return cls(server, ledger, thread_id, **options)

    @classmethod
    async def attach(
        cls, server: AppServer, ledger: Ledger, thread_id: str, **options
    ) -> CodexHost:
        """Continue the same thread after a restart of the app-server (Codex keeps history)."""
        resumed = await server.call("thread/resume", {"threadId": thread_id})
        if (resumed.get("thread") or {}).get("id") != thread_id:
            raise KirosError("codex.thread_missing")
        return cls(server, ledger, thread_id, **options)

    async def submit(self, task_id: str, body: str) -> dict:
        """Request one turn for this task id at most once; repeat calls report its state."""
        if not TASK_ID.fullmatch(task_id) or not body.strip():
            raise KirosError("codex.task_invalid")
        if not self.ledger.claim(task_id, self.session, self.thread_id, body):
            record = self.ledger.get(task_id)
            if record["body_sha256"] != _sha(body):
                raise KirosError("codex.task_conflict", task=task_id)
            if record["state"] in {"submitting", "unknown"} and not record["turn_id"]:
                return await self.reconcile(task_id, body)
            return record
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
            # The turn may or may not exist now; only reconciliation may decide.
            self.ledger.update(task_id, state="unknown", reason="start_unconfirmed")
            raise
        turn_id = (started.get("turn") or {}).get("id")
        if not isinstance(turn_id, str) or not turn_id:
            return self.ledger.update(task_id, state="unknown", reason="turn_id_missing")
        return self.ledger.update(task_id, state="running", turn_id=turn_id)

    async def _turns(self) -> list[dict]:
        listed = await self.server.call(
            "thread/turns/list",
            {"threadId": self.thread_id, "limit": 20, "sortDirection": "desc", "itemsView": "full"},
        )
        rows = listed.get("data")
        return rows if isinstance(rows, list) else []

    async def reconcile(self, task_id: str, body: str) -> dict:
        """Find the original turn by its client id; never start another one."""
        matches = [
            turn
            for turn in await self._turns()
            if any(
                isinstance(item, dict)
                and item.get("type") == "userMessage"
                and item.get("clientId") == task_id
                for item in turn.get("items") or []
            )
        ]
        if len(matches) != 1:
            reason = "original_turn_not_found" if not matches else "original_turn_ambiguous"
            return self.ledger.update(task_id, state="unknown", reason=reason)
        record = self.ledger.update(task_id, state="running", turn_id=matches[0].get("id"))
        return self._finish(record, matches[0], body)

    def _finish(self, record: dict, turn: dict, body: str) -> dict:
        if turn.get("status") == "inProgress":
            return record
        try:
            answer = self.verify(turn, body)
        except Exception:
            return self.ledger.update(record["task_id"], state="unknown", reason="turn_unverified")
        return self.ledger.update(record["task_id"], state="completed", answer=answer)

    async def wait(self, task_id: str, body: str, timeout: float) -> dict:
        """Observe exactly this task's turn until its end is proved, or the time runs out."""
        record = self.ledger.get(task_id)
        if record is None:
            raise KirosError("codex.task_unknown", task=task_id)
        deadline = time.monotonic() + timeout
        while record["state"] == "running":
            turns = await self._turns()
            turn = next((row for row in turns if row.get("id") == record["turn_id"]), None)
            if turn is not None:
                record = self._finish(record, turn, body)
                if record["state"] != "running":
                    break
            if time.monotonic() >= deadline:
                break
            await self.sleep(POLL_INTERVAL)
        return record
