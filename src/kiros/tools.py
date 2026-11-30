"""Agent tools (SPEC S6): file and command tools scoped to the working directory.

The tool loop, catalog checks and budgets live in KiraBridge's OpenRouter adapter;
this module is the in-process ``tool_host`` it calls. Read-only tools run once tools
are enabled. Every write and every command needs a per-call approval.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import unicodedata
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from kiros.i18n import t

TEXT_LIMIT = 12_000  # bytes of file/command text per tool result
RESULT_LIMIT = 30_000  # serialized result bytes; the adapter's hard limit is 32 KiB
MAX_ENTRIES = 500
MAX_MATCHES = 200
MAX_SCAN_FILES = 5_000
MAX_SCAN_BYTES = 1_048_576
COMMAND_TIMEOUT = 60
_SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__"}
_ENV_KEEP = {"PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "TERM", "TMPDIR", "TZ"}
_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASS|AUTH|CRED|COOKIE|SESSION", re.IGNORECASE)

_STR = {"type": "string"}
TOOLS = {
    "read_file": (
        "Read a UTF-8 text file inside the working directory.",
        {"path": _STR, "start_line": {"type": "integer", "minimum": 1}},
        ["path"],
    ),
    "list_directory": (
        "List a directory inside the working directory.",
        {"path": _STR},
        [],
    ),
    "search_text": (
        "Find lines containing a literal text in files under a directory.",
        {"query": _STR, "path": _STR},
        ["query"],
    ),
    "write_file": (
        "Create or overwrite a text file (needs user approval).",
        {"path": _STR, "content": _STR},
        ["path", "content"],
    ),
    "edit_file": (
        "Replace one exact, unique text occurrence in a file (needs user approval).",
        {"path": _STR, "old_text": _STR, "new_text": _STR},
        ["path", "old_text", "new_text"],
    ),
    "run_command": (
        "Run a shell command in the working directory (needs user approval).",
        {"command": _STR},
        ["command"],
    ),
}
WRITE_TOOLS = {"write_file", "edit_file", "run_command"}


class ToolError(Exception):
    """A tool failure reported to the model as a result; nothing was changed."""


def visible(text: str) -> str:
    """Escape control and format characters so a terminal shows exactly the text."""
    return "".join(
        ch
        if ch in "\n\t" or unicodedata.category(ch) not in {"Cc", "Cf", "Zl", "Zp"}
        else f"\\u{ord(ch):04x}"
        for ch in text
    )


def scrubbed_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Allowlisted environment for commands; never secret-looking variables."""
    env = os.environ if env is None else env
    return {
        k: v
        for k, v in env.items()
        if (k in _ENV_KEEP or k.startswith("LC_")) and not _SECRET_NAME.search(k)
    }


@contextmanager
def _interruptible() -> Iterator[None]:
    """Let Ctrl-C raise at once while blocked in a prompt or a command (main thread)."""
    try:
        previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    except ValueError:  # not the main thread
        previous = None
    try:
        yield
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)


def _clip(data: bytes, limit: int = TEXT_LIMIT) -> tuple[str, bool]:
    return data[:limit].decode("utf-8", errors="replace"), len(data) > limit


class Approver:
    """Asks y/N per write or command on the terminal; piped stdin denies."""

    def __init__(self, *, auto_approve: bool = False, interactive: bool | None = None):
        self.auto_approve = auto_approve
        self.interactive = sys.stdin.isatty() if interactive is None else interactive

    def __call__(self, summary: str) -> bool:
        if self.auto_approve:
            print(visible(summary), file=sys.stderr)
            print(t("tool.auto_approved"), file=sys.stderr)
            return True
        if not self.interactive:
            return False
        print(visible(summary), file=sys.stderr)
        sys.stderr.write(t("tool.confirm"))
        sys.stderr.flush()
        with _interruptible():
            answer = sys.stdin.readline().strip().lower()
        return answer in {"y", "yes", "j", "ja"}


