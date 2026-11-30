"""Read-only KirOS configuration (``config.toml``)."""

from __future__ import annotations

import os
import stat
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from kiros.i18n import LANGUAGES, t
from kiros.provider import KirosError

MAX_COST_LIMIT = Decimal("1000000")


@dataclass(frozen=True)
class Config:
    default_model: str | None = None
    max_cost: Decimal | None = None
    allow_paid: bool | None = None
    language: str | None = None
    history: bool | None = None
    tools: bool | None = None


def parse_cost(value: object) -> Decimal:
    """Parse a USD ceiling; raise ValueError when malformed or out of range."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError("cost")
    try:
        parsed = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("cost") from None
    if not parsed.is_finite() or parsed < 0 or parsed > MAX_COST_LIMIT:
        raise ValueError("cost")
    return parsed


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
    if "default_model" in data:
        if not isinstance(data["default_model"], str) or not data["default_model"]:
            raise bad("default_model")
        values["default_model"] = data["default_model"]
    if "max_cost" in data:
        try:
            values["max_cost"] = parse_cost(data["max_cost"])
        except ValueError:
            raise bad("max_cost") from None
    for key in ("allow_paid", "history", "tools"):
        if key in data:
            if not isinstance(data[key], bool):
                raise bad(key)
            values[key] = data[key]
    if "language" in data:
        if data["language"] not in LANGUAGES:
            raise bad("language")
        values["language"] = data["language"]
    return Config(**values)
