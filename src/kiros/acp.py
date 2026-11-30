"""Drive an external ACP agent (Qwen, Claude, Codex) through KiraBridge's ``ACPClient``.

One process, one ACP session, one prompt per turn. Each turn starts with
``begin_turn()`` so only that turn's text is returned; chunks repeated with the same
``messageId``/``chunkIndex`` are dropped by the client. Permission requests from the
agent are always cancelled: KirOS grants no tools to a driven agent. A timeout or a
disconnect ends the session as unknown; a prompt is never sent twice.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

from kirabridge.kiros_api import ACPClient

from kiros.provider import KirosError
from kiros.tools import scrubbed_env

# Launch commands of the ACP servers; a path to another ACP executable also works.
AGENTS = {
    "qwen": ("qwen", "--acp"),
    "claude": ("claude-agent-acp",),
    "codex": ("codex-acp",),
}
TURN_TIMEOUT = 300.0
SETUP_TIMEOUT = 60.0
MAX_TURNS = 50
MAX_TEXT_BYTES = 65536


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


class ACPSession:
    """An owned ACP agent process with one negotiated session."""

    def __init__(self, command: list[str], *, cwd: Path | None = None, timeout=TURN_TIMEOUT):
        self.command = command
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
            )
        except OSError:
            raise KirosError("acp.start_failed") from None
        self.client = ACPClient(self.process, max_text_bytes=MAX_TEXT_BYTES)
        self.client.on_request = self._deny
        self.client.start()
        try:
            init = await self.client.request(
                "initialize", {"protocolVersion": 1, "clientCapabilities": {}}, SETUP_TIMEOUT
            )
            if not isinstance(init, dict) or init.get("protocolVersion") != 1:
                raise KirosError("acp.protocol")
            await self.client.request(
                "session/new", {"cwd": str(self.cwd), "mcpServers": []}, SETUP_TIMEOUT
            )
        except BaseException:
            await self.close()
            raise
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    @staticmethod
    async def _deny(method: str, _params) -> dict | None:
        if method == "session/request_permission":
            return {"outcome": {"outcome": "cancelled"}}
        return None  # fs/terminal capabilities were not offered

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
        if process is None or process.returncode is not None:
            return
        if process.stdin is not None:
            process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 2)
        except TimeoutError:
            process.kill()
            await process.wait()
