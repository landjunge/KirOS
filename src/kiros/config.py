"""Read-only KirOS configuration (``config.toml``)."""

from __future__ import annotations

import os
import re
import stat
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from kiros.errors import KirosError
from kiros.i18n import LANGUAGES, t

# Same pattern KiraBridge accepts for a per-request model.
MODEL_ID = re.compile(r"[a-z0-9][a-z0-9._/:-]{0,127}")


API_PROFILE_ID = re.compile(r"[a-z][a-z0-9_-]{0,40}")

ORDER_PROFILE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
OPERATION_ID = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+")


@dataclass(frozen=True)
class OrderProfile:
    instructions_file: str
    allow_tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class Config:
    model: str | None = None
    tools: bool = False
    language: str | None = None
    api_defaults: dict[str, str] = field(default_factory=dict)
    order_profiles: dict[str, OrderProfile] = field(default_factory=dict)


def config_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("KIROS_CONFIG_HOME"):
        return Path(env["KIROS_CONFIG_HOME"]) / "config.toml"
    if env.get("XDG_CONFIG_HOME"):
        return Path(env["XDG_CONFIG_HOME"]) / "kiros" / "config.toml"
    home = Path.home()
    legacy = home / ".config" / "kiros" / "config.toml"
    if sys.platform != "darwin":
        return legacy
    application_config = home / "Library/Application Support/KiraBridge Family/KirOS/config.toml"
    if legacy.exists() and not application_config.exists():
        return legacy
    return application_config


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
    if "model" in data:
        if not isinstance(data["model"], str) or not MODEL_ID.fullmatch(data["model"]):
            raise bad("model")
        values["model"] = data["model"]
    if "tools" in data:
        if not isinstance(data["tools"], bool):
            raise bad("tools")
        values["tools"] = data["tools"]
    if "language" in data:
        if data["language"] not in LANGUAGES:
            raise bad("language")
        values["language"] = data["language"]
    if "api_defaults" in data:
        defaults = data["api_defaults"]
        if not isinstance(defaults, dict) or set(defaults) - {"text", "speech"}:
            raise bad("api_defaults")
        for capability, profile in defaults.items():
            if not isinstance(profile, str) or not API_PROFILE_ID.fullmatch(profile):
                raise bad(f"api_defaults.{capability}")
        values["api_defaults"] = defaults
    if "order_profiles" in data:
        profiles = data["order_profiles"]
        if not isinstance(profiles, dict):
            raise bad("order_profiles")
        parsed = {}
        for name, profile in profiles.items():
            label = f"order_profiles.{name[:64]}"
            if not ORDER_PROFILE_ID.fullmatch(name) or not isinstance(profile, dict):
                raise bad(label)
            if set(profile) - {"instructions_file", "allow_tools"}:
                raise bad(label)
            instructions = profile.get("instructions_file")
            tools = profile.get("allow_tools", [])
            if (
                not isinstance(instructions, str)
                or not instructions.strip()
                or "\x00" in instructions
                or not isinstance(tools, list)
                or any(
                    not isinstance(tool, str) or not OPERATION_ID.fullmatch(tool) for tool in tools
                )
            ):
                raise bad(label)
            instruction_path = path.absolute().parent / Path(instructions)
            parsed[name] = OrderProfile(str(instruction_path), tuple(sorted(set(tools))))
        values["order_profiles"] = parsed
    return Config(**values)