class ToolHost:
    """In-process tool executor handed to KiraBridge's ``OpenRouterAdapter``."""

    def __init__(
        self,
        root: Path | None = None,
        *,
        approve: Callable[[str], bool],
        show: Callable[[str], None] | None = None,
    ):
        self.root = (root or Path.cwd()).resolve()
        self.approve = approve
        self.show = show or (lambda line: print(line, file=sys.stderr))
        self.calls: list[dict[str, str]] = []

    @property
    def names(self) -> list[str]:
        return list(TOOLS)

    async def list_tools(self):
        return [
            SimpleNamespace(
                name=name,
                description=description,
                inputSchema={
                    "type": "object",
                    "properties": properties,
                    "required": required,
                    "additionalProperties": False,
                },
            )
            for name, (description, properties, required) in TOOLS.items()
        ]

    async def call(self, name: str, arguments: dict):
        target = str(
            arguments.get("command") or arguments.get("path") or arguments.get("query") or "."
        )
        status = "ok"
        try:
            payload = getattr(self, f"_{name}")(**arguments) if name in TOOLS else None
            if payload is None:
                raise ToolError("unknown tool")
        except _Denied:
            status, payload = "denied", {"ok": False, "denied": True, "error": "denied by user"}
        except (ToolError, TypeError) as exc:
            msg = str(exc) if isinstance(exc, ToolError) else "invalid arguments"
            status, payload = "error", {"ok": False, "error": msg}
        except OSError as exc:
            status, payload = "error", {"ok": False, "error": exc.strerror or "os error"}
        self.calls.append({"tool": name, "target": target[:500], "status": status})
        line = t("tool.call", name=name, target=visible(target[:120].replace("\n", " ")))
        self.show(line if status == "ok" else f"{line} ({t('tool.' + status)})")
        return SimpleNamespace(isError=False, structuredContent=_fit(payload), content=[])

    # -- scope ---------------------------------------------------------------

    def _resolve(self, path: str, *, must_exist: bool = True) -> Path:
        if not isinstance(path, str) or not path or "\0" in path:
            raise ToolError("invalid path")
        candidate = Path(path)
        resolved = (candidate if candidate.is_absolute() else self.root / candidate).resolve()
        if not resolved.is_relative_to(self.root):
            raise ToolError("path is outside the working directory")
        if must_exist and not resolved.exists():
            raise ToolError("path does not exist")
        return resolved

    def _rel(self, path: Path) -> str:
        return str(path.relative_to(self.root)) or "."

    # -- read-only tools -----------------------------------------------------

    def _read_file(self, path: str, start_line: int = 1) -> dict:
        resolved = self._resolve(path)
        if not resolved.is_file():
            raise ToolError("not a regular file")
        if type(start_line) is not int or start_line < 1:
            raise ToolError("start_line must be a positive integer")
        data, number = bytearray(), 1
        with resolved.open("rb") as handle:
            # Bounded reads: a huge single-line file never loads into memory.
            while chunk := handle.readline(TEXT_LIMIT + 1):
                if number >= start_line:
                    data.extend(chunk)
                    if len(data) > TEXT_LIMIT:
                        break
                number += chunk.endswith(b"\n")
        text, truncated = _clip(bytes(data))
        return {
            "ok": True,
            "path": self._rel(resolved),
            "start_line": start_line,
            "text": text,
            "truncated": truncated,
        }

    def _list_directory(self, path: str = ".") -> dict:
        resolved = self._resolve(path)
        if not resolved.is_dir():
            raise ToolError("not a directory")
        entries = []
        for item in sorted(resolved.iterdir(), key=lambda p: p.name)[:MAX_ENTRIES]:
            kind = "link" if item.is_symlink() else "dir" if item.is_dir() else "file"
            entry = {"name": item.name, "type": kind}
            if kind == "file":
                entry["size"] = item.lstat().st_size
            entries.append(entry)
        return {
            "ok": True,
            "path": self._rel(resolved),
            "entries": entries,
            "truncated": len(entries) >= MAX_ENTRIES,
        }

    def _search_text(self, query: str, path: str = ".") -> dict:
        if not isinstance(query, str) or not query:
            raise ToolError("query must not be empty")
        start = self._resolve(path)
        files = [start] if start.is_file() else []
        if start.is_dir():
            for base, dirs, names in os.walk(start):
                dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
                files.extend(Path(base) / n for n in sorted(names))
                if len(files) >= MAX_SCAN_FILES:
                    break
        matches, size = [], 0
        for file in files[:MAX_SCAN_FILES]:
            if file.is_symlink() or not file.is_file() or file.stat().st_size > MAX_SCAN_BYTES:
                continue
            try:
                lines = file.read_text(encoding="utf-8").splitlines()
            except (UnicodeDecodeError, OSError):
                continue
            for number, line in enumerate(lines, 1):
                if query in line:
                    matches.append({"path": self._rel(file), "line": number, "text": line[:300]})
                    size += len(line[:300]) + 64
                    if len(matches) >= MAX_MATCHES or size > TEXT_LIMIT:
                        return {"ok": True, "matches": matches, "truncated": True}
        return {"ok": True, "matches": matches, "truncated": False}

    # -- tools that need approval --------------------------------------------

    def _write_file(self, path: str, content: str) -> dict:
        if not isinstance(content, str):
            raise ToolError("content must be text")
        resolved = self._resolve(path, must_exist=False)
        old = self._existing_text(resolved)
        self._confirm_change(resolved, old, content)
        return self._store(resolved, content)

    def _edit_file(self, path: str, old_text: str, new_text: str) -> dict:
        if not isinstance(old_text, str) or not isinstance(new_text, str) or not old_text:
            raise ToolError("old_text and new_text must be text; old_text not empty")
        resolved = self._resolve(path)
        old = self._existing_text(resolved)
        if old is None or old.count(old_text) != 1:
            raise ToolError("old_text must occur exactly once")
        new = old.replace(old_text, new_text, 1)
        self._confirm_change(resolved, old, new)
        return self._store(resolved, new)

    def _run_command(self, command: str) -> dict:
        if not isinstance(command, str) or not command.strip() or "\0" in command:
            raise ToolError("command must not be empty")
        if not self.approve(t("tool.ask_command", cwd=self.root, command=command)):
            raise _Denied
        with tempfile.TemporaryFile() as out:
            proc = subprocess.Popen(
                command,
                shell=True,
                cwd=self.root,
                env=scrubbed_env(),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                with _interruptible():
                    code, timed_out = proc.wait(timeout=COMMAND_TIMEOUT), False
            except subprocess.TimeoutExpired:
                _kill(proc)
                code, timed_out = proc.wait(), True
            except BaseException:  # Ctrl-C: the command's own session gets no SIGINT
                _kill(proc)
                proc.wait()
                raise
            out.seek(0)
            text, truncated = _clip(out.read(TEXT_LIMIT + 1))
        return {
            "ok": code == 0 and not timed_out,
            "exit_code": code,
            "timed_out": timed_out,
            "output": text,
            "truncated": truncated,
        }

    def _existing_text(self, resolved: Path) -> str | None:
        if not resolved.exists():
            return None
        if not resolved.is_file():
            raise ToolError("not a regular file")
        try:
            return resolved.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise ToolError("file is not UTF-8 text") from None

    def _confirm_change(self, resolved: Path, old: str | None, new: str) -> None:
        rel = self._rel(resolved)
        diff = list(
            difflib.unified_diff(
                (old or "").splitlines(),
                new.splitlines(),
                "/dev/null" if old is None else f"a/{rel}",
                f"b/{rel}",
                lineterm="",
            )
        )
        added = sum(1 for d in diff if d.startswith("+") and not d.startswith("+++"))
        removed = sum(1 for d in diff if d.startswith("-") and not d.startswith("---"))
        key = "tool.ask_create" if old is None else "tool.ask_write"
        head = t(key, path=rel, added=added, removed=removed, size=len(new.encode()))
        if not self.approve("\n".join([head, *diff])):
            raise _Denied

    def _store(self, resolved: Path, content: str) -> dict:
        # Re-check after approval: the parent must still resolve inside the root.
        resolved.parent.mkdir(parents=True, exist_ok=True)
        if not resolved.parent.resolve().is_relative_to(self.root):
            raise ToolError("path is outside the working directory")
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(resolved, flags, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        return {"ok": True, "path": self._rel(resolved), "bytes": len(content.encode())}


class _Denied(Exception):
    pass


def _kill(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, 9)
    except (AttributeError, OSError):
        proc.kill()


def _fit(payload: dict) -> dict:
    """Keep the serialized result under the adapter's byte limit."""
    while len(json.dumps(payload, ensure_ascii=False).encode()) > RESULT_LIMIT:
        for key in ("text", "output", "entries", "matches"):
            value = payload.get(key)
            if value:
                payload[key] = value[: len(value) // 2]
                payload["truncated"] = True
                break
        else:
            return {"ok": False, "error": "result too large"}
    return payload
