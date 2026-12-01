"""Read-only KirOS configuration (``config.toml``)."""

from __future__ import annotations

import os
import re
import stat
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from kiros.errors import KirosError
from kiros.i18n import LANGUAGES, t

# Same pattern KiraBridge accepts for agent names.
AGENT_NAME = re.compile(r"[a-z][a-z0-9_-]{0,40}")


@dataclass(frozen=True)
class Config:
    agent: str | None = None
    language: str | None = None


def config_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("KIROS_CONFIG_HOME"):
        return Path(env["KIROS_CONFIG_HOME"]) / "config.toml"
    if env.get("XDG_CONFIG_HOME"):
        return Path(env["XDG_CONFIG_HOME"]) / "kiros" / "config.toml"
    return Path.home() / ".config" / "kiros" / "config.toml"


def load_config(env: Mapping[str, str] | None = None) -> Config:
    path = config_path(env)
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        return Config()
    except OSError:
        raise KirosError("cfg.unreadable", path=path) from None
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        print(t("cfg.perms", path=path), file=sys.stderr)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        raise KirosError("cfg.parse", path=path) from None
    except OSError:
        raise KirosError("cfg.unreadable", path=path) from None

    def bad(key: str) -> KirosError:
        return KirosError("cfg.bad_value", path=path, key=key)

    for key in data:
        if key not in Config.__dataclass_fields__:
            raise KirosError("cfg.unknown_key", path=path, key=str(key)[:40])
    values: dict[str, object] = {}
    if "agent" in data:
        if not isinstance(data["agent"], str) or not AGENT_NAME.fullmatch(data["agent"]):
            raise bad("agent")
        values["agent"] = data["agent"]
    if "language" in data:
        if data["language"] not in LANGUAGES:
            raise bad("language")
        values["language"] = data["language"]
    return Config(**values)
