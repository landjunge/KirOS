"""Owner-selected OpenRouter accounts. Public metadata only crosses the CLI boundary."""

from __future__ import annotations

import argparse
import ctypes
import fcntl
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from kiros.config import config_path

_PROVIDER = "openrouter"
_PREFIX = "kiros:openrouter:"
_ACCOUNT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}")
_VAULT = re.compile(r"4allpass:[a-f0-9]{64}")
_SERVICE = "KirOS.OpenRouter"
_SECRET_TOOL = "/usr/bin/secret-tool"
_KEY = re.compile(rb"sk-or-[A-Za-z0-9_.~-]{16,512}")


class AccountError(Exception):
    """Only fixed, non-sensitive codes may reach the caller."""


def _name(value):
    return (
        isinstance(value, str) and _ACCOUNT.fullmatch(value) and not value.lower().startswith("sk-")
    )


def is_local_reference(reference: object) -> bool:
    return bool(
        isinstance(reference, str)
        and reference.startswith(_PREFIX)
        and _name(reference[len(_PREFIX) :])
    )


def is_vault_reference(reference: object) -> bool:
    return isinstance(reference, str) and _VAULT.fullmatch(reference) is not None


def _private(st, kind):
    if not kind(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise AccountError("unsafe_config")


def _path() -> Path:
    return config_path().with_name("accounts") / "openrouter.json"


def _read() -> dict:
    path = _path()
    try:
        _private(path.parent.lstat(), stat.S_ISDIR)
        fd = os.open(path, os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(fd)
        _private(st, stat.S_ISREG)
        if st.st_nlink != 1 or st.st_size > 1024 * 1024:
            raise AccountError("unsafe_config")
        data = json.load(f)
    if (
        type(data["version"]) is not int
        or data["version"] != 1
        or not isinstance(data["accounts"], dict)
    ):
        raise AccountError("invalid_config")
    entries = data["accounts"]
    slots = set()
    for name, item in entries.items():
        if not _name(name):
            raise AccountError("invalid_config")
        ref = item["credential_ref"]
        if item["source"] == "clipboard":
            slot = item["slot"]
            if (
                ref != _PREFIX + name
                or not re.fullmatch(r"[a-f0-9]{32}", slot)
                or slot in slots
                or set(item) != {"credential_ref", "slot", "source"}
            ):
                raise AccountError("invalid_config")
            slots.add(slot)
        elif (
            item["source"] != "4allpass"
            or not is_vault_reference(ref)
            or set(item) != {"credential_ref", "source"}
        ):
            raise AccountError("invalid_config")
    return entries


def account_reference(provider: str, account: str) -> str | None:
    """Return only the public reference for one previously selected account."""
    try:
        if provider == _PROVIDER and _name(account):
            return _read()[account]["credential_ref"]
    except Exception:
        pass
    return None


def matches(provider, account, reference) -> bool:
    """Existing vault lanes stay valid without local provisioning."""
    if provider != _PROVIDER or not isinstance(account, str):
        return False
    if is_vault_reference(reference):
        return bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", account))
    return (
        is_local_reference(reference)
        and reference == _PREFIX + account
        and account_reference(provider, account) == reference
    )


def _command(argv, *, data=None, capture=False):
    """Run fixed system clients. Never include secret bytes in argv or diagnostics."""
    result = subprocess.run(
        argv,
        input=data,
        stdin=subprocess.DEVNULL if data is None else None,
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
        check=False,
    )
    if result.returncode:
        raise AccountError("system_client_failed")
    return result.stdout


def _clipboard() -> bytes:
    if sys.platform == "darwin":
        cmd = ["/usr/bin/pbpaste"]
    elif sys.platform == "linux" and os.environ.get("WAYLAND_DISPLAY"):
        cmd = ["/usr/bin/wl-paste", "--no-newline"]
    elif sys.platform == "linux" and os.environ.get("DISPLAY"):
        cmd = ["/usr/bin/xclip", "-selection", "clipboard", "-out"]
    else:
        raise AccountError("clipboard_unavailable")
    try:
        value = _command(cmd, capture=True).rstrip(b"\r\n")
    except Exception:
        raise AccountError("clipboard_unavailable") from None
    if not _KEY.fullmatch(value):
        raise AccountError("invalid_openrouter_key")
    return value


def _mac_item(slot, operation, value):
    # The security CLI's add-generic-password -w would expose the password in argv.
    # Security.framework accepts an explicit in-memory buffer and rejects duplicates.
    if operation == "present":
        _command(["/usr/bin/security", "find-generic-password", "-s", _SERVICE, "-a", slot])
        return True
    security = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
    service, account = _SERVICE.encode(), slot.encode()
    args = (None, len(service), service, len(account), account)
    if operation == "store":
        if security.SecKeychainAddGenericPassword(*args, len(value), value, None) != 0:
            raise AccountError("store_failed")
        return True
    size = ctypes.c_uint32()
    pointer = ctypes.c_void_p()
    if (
        security.SecKeychainFindGenericPassword(
            *args, ctypes.byref(size), ctypes.byref(pointer), None
        )
        != 0
    ):
        raise AccountError("item_unavailable")
    try:
        if not pointer.value or not 1 <= size.value <= 1024:
            raise AccountError("invalid_item")
        return ctypes.string_at(pointer, size.value)
    finally:
        security.SecKeychainItemFreeContent(None, pointer)


def _item(slot, operation, value=None):
    if sys.platform == "darwin":
        return _mac_item(slot, operation, value)
    if sys.platform == "linux":
        attrs = ["service", _SERVICE, "slot", slot]
        if operation == "store":
            _command([_SECRET_TOOL, "store", "--label=KirOS OpenRouter", *attrs], data=value)
            return True
        raw = _command([_SECRET_TOOL, "lookup", *attrs], capture=operation == "read")
        return True if operation == "present" else raw.rstrip(b"\r\n")
    raise AccountError("store_unavailable")


def _resolve(reference, operation):
    if not is_local_reference(reference):
        return None
    try:
        entry = _read()[reference[len(_PREFIX) :]]
        if entry["source"] == "clipboard" and entry["credential_ref"] == reference:
            return _item(entry["slot"], operation)
    except Exception:
        pass
    return None


def local_available(reference: str) -> bool:
    return _resolve(reference, "present") is True


def resolve_local(reference: str) -> str | None:
    """Bridge adapter only. No CLI operation prints or exports a stored value."""
    value = _resolve(reference, "read")
    if isinstance(value, bytes) and _KEY.fullmatch(value):
        return value.decode("ascii")
    return None


def _public(name, entry):
    return {
        "account": name,
        "provider": _PROVIDER,
        "source": entry["source"],
        "credential_ref": entry["credential_ref"],
    }


def add(provider, account, source, reference=None) -> dict:
    if provider != _PROVIDER or not _name(account):
        raise AccountError("invalid_account")
    if source == "4allpass" and is_vault_reference(reference):
        entry = {"source": source, "credential_ref": reference}
    elif source == "clipboard" and reference is None:
        entry = {"source": source, "credential_ref": _PREFIX + account, "slot": uuid4().hex}
    else:
        raise AccountError("invalid_source")
    path = _path()
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    directory = os.open(path.parent, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        _private(os.fstat(directory), stat.S_ISDIR)
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        entries = _read()
        if account in entries:
            raise AccountError("account_exists")
        entries[account] = entry
        fd, tmp = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump({"version": 1, "accounts": entries}, f, sort_keys=True)
                if f.tell() > 1024 * 1024:
                    raise AccountError("config_size_limit")
                f.flush()
                os.fsync(f.fileno())
            if source == "clipboard":
                try:
                    _item(entry["slot"], "store", _clipboard())
                except AccountError:
                    raise
                except Exception:
                    raise AccountError("store_unavailable") from None
            os.replace(tmp, path)
        finally:
            Path(tmp).unlink(missing_ok=True)
    finally:
        os.close(directory)
    return _public(account, entry)


def _choices():
    """Only public references confirmed by Bridge's account-scoped TollGate reader."""
    from kirabridge.kiros_accounts import vault_choices
    from kirabridge.kiros_api import load_bridge_config

    return {
        name: ref
        for name, ref in vault_choices(load_bridge_config()).items()
        if _name(name) and is_vault_reference(ref)
    }


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes invalid option values, including accidental key pastes.
        raise AccountError("invalid_arguments")


def run(argv=None) -> int:
    parser = _Parser(
        prog="kiros account",
        allow_abbrev=False,
        description="Aus 4AllPass auswählen (4allpass) · Aus Zwischenablage übernehmen (clipboard)",
    )
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "status", "choices", "add"):
        sub = commands.add_parser(action, allow_abbrev=False)
        sub.add_argument("--provider", default=_PROVIDER, choices=[_PROVIDER])
        if action in ("add", "status"):
            sub.add_argument("--account", required=True)
        if action == "add":
            sub.add_argument("--source", required=True, choices=["4allpass", "clipboard"])
            sub.add_argument("--reference", metavar="4allpass:ID")
    try:
        args = parser.parse_args(argv)
        if args.action == "choices":
            result = {
                "provider": args.provider,
                "source": "4allpass",
                "accounts": sorted(_choices()),
            }
        elif args.action == "add":
            ref = args.reference
            if args.source == "4allpass" and ref is None:
                ref = _choices().get(args.account)
                if ref is None:
                    raise AccountError("unknown_vault_account")
            result = add(args.provider, args.account, args.source, ref)
        elif args.action == "list":
            result = {"accounts": [_public(k, v) for k, v in sorted(_read().items())]}
        else:
            entry = _read().get(args.account)
            if not entry:
                raise AccountError("unknown_account")
            result = _public(args.account, entry)
            result["local_available"] = (
                local_available(entry["credential_ref"]) if entry["source"] == "clipboard" else None
            )
        print(json.dumps({"status": "ok", **result}))
        return 0
    except Exception as exc:
        code = str(exc) if isinstance(exc, AccountError) else "account_unavailable"
        print(json.dumps({"status": "error", "error": code}))
        return 2


if __name__ == "__main__":
    raise SystemExit(run())
