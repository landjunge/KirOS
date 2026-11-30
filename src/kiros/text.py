"""Showing untrusted text in a terminal."""

from __future__ import annotations

import unicodedata


def visible(text: str) -> str:
    """Escape control and format characters so a terminal shows exactly the text."""
    return "".join(
        ch
        if ch in "\n\t" or unicodedata.category(ch) not in {"Cc", "Cf", "Zl", "Zp"}
        else f"\\u{ord(ch):04x}"
        for ch in text
    )
