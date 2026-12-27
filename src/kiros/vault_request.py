"""Owner-reviewed vault request envelope; no provider dispatch or key access."""
from __future__ import annotations

import argparse
import json
import sys
import uuid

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


def run(args: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="kiros vault-request",
        description="Create an unapproved request envelope; never dispatches a model call.",
    )
    parser.add_argument("--model", required=True, choices=MODELS)
    parsed = parser.parse_args(args)
    prompt = sys.stdin.read(4097)
    try:
        request = make_request(parsed.model, prompt)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(request, ensure_ascii=False))
    return 0
