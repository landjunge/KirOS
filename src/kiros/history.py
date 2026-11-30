"""Local session history: one JSONL file per session, secrets redacted."""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from kiros.i18n import t

_NAME = r"(?:api[_-]?key|token|secret|password|passwd|authorization)"
_SECRETS = re.compile(
    r"sk-[A-Za-z0-9_\-]{8,}"
    r"|Bearer\s+[A-Za-z0-9._~+/=\-]{8,}"
    rf"|\b[\w\-]*{_NAME}[\w\-]*\s*[=:]\s*\S+"
    r"|\b[0-9a-fA-F]{32,}\b"
    r"|(?<![A-Za-z0-9+/_\-])(?=[A-Za-z0-9+/_\-]*\d)(?=[A-Za-z0-9+/_\-]*[A-Za-z])"
    r"[A-Za-z0-9+/_\-]{40,}={0,2}",
    re.IGNORECASE,
)


def redact(text: str) -> str:
    return _SECRETS.sub("[REDACTED]", text)


def state_dir(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_STATE_HOME")
    root = Path(base) if base else Path.home() / ".local" / "state"
    return root / "kiros"


class History:
    """Appends one redacted record per turn; failures warn once, never raise."""

    def __init__(self, env: Mapping[str, str] | None = None) -> None:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.path = state_dir(env) / f"{stamp}-{os.getpid()}.jsonl"
        self._warned = False

    def write(self, *, model: str, prompt: str, answer: str, result, tool_calls=()) -> None:
        cost = getattr(result, "reported_cost_usd", None)
        record = {
            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            "model": model,
            "prompt": redact(prompt),
            "answer": redact(answer),
            "prompt_tokens": getattr(result, "prompt_tokens", None),
            "completion_tokens": getattr(result, "completion_tokens", None),
            "cost_usd": None if cost is None else str(cost),
        }
        if tool_calls:
            record["tool_calls"] = [
                {key: redact(str(value)) for key, value in call.items()} for call in tool_calls
            ]
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(self.path.parent, 0o700)
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            if not self._warned:
                self._warned = True
                print(t("hist.failed"), file=sys.stderr)
