"""Drive an external ACP agent (Qwen, Claude, Codex) through KiraBridge's ``ACPClient``.

One process, one ACP session, one prompt per turn. Each turn starts with
``begin_turn()`` so only that turn's text is returned; chunks repeated with the same
``messageId``/``chunkIndex`` are dropped by the client. Each permission request
from the agent is shown and asked through KirOS's ``Approver``: yes selects the
agent's ``allow_once`` option, anything else ``reject_once`` (or cancels).
``allow_always`` is never chosen, so every request is asked again. A timeout or a
disconnect ends the session as unknown; a prompt is never sent twice.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import sys
from collections.abc import Callable
from pathlib import Path

from kirabridge.kiros_api import ACPClient

from kiros.i18n import t
from kiros.provider import KirosError
from kiros.tools import scrubbed_env, visible

# Launch commands of the ACP servers; a path to another ACP executable also works.
AGENTS = {
    # Explicit: qwen's own settings may auto-approve tools (auto-edit/yolo), and then
    # it never asks; KirOS can only answer requests an agent actually sends.
    "qwen": ("qwen", "--acp", "--approval-mode", "default"),
    "claude": ("claude-agent-acp",),
    "codex": ("codex-acp",),
}
# Session mode that makes each known agent ask before edits and commands. Their own
# defaults ("auto", "agent") approve on their own, so KirOS's [j/N] never came.
ASK_MODES = {"qwen": "default", "claude": "default", "codex": "read-only"}
TURN_TIMEOUT = 300.0
SETUP_TIMEOUT = 60.0
MAX_TURNS = 50
MAX_TEXT_BYTES = 65536
# Agents send long single-line JSON messages (qwen: over 64 KiB); same bound as
# KiraBridge's own ACP adapters.
PIPE_LIMIT = 1048576
# Bounds for showing an untrusted permission request.
FIELD_LIMIT = 300
MAX_LOCATIONS = 20
INPUT_LIMIT = 8000


def command_for(agent: str) -> list[str]:
    name, *rest = AGENTS.get(agent, (agent,))
    path = Path(name)
    if path.is_absolute():
        if not (path.is_file() and os.access(path, os.X_OK)):
            raise KirosError("acp.not_found", agent=agent)
        return [str(path), *rest]
    if agent not in AGENTS:
        raise KirosError("acp.unknown", agents=", ".join(AGENTS))
    found = shutil.which(name)
    if not found:
        raise KirosError("acp.not_found", agent=name)
    return [found, *rest]


def _field(value) -> str:
    """One bounded, escaped line of untrusted agent text."""
    text = visible(str(value)[:FIELD_LIMIT])
    return text.replace("\n", "\\n").replace("\t", "\\t")


def _items(value) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


class ACPSession:
    """An owned ACP agent process with one negotiated session."""

    def __init__(
        self,
        command: list[str],
        *,
        cwd: Path | None = None,
        timeout=TURN_TIMEOUT,
        approve: Callable[[str], bool] | None = None,
        agent: str | None = None,
        show: Callable[[str], None] | None = None,
        ask_mode: str | None = None,
    ):
        # Required session mode; a known agent that does not offer it is refused.
        self.ask_mode = ask_mode
        self.command = command
        # Without an approver every permission request is rejected.
        self.approve = approve or (lambda _summary: False)
        self.agent = agent or Path(command[0]).name
        self.show = show or (lambda line: print(line, file=sys.stderr))
        self.cwd = (cwd or Path.cwd()).resolve()
        self.timeout = timeout
        self.turns = 0
        self.process = None
        self.client: ACPClient | None = None

    async def __aenter__(self) -> ACPSession:
        try:
            self.process = await asyncio.create_subprocess_exec(
                *self.command,
                cwd=str(self.cwd),
                env=scrubbed_env(),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                limit=PIPE_LIMIT,
                # Own process group: close() also ends helpers the agent started,
                # which would otherwise keep our pipes open.
                start_new_session=True,
            )
        except OSError:
            raise KirosError("acp.start_failed") from None
        self.client = ACPClient(self.process, max_text_bytes=MAX_TEXT_BYTES)
        self.client.on_request = self._on_request
        self.client.start()
        try:
            init = await self.client.request(
                "initialize", {"protocolVersion": 1, "clientCapabilities": {}}, SETUP_TIMEOUT
            )
            if not isinstance(init, dict) or init.get("protocolVersion") != 1:
                raise KirosError("acp.protocol")
            session = await self.client.request(
                "session/new", {"cwd": str(self.cwd), "mcpServers": []}, SETUP_TIMEOUT
            )
            if self.ask_mode is not None:
                await self._set_ask_mode(session)
        except BaseException:
            await self.close()
            raise
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    async def _set_ask_mode(self, session) -> None:
        """Switch to the asking mode before any prompt; fail closed without it."""
        modes = session.get("modes") if isinstance(session, dict) else None
        modes = modes if isinstance(modes, dict) else {}
        offered = {m.get("id") for m in _items(modes.get("availableModes"))}
        if self.ask_mode not in offered:
            raise KirosError("acp.mode_missing", agent=_field(self.agent), mode=self.ask_mode)
        if modes.get("currentModeId") != self.ask_mode:
            await self.client.request(
                "session/set_mode",
                {"sessionId": self.session_id, "modeId": self.ask_mode},
                SETUP_TIMEOUT,
            )

    async def _on_request(self, method: str, params) -> dict | None:
        if method == "session/request_permission":
            return {"outcome": self._permission(params)}
        return None  # fs/terminal capabilities were not offered

    def _permission(self, params) -> dict:
        """Ask once per request; only ``allow_once`` is ever selected."""
        params = params if isinstance(params, dict) else {}
        options = [o for o in _items(params.get("options")) if isinstance(o.get("kind"), str)]
        choice = {o["kind"]: o.get("optionId") for o in reversed(options)}
        allow, reject = choice.get("allow_once"), choice.get("reject_once")
        call = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
        title = _field(call.get("title") or call.get("kind") or "?")
        approved = False
        # A request for another session or without an allow_once option is
        # rejected without asking.
        if isinstance(allow, str) and params.get("sessionId") == self.session_id:
            try:
                approved = self.approve(self._summary(call, title))
            except (KeyboardInterrupt, EOFError):
                approved = False
        status = t("acp.allowed") if approved else t("tool.denied")
        self.show(f"{t('tool.call', name='acp ' + _field(self.agent), target=title)} ({status})")
        if approved:
            return {"outcome": "selected", "optionId": allow}
        if isinstance(reject, str):
            return {"outcome": "selected", "optionId": reject}
        return {"outcome": "cancelled"}

    def _summary(self, call: dict, title: str) -> str:
        lines = [t("acp.ask", agent=_field(self.agent), title=title)]
        if call.get("kind"):
            lines.append(t("acp.ask_kind", kind=_field(call["kind"])))
        locations = _items(call.get("locations"))
        for location in locations[:MAX_LOCATIONS]:
            line = location.get("line")
            suffix = f":{line}" if isinstance(line, int) else ""
            lines.append(t("acp.ask_path", path=_field(location.get("path")) + suffix))
        if len(locations) > MAX_LOCATIONS:
            lines.append(t("acp.ask_more", count=len(locations) - MAX_LOCATIONS))
        if "rawInput" in call:
            raw = json.dumps(call["rawInput"], ensure_ascii=False, indent=2)
            lines.append(t("acp.ask_input"))
            lines.append(visible(raw[:INPUT_LIMIT]))
            if len(raw) > INPUT_LIMIT:
                lines.append(t("acp.ask_clipped", count=len(raw) - INPUT_LIMIT))
        return "\n".join(lines)

    @property
    def session_id(self) -> str | None:
        return self.client.session_id if self.client else None

    async def prompt(self, text: str) -> tuple[str, str]:
        """One turn; returns (text, stopReason). Never resent on failure."""
        if self.client is None:
            raise KirosError("acp.closed")
        if self.turns >= MAX_TURNS:
            raise KirosError("acp.max_turns", limit=MAX_TURNS)
        self.turns += 1
        self.client.begin_turn()
        result = await self.client.request(
            "session/prompt",
            {"sessionId": self.session_id, "prompt": [{"type": "text", "text": text}]},
            self.timeout,
        )
        stop = result.get("stopReason") if isinstance(result, dict) else None
        if not isinstance(stop, str):
            raise KirosError("acp.unconfirmed")
        return self.client.text, stop

    async def close(self) -> None:
        if self.client is not None:
            await self.client.cancel()
            await self.client.aclose()
            self.client = None
        process, self.process = self.process, None
        if process is None:
            return
        if process.returncode is None and process.stdin is not None:
            process.stdin.close()
            await _wait(process, 2)
        # Helpers of the agent can outlive it and hold our pipes open, so end the
        # whole group; teardown never waits without a bound.
        _signal_group(process, signal.SIGTERM)
        await _wait(process, 2)
        _signal_group(process, getattr(signal, "SIGKILL", signal.SIGTERM))
        await _wait(process, 5)


async def _wait(process, seconds: float) -> bool:
    try:
        await asyncio.wait_for(process.wait(), seconds)
        return True
    except TimeoutError:
        return False


def _signal_group(process, sig) -> None:
    try:
        if hasattr(os, "killpg"):
            os.killpg(process.pid, sig)
        elif process.returncode is None:
            process.kill()
    except (ProcessLookupError, PermissionError):
        pass  # group already gone
