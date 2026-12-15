"""Verify and save a speech result expressly requested by the CLI operator."""

import base64
import hashlib
import os
import tempfile
from contextlib import suppress
from pathlib import Path

from kiros.errors import KirosError


def destination(value: str) -> Path:
    try:
        path = Path(value).expanduser().absolute()
        if path.suffix.lower() != ".mp3" or not path.parent.is_dir() or os.path.lexists(path):
            raise KirosError("speech.destination")
    except (OSError, RuntimeError, ValueError):
        raise KirosError("speech.destination") from None
    return path


def save(path: Path, result: dict, evidence: dict) -> None:
    encoded = result.get("audio_b64")
    if (
        evidence.get("mime_type") != "audio/mpeg"
        or not isinstance(encoded, str)
        or len(encoded) > 700_000
        or result.get("output_truncated")
        or result.get("success") is False
    ):
        raise KirosError("speech.unconfirmed")
    try:
        audio = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise KirosError("speech.unconfirmed") from None
    if (
        not audio
        or evidence.get("audio_bytes") != len(audio)
        or evidence.get("audio_sha256") != hashlib.sha256(audio).hexdigest()
    ):
        raise KirosError("speech.unconfirmed")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(audio)
        os.link(temporary, path)
    except OSError:
        raise KirosError("speech.destination") from None
    finally:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
