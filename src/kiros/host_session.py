"""The KirOS session host: owned CLI processes in owned PTYs, with a stable identity.

A hosted session is one child process in one pseudo-terminal that KirOS owns. Its
identity (``<cli>#<n>``), process id and generation live here, not in the saved
layout. Switching a team, changing the layout, maximizing, detaching a terminal to
its own window or re-attaching it never restarts the child: the same pid and
generation keep running. Only an explicit stop (or the child exiting) ends it.

Two layers share :class:`HostSession`:

- :class:`SessionHost` keeps sessions in one process (the native surface, tests).
- a detached supervisor (``kiros host session start``) keeps one session alive
  across CLI invocations and serves read/write/resize/status/stop over a local
  socket, so a terminal can be detached and re-attached without a second start.

External Mac terminals are not touched; KirOS hosts only its own CLI processes.
"""

from __future__ import annotations

import asyncio
import errno
import fcntl
import json
import os
import pty
import select
import signal
import stat
import struct
import sys
import termios
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from threading import Lock
from uuid import UUID

from kiros import host_origin
from kiros.errors import KirosError

READ_CHUNK = 65536
END_TIMEOUT = 5.0
SESSION_SOCKET_TIMEOUT = 10.0


def state_dir(env=None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(base) / "kiros"


def registry_path(env=None) -> Path:
    return state_dir(env) / "sessions.json"


def runtime_dir(env=None) -> Path:
    """Short-lived IPC sockets live apart from durable state.

    macOS caps AF_UNIX paths at 104 bytes, so the socket directory must stay
    short even when the state directory is a long temporary path.
    """
    env = os.environ if env is None else env
    if env.get("KIROS_RUNTIME_DIR"):
        return Path(env["KIROS_RUNTIME_DIR"])
    if env.get("XDG_RUNTIME_DIR"):
        return Path(env["XDG_RUNTIME_DIR"]) / "kiros"
    return state_dir(env) / "sessions"


def socket_path(session_id: str, env=None) -> Path:
    return runtime_dir(env) / f"{session_id.replace('#', '-')}.sock"


def log_path(session_id: str, env=None) -> Path:
    return state_dir(env) / "sessions" / f"{session_id.replace('#', '-')}.log"


def err_log_path(session_id: str, env=None) -> Path:
    return state_dir(env) / "sessions" / f"{session_id.replace('#', '-')}.err.log"


@contextmanager
def _registry_lock(env=None):
    directory = state_dir(env)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = directory / ".sessions.lock"
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def read_registry(env=None, *, private: bool = False) -> list[dict]:
    path = registry_path(env)
    try:
        if private:
            maximum = 2 * 1024 * 1024
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as handle:
                before = os.fstat(handle.fileno())
                if (
                    not stat.S_ISREG(before.st_mode)
                    or before.st_uid != os.getuid()
                    or before.st_mode & 0o077
                    or before.st_size > maximum
                ):
                    raise KirosError("host.registry_unreadable")
                raw = handle.read(maximum + 1)
                after = os.fstat(handle.fileno())
                if len(raw) != before.st_size or before.st_mtime_ns != after.st_mtime_ns:
                    raise KirosError("host.registry_unreadable")
            data = json.loads(raw)
        else:
            data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        raise KirosError("host.registry_unreadable") from None
    if not isinstance(data, list):
        raise KirosError("host.registry_unreadable")
    seen = set()
    for row in data:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            raise KirosError("host.registry_unreadable")
        key = row["id"].replace("#", "-").casefold()
        if key in seen:
            raise KirosError("host.registry_unreadable")
        seen.add(key)
    return data


def _save_registry_data(path, data):
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".sessions-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)
    finally:
        Path(temporary).unlink(missing_ok=True)


def write_registry(records: list[dict], env=None) -> None:
    _save_registry_data(registry_path(env), records)


def next_session_id(records: list[dict], team_id: str, cli: str, env=None) -> str:
    """Reserve a number under the caller's registry lock, across all teams.

    The counter outlives removal of a session. A failed launch can skip a
    number, but cannot leave a subsequent launch using the old socket or log.
    """
    path = state_dir(env) / ".session-sequence.json"
    try:
        counters = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        counters = {}
    except (OSError, ValueError):
        raise KirosError("host.registry_unreadable") from None
    if not isinstance(counters, dict) or any(
        type(n) is not int or n < 0 for n in counters.values()
    ):
        raise KirosError("host.registry_unreadable")
    key = cli.replace("#", "-").casefold()
    highest = counters.get(key, 0)
    for record in records:
        prefix, _, suffix = record["id"].replace("#", "-").casefold().rpartition("-")
        if prefix == key and suffix.isascii() and suffix.isdecimal():
            highest = max(highest, int(suffix))
    counters[key] = highest + 1
    _save_registry_data(path, counters)
    return f"{cli}#{highest + 1}"


def _same_process(row, session):
    return session.generation and all(
        row.get(key) == getattr(session, key)
        for key in ("id", "team_id", "member_id", "owner", "generation", "cli", "pid")
    )


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


OWNERS = ("python", "swift")


def same_workspace_id(left: object, right: object) -> bool:
    """The native surface spells UUIDs differently. Keep other IDs exact."""
    if not isinstance(left, str) or not isinstance(right, str) or not left or not right:
        return False
    if left == right:
        return True
    try:
        return UUID(left) == UUID(right)
    except ValueError:
        return False


# Gateway registration runs inside asyncio.run and shares this context, even
# when prepare fails before it can return the issued session ID.
launch_attempt = ContextVar("launch_attempt", default=None)


_RESERVATION_KEYS = (
    "reservation_id",
    "team_id",
    "member_id",
    "cli",
    "bridge_session",
    "origin",
    "started",
)


def transition_reservation(expected: dict, state: str, target: str) -> bool:
    """Fence cancellation against late supervisors and replacement owners."""
    if (
        (state, target)
        not in {("starting", "launching"), ("starting", "unconfirmed"), ("unconfirmed", "ended")}
        or not expected.get("reservation_id")
        or expected.get("owner") != "python"
    ):
        return False
    with _registry_lock():
        rows = read_registry()
        for row in rows:
            if row.get("id") != expected["id"]:
                continue
            if (
                row.get("owner") != "python"
                or row.get("state") != state
                or row.get("pid") is not None
                or row.get("generation") is not None
                or any(row.get(k) != expected.get(k) for k in _RESERVATION_KEYS)
            ):
                return False
            row["state"] = target
            if target == "ended":
                row["ended"] = time.time()
            write_registry(rows)
            return True
    return False


def register_external(record: dict, env=None, *, exclusive: bool = False) -> dict:
    """Record a session owned by another holder (the native surface) under its
    canonical identity. One record per id; a repeat call refreshes it in place.
    The owner keeps the PTY; this registry only shares the identity.
    An exclusive registration returns the member's existing live or starting record."""
    if record.get("owner") not in OWNERS:
        raise KirosError("host.owner")
    if not isinstance(record.get("id"), str) or not record["id"]:
        raise KirosError("host.session_invalid")
    entry = {
        "id": record["id"],
        "cli": record.get("cli"),
        "team_id": record.get("team_id"),
        "member_id": record.get("member_id"),
        "owner": record["owner"],
        "bridge_session": (
            None
            if record.get("state") == "unconfirmed"
            else record.get("bridge_session") or record["id"]
        ),
        "pid": record.get("pid"),
        "generation": record.get("generation"),
        "state": record.get("state", "running"),
        "detached": record.get("detached", False),
        "started": record.get("started") or time.time(),
        "ended": record.get("ended"),
        "returncode": record.get("returncode"),
        "command": record.get("command", []),
    }
    attempt = launch_attempt.get()
    ours = (
        attempt is not None
        and entry["owner"] == "python"
        and entry["pid"] is None
        and entry["generation"] is None
        and entry["state"] in {"running", "starting"}
        and entry["bridge_session"] == entry["id"]
        and entry["cli"] == attempt["cli"]
        and same_workspace_id(entry["team_id"], attempt["team_id"])
        and same_workspace_id(entry["member_id"], attempt["member_id"])
    )
    if ours:
        exclusive = True
        entry.update(state="starting", reservation_id=attempt["reservation_id"])
        if "origin" in attempt:
            entry["origin"] = attempt["origin"].copy()
    elif (
        entry["pid"] is None
        and entry["state"] == "running"
        and (entry["owner"] == "python" or (exclusive and record.get("bridge_session")))
    ):
        # An issuance claim precedes the native launch. Only the owner can
        # later publish a running session through an explicit registration.
        entry["state"] = "starting"
    elif entry["owner"] == "swift" and entry["state"] == "running":
        # Old pidless rows cannot distinguish an issuance from a native report.
        entry["owner_confirmed"] = True
    with _registry_lock(env):
        records = read_registry(env)
        for saved in records:
            if saved["id"].replace("#", "-").casefold() != entry["id"].replace("#", "-").casefold():
                continue
            if (
                saved["id"] != entry["id"]
                or saved.get("owner") != entry["owner"]
                or not same_workspace_id(saved.get("team_id"), entry["team_id"])
                or not same_workspace_id(saved.get("member_id"), entry["member_id"])
                or saved.get("cli") != entry["cli"]
                or (saved.get("generation") and saved["generation"] != entry.get("generation"))
            ):
                raise KirosError("host.session_invalid")
        if exclusive:
            team, member = entry["team_id"], entry["member_id"]
            if not isinstance(team, str) or not team or not isinstance(member, str) or not member:
                raise KirosError("host.session_invalid")
            existing = find_active(records, team, member)
            if existing is not None:
                return existing
        index = next((i for i, row in enumerate(records) if row.get("id") == entry["id"]), None)
        existing = records[index] if index is not None else None
        if existing is not None:
            if existing.get("reservation_id") and existing.get("state") != "ended":
                raise KirosError("host.session_conflict")
            if exclusive and not (
                same_workspace_id(existing.get("team_id"), entry["team_id"])
                and same_workspace_id(existing.get("member_id"), entry["member_id"])
            ):
                raise KirosError("host.session_invalid")
        if existing and existing.get("state") != "ended":
            # Never reconstruct a legacy launch from a later registration.
            entry.pop("origin", None)
            if isinstance(existing.get("origin"), dict):
                origin = existing["origin"].copy()
                generation = existing.get("generation") or entry.get("generation")
                if generation:
                    origin.setdefault("generation", generation)
                entry["origin"] = origin
        elif "origin" not in entry and entry["state"] in ("starting", "running"):
            entry["origin"] = host_origin.workspace_snapshot(
                entry["team_id"], entry["member_id"], entry["cli"], env
            )
            if entry["generation"]:
                entry["origin"]["generation"] = entry["generation"]
        if index is None:
            records.append(entry)
        else:
            records[index] = entry
        write_registry(records, env)
        if ours:
            attempt["record"] = entry.copy()
    return entry


def claim_external(record: dict, env=None) -> dict:
    """Reserve one team member, returning the reservation or its incumbent."""
    return register_external(record, env, exclusive=True)


def unregister(session_id: str, env=None) -> bool:
    """Drop a session record (the owner released it). True if a record was removed."""
    with _registry_lock(env):
        records = read_registry(env)
        remaining = [record for record in records if record.get("id") != session_id]
        if len(remaining) == len(records):
            return False
        write_registry(remaining, env)
    return True


def find_active(records: list[dict], team_id: str, member_id: str) -> dict | None:
    """The live or starting session for one member, whichever holder owns it."""
    for record in records:
        if not same_workspace_id(record.get("team_id"), team_id) or not same_workspace_id(
            record.get("member_id"), member_id
        ):
            continue
        if record.get("state") == "ended":
            continue
        if record.get("state") != "running":
            return record
        pid = record.get("pid")
        if record.get("owner") == "python" and isinstance(pid, int) and pid > 0:
            if not pid_alive(pid):
                continue
        return record
    return None


class HostSession:
    """One owned child in one owned PTY. Identity and process stay together."""

    def __init__(
        self,
        *,
        session_id,
        cli,
        team_id,
        member_id,
        pid,
        master_fd,
        generation,
        command,
        owner="python",
        bridge_session=None,
        cwd=None,
    ):
        self.id = session_id
        self.cli = cli
        self.team_id = team_id
        self.member_id = member_id
        self.pid = pid
        self.master_fd = master_fd
        self.generation = generation
        self.command = command
        self.cwd = cwd
        self.owner = owner
        self.owner_confirmed = False
        self.origin = None
        self.bridge_session = bridge_session
        self.started = time.time()
        self.ended: float | None = None
        self.returncode: int | None = None
        self.detached = False
        self._buffer = bytearray()
        self._write_lock = Lock()
        self._input_uncertain = False

    @classmethod
    def start(
        cls,
        command,
        *,
        session_id,
        cli,
        team_id,
        member_id,
        cwd,
        env=None,
        owner="python",
        bridge_session=None,
        origin=None,
    ) -> HostSession:
        if not command:
            raise KirosError("host.command")
        environment = dict(os.environ if env is None else env)
        cwd = os.path.realpath(cwd)
        pid, master_fd = pty.fork()
        if pid == 0:  # child: own session, controlling tty, then exec the CLI
            try:
                os.chdir(cwd)
                os.execvpe(command[0], command, environment)
            except BaseException:
                os._exit(127)
        generation = f"{pid}-{time.time_ns()}"
        os.set_blocking(master_fd, False)
        session = cls(
            session_id=session_id,
            cli=cli,
            team_id=team_id,
            member_id=member_id,
            pid=pid,
            master_fd=master_fd,
            generation=generation,
            command=list(command),
            owner=owner,
            bridge_session=bridge_session,
            cwd=cwd,
        )

        if origin is not None:
            session.origin = {**origin, "generation": generation}
        return session

    @property
    def running(self) -> bool:
        return self.ended is None

    def poll(self) -> bool:
        """Reap the child if it exited; True while it still runs."""
        if self.ended is not None:
            return False
        try:
            done, status = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            # The child has been reaped elsewhere. Its status is unknown.
            self.returncode = None
            self.ended = time.time()
            return False
        if done == self.pid:
            self.returncode = os.waitstatus_to_exitcode(status)
            self.ended = time.time()
            return False
        return True

    def write(self, data: bytes) -> None:
        with self._write_lock:
            if not self.running:
                raise KirosError("host.session_ended", session=self.id)
            if self._input_uncertain:
                raise KirosError("host.input_uncertain", session=self.id, confirmed=0)
            remaining = memoryview(data)
            # If interrupted even between syscalls, never append to an unknown draft.
            self._input_uncertain = True
            try:
                while remaining:
                    count = os.write(self.master_fd, remaining)
                    if not 0 < count <= len(remaining):
                        raise OSError("invalid PTY write count")
                    remaining = remaining[count:]
            except OSError as error:
                if error.errno == errno.EIO:
                    self.poll()
                raise KirosError(
                    "host.input_uncertain", session=self.id, confirmed=len(data) - len(remaining)
                ) from None
            self._input_uncertain = False

    def read(self, timeout: float = 0.2) -> bytes:
        """Available output (non-blocking); an ended pipe yields what is left."""
        if self.master_fd is None:
            return bytes(self._buffer)
        ready, _, _ = select.select([self.master_fd], [], [], timeout)
        if not ready:
            return b""
        try:
            chunk = os.read(self.master_fd, READ_CHUNK)
        except OSError as error:
            if error.errno == errno.EIO:
                self.poll()
                return b""
            raise
        if not chunk:
            self.poll()
        return chunk

    def resize(self, rows: int, cols: int) -> None:
        if rows <= 0 or cols <= 0:
            raise KirosError("host.size")
        packed = struct.pack("HHHH", rows, cols, 0, 0)
        fcntl.ioctl(self.master_fd, termios.TIOCSWINSZ, packed)

    def detach(self) -> None:
        self.detached = True

    def attach(self) -> None:
        self.detached = False

    def terminate(self) -> None:
        if self.ended is not None:
            self._close()
            return
        try:
            os.killpg(os.getpgid(self.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            try:
                os.kill(self.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + END_TIMEOUT
        while time.monotonic() < deadline and self.poll():
            time.sleep(0.05)
        if self.ended is None:
            try:
                os.killpg(os.getpgid(self.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            deadline = time.monotonic() + END_TIMEOUT
            while self.poll() and time.monotonic() < deadline:
                time.sleep(0.05)
        self._close()

    def _close(self) -> None:
        if self.master_fd is not None:
            try:
                os.close(self.master_fd)
            except OSError:
                pass
            self.master_fd = None
        if self.ended is None:
            self.ended = time.time()

    def record(self) -> dict:
        return {
            "id": self.id,
            "cli": self.cli,
            "team_id": self.team_id,
            "member_id": self.member_id,
            "owner": self.owner,
            **({"owner_confirmed": True} if self.owner_confirmed and self.running else {}),
            "bridge_session": self.bridge_session,
            **({"origin": self.origin.copy()} if self.origin is not None else {}),
            "pid": self.pid,
            "generation": self.generation,
            "state": "running" if self.running else "ended",
            "detached": self.detached,
            "started": self.started,
            "ended": self.ended,
            "returncode": self.returncode,
            "command": self.command,
            **({"cwd": self.cwd} if self.cwd is not None else {}),
        }


class SessionHost:
    """In-process registry. Layout and team changes never touch these sessions."""

    def __init__(self, env=None):
        self.env = env
        self.sessions: dict[str, HostSession] = {}

    def start(
        self,
        command,
        *,
        cli,
        team_id,
        member_id,
        cwd,
        env=None,
        owner="python",
        bridge_session=None,
    ) -> HostSession:
        with _registry_lock(self.env):
            records = read_registry(self.env)
            session_id = next_session_id(records, team_id, cli, self.env)
            session = HostSession.start(
                command,
                session_id=session_id,
                cli=cli,
                team_id=team_id,
                member_id=member_id,
                cwd=cwd,
                env=env,
                owner=owner,
                bridge_session=bridge_session,
                origin=host_origin.workspace_snapshot(team_id, member_id, cli, self.env),
            )
            try:
                records.append(session.record())
                write_registry(records, self.env)
            except BaseException:
                session.terminate()
                raise
        self.sessions[session_id] = session
        return session

    def get(self, session_id: str) -> HostSession:
        session = self.sessions.get(session_id)
        if session is None:
            raise KirosError("host.session_unknown", session=session_id)
        with _registry_lock(self.env):
            if not any(
                row.get("state") == "running" and _same_process(row, session)
                for row in read_registry(self.env)
            ):
                raise KirosError("host.session_conflict")
        return session

    def detach(self, session_id: str) -> HostSession:
        session = self.get(session_id)
        session.detach()
        self._persist(session)
        return session

    def attach(self, session_id: str) -> HostSession:
        session = self.get(session_id)
        session.attach()
        self._persist(session)
        return session

    def stop(self, session_id: str) -> HostSession:
        session = self.get(session_id)
        session.terminate()
        self._persist(session)
        return session

    def _persist(self, session: HostSession) -> None:
        with _registry_lock(self.env):
            records = read_registry(self.env)
            for index, record in enumerate(records):
                if _same_process(record, session):
                    records[index] = session.record()
                    break
            write_registry(records, self.env)

    def close(self) -> None:
        for session in list(self.sessions.values()):
            session.terminate()
            self._persist(session)
        self.sessions.clear()


def reconcile(env=None) -> list[dict]:
    """Mark owned processes that are gone as ended; return the current registry.

    A record without a positive pid (a native-surface session, or one whose
    supervisor has not reported its pid yet) is left alone: its lifecycle is
    managed by its owner, not by this probe.
    """
    with _registry_lock(env):
        records = read_registry(env)
        changed = False
        for record in records:
            pid = record.get("pid")
            if record.get("state") != "running" or not isinstance(pid, int) or pid <= 0:
                continue
            if not pid_alive(pid):
                record["state"] = "ended"
                record["ended"] = record.get("ended") or time.time()
                changed = True
        if changed:
            write_registry(records, env)
    return records


# --- Detached supervisor: one session alive across CLI invocations -------------


async def _supervise(session: HostSession, sock_path: Path, log_handle) -> None:
    loop = asyncio.get_running_loop()
    finished = asyncio.Event()

    def pump() -> None:
        try:
            chunk = os.read(session.master_fd, READ_CHUNK)
        except BlockingIOError:
            return
        except OSError as error:
            if error.errno == errno.EIO:
                chunk = b""
            else:
                raise
        if chunk:
            log_handle.write(chunk)
        if not chunk:
            session.poll()
            if not session.running:
                loop.remove_reader(session.master_fd)
                finished.set()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        # A command connection receives only its own JSON reply. Terminal output
        # goes to the log (read action), never interleaved into a reply stream.
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                try:
                    request = json.loads(line)
                except ValueError:
                    request = {}
                try:
                    response = _serve_request(session, request, Path(log_handle.name))
                except Exception:
                    response = {"error": "serve_exception"}
                writer.write(json.dumps(response, ensure_ascii=False).encode() + b"\n")
                await writer.drain()
                if request.get("action") == "stop":
                    break
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            writer.close()

    loop.add_reader(session.master_fd, pump)
    sock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    sock_path.unlink(missing_ok=True)
    server = await asyncio.start_unix_server(handle, path=str(sock_path))
    os.chmod(sock_path, 0o600)

    async def watch() -> None:
        while session.running:
            await asyncio.sleep(0.2)
            session.poll()
        finished.set()

    watcher = asyncio.create_task(watch())
    try:
        await finished.wait()
    finally:
        watcher.cancel()
        try:
            loop.remove_reader(session.master_fd)
        except (KeyError, ValueError):
            pass
        server.close()
        await server.wait_closed()
        log_handle.close()
        session._close()
        sock_path.unlink(missing_ok=True)
        _mark_ended(session)


def _log_tail(log: Path, tail: int) -> bytes:
    if tail <= 0:
        return b""
    with log.open("rb", buffering=0) as stream:
        end = stream.seek(0, os.SEEK_END)
        count = min(tail, end)
        stream.seek(end - count)
        data = stream.read(count)
        if len(data) != count:
            raise OSError("incomplete terminal log read")
        return data


def _serve_request(session: HostSession, request: dict, log: Path) -> dict:
    # Re-check the active binding before a supervisor accepts any operation.
    with _registry_lock():
        rows = read_registry()
        if not any(row.get("state") == "running" and _same_process(row, session) for row in rows):
            return {"error": "host.session_conflict"}
        # A distinct verb also fails closed on pre-worker supervisors.
        if request.get("action") == "stop_direct":
            expected = request.get("expected")
            current = session.record()
            if (
                not (current.get("origin") or {}).get("work_id")
                or not isinstance(expected, dict)
                or any(
                    expected.get(key) != current.get(key)
                    for key in (
                        "id",
                        "generation",
                        "pid",
                        "origin",
                        "team_id",
                        "member_id",
                        "command",
                        "cwd",
                        "owner",
                        "bridge_session",
                        "cli",
                    )
                )
                or not any(all(row.get(k) == v for k, v in expected.items()) for row in rows)
            ):
                return {"error": "host.session_conflict"}
            session.terminate()
            return session.record()
        # Keep the verified generation reserved through the nonblocking write.
        if request.get("action") == "write":
            text = request.get("text", "")
            try:
                session.write(text.encode("utf-8"))
            except KirosError as error:
                return {
                    "id": session.id,
                    "error": error.key,
                    "confirmed_bytes": error.kw.get("confirmed", 0),
                }
            return {"id": session.id, "written": len(text)}
    action = request.get("action")
    if action == "status":
        session.poll()
        return session.record()
    if action == "read":
        try:
            tail = int(request.get("tail", 4096))
        except (ValueError, TypeError, OverflowError):
            return {"id": session.id, "error": "host.invalid_tail"}
        try:
            data = _log_tail(log, tail)
        except OSError:
            return {"id": session.id, "error": "host.log_read_failed"}
        return {"id": session.id, "output": data.decode("utf-8", "replace")}
    if action == "resize":
        session.resize(int(request.get("rows", 24)), int(request.get("cols", 80)))
        return {"id": session.id, "rows": request.get("rows"), "cols": request.get("cols")}
    if action == "detach":
        session.detach()
        _mark_detached(session)
        return session.record()
    if action == "attach":
        session.attach()
        _mark_detached(session)
        return session.record()
    if action == "stop":
        session.terminate()
        return session.record()
    return {"error": "unknown_action"}


def _mark_ended(session: HostSession) -> None:
    with _registry_lock():
        records = read_registry()
        for index, record in enumerate(records):
            if _same_process(record, session):
                records[index] = session.record()
        write_registry(records)


def _mark_detached(session: HostSession) -> None:
    _mark_ended(session)


def supervisor_main(record: dict, command: list[str], cwd: str, env: dict) -> int:
    """Entry point of the detached supervisor process (not the calling CLI)."""
    # Commit before fork. A crash from here on has an uncertain outcome and
    # must never be treated as proof that no process started.
    if not transition_reservation(record, "starting", "launching"):
        return 2
    session = HostSession.start(
        command,
        session_id=record["id"],
        cli=record["cli"],
        team_id=record["team_id"],
        member_id=record["member_id"],
        cwd=cwd,
        env=env,
        owner=record.get("owner", "python"),
        bridge_session=record.get("bridge_session"),
        origin=record.get("origin"),
    )
    try:
        if (record.get("origin") or {}).get("work_id"):
            from kiros.direct_pty import bind_process

            bind_process(session, record.get("issued_worker"))
        with _registry_lock():
            records = read_registry()
            for index, item in enumerate(records):
                if (
                    item.get("id") == session.id
                    and all(item.get(k) == record.get(k) for k in _RESERVATION_KEYS)
                    and item.get("state") == "launching"
                    and item.get("owner") == "python"
                    and item.get("pid") is None
                    and item.get("generation") is None
                ):
                    records[index] = {
                        **session.record(),
                        "reservation_id": record["reservation_id"],
                    }
                    write_registry(records)
                    break
            else:
                session.terminate()
                return 2
    except BaseException:
        session.terminate()
        raise
    sock = socket_path(session.id)
    log = log_path(session.id)
    log.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    return_code = 0
    with open(log, "ab", buffering=0) as log_handle:
        try:
            asyncio.run(_supervise(session, sock, log_handle))
        except KeyboardInterrupt:
            session.terminate()
        finally:
            if record.get("issued_worker") and not session.running:
                from kiros.direct_pty import finish

                if not finish(session):
                    print("host.worker_end_unconfirmed", file=sys.stderr)
                    return_code = 2
    return return_code


def client_request(
    session_id: str,
    request: dict,
    env=None,
    *,
    max_response_bytes: int | None = None,
    timeout: float = SESSION_SOCKET_TIMEOUT,
    owner_pid: int | None = None,
) -> dict:
    """Send one JSON request to a running session's supervisor socket."""
    import socket

    path = socket_path(session_id, env)
    if not path.exists():
        raise KirosError("host.session_offline", session=session_id)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        deadline = time.monotonic() + timeout
        connection.settimeout(timeout)
        try:
            connection.connect(str(path))
            if owner_pid is not None:
                size = struct.calcsize("3i")
                peer = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, size)
                pid, uid, _ = struct.unpack("3i", peer)
                if pid != owner_pid or uid != os.getuid():
                    raise KirosError("host.session_offline", session=session_id)
        except (OSError, AttributeError):
            raise KirosError("host.session_offline", session=session_id) from None
        connection.sendall(json.dumps(request).encode() + b"\n")
        buffer = b""
        while not buffer.endswith(b"\n"):
            if max_response_bytes is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise KirosError("host.session_offline", session=session_id)
                connection.settimeout(remaining)
            chunk = connection.recv(READ_CHUNK)
            if not chunk:
                break
            buffer += chunk
            if max_response_bytes is not None and len(buffer) > max_response_bytes:
                raise KirosError("host.session_offline", session=session_id)
    try:
        return json.loads(buffer)
    except ValueError:
        raise KirosError("host.session_offline", session=session_id) from None
