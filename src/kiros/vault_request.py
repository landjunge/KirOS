"""Owner-reviewed vault request envelope; no provider dispatch or key access."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import uuid
from pathlib import Path

MODELS = (
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "particle-ai/particle-1:free",
)


def make_request(model: str, prompt: str) -> dict:
    if model not in MODELS:
        raise ValueError("Unsupported zero-price model.")
    if not prompt.strip() or len(prompt.encode()) > 4096:
        raise ValueError("Prompt must contain 1–4096 UTF-8 bytes.")
    if any(ord(c) < 32 and c not in "\n\t" for c in prompt):
        raise ValueError("Unsupported control character.")
    return {
        "version": "kiros-cli-owner-v1",
        "id": uuid.uuid4().hex,
        "model": model,
        "prompt": prompt,
    }


def _private(path: Path, *, directory: bool) -> None:
    info = path.lstat()
    correct_kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if path.resolve() != path or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Private owner gate unavailable.")
    if not correct_kind:
        raise ValueError("Private owner gate unavailable.")


def _root() -> Path:
    return Path.home() / ".local/share/kiros/cli-gate"


def _folder(root: Path, request_id: str) -> Path:
    if not re.fullmatch("[0-9a-f]{32}", request_id):
        raise ValueError("Invalid request ID.")
    _private(root, directory=True)
    pending = root / "requests"
    _private(pending, directory=True)
    return pending / request_id


def submit(root: Path, request: dict) -> dict:
    folder = _folder(root, request["id"])
    folder.mkdir(mode=0o700)
    path = folder / "request.json"
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(request, stream)
        stream.flush()
        os.fsync(stream.fileno())
    return {"request_id": request["id"], "state": "awaiting_owner_review"}


def status(root: Path, request_id: str) -> dict:
    folder = _folder(root, request_id)
    _private(folder, directory=True)
    path = folder / "receipt.json"
    if not path.exists():
        return {
            "request_id": request_id,
            "state": "outcome_unconfirmed"
            if (folder / "started.json").exists()
            else "awaiting_owner_review",
        }
    _private(path, directory=False)
    with path.open() as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError("Invalid receipt.")
    receipt = json.loads(raw)
    request_file = folder / "request.json"
    _private(request_file, directory=False)
    request = json.loads(request_file.read_text())
    body = {
        "model": request["model"],
        "messages": [{"role": "user", "content": request["prompt"]}],
        "max_tokens": 128,
        "provider": {
            "allow_fallbacks": False,
            "max_price": {"prompt": 0, "completion": 0, "request": 0},
        },
    }
    expected_hash = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    if (
        set(receipt)
        != {"request_id", "state", "model", "generation", "cost_microusd", "answer", "request_hash"}
        or receipt["request_id"] != request_id
        or receipt["state"] != "settled"
        or receipt["model"] not in MODELS
        or receipt["model"] != request["model"]
        or receipt["request_hash"] != expected_hash
        or request["id"] != request_id
        or type(receipt["cost_microusd"]) is not int
        or receipt["cost_microusd"] != 0
        or not isinstance(receipt["generation"], str)
        or not re.fullmatch("gen-[A-Za-z0-9-]{1,96}", receipt["generation"])
        or not isinstance(receipt["answer"], str)
        or "sk-" in receipt["answer"]
    ):
        raise ValueError("Invalid receipt.")
    return receipt


def run(args: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="kiros vault",
        description="Submit one owner-reviewed free-model request through 4AllPass.",
    )
    actions = parser.add_subparsers(dest="action", required=True)
    request = actions.add_parser("request", help="Read prompt from stdin; await vault review.")
    request.add_argument("--model", required=True, choices=MODELS)
    read = actions.add_parser("status", help="Read an existing request receipt; no dispatch.")
    read.add_argument("request_id")
    parsed = parser.parse_args(args)
    try:
        if parsed.action == "request":
            prompt = sys.stdin.read(4097)
            result = submit(_root(), make_request(parsed.model, prompt))
        else:
            result = status(_root(), parsed.request_id)
    except (OSError, ValueError, UnicodeError, KeyError, TypeError):
        print("Private owner gate or receipt unavailable. Nothing was retried.", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True))
    return 0
