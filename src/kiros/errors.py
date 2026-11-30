"""The one KirOS error type: a catalog key, rendered in the active language."""

from __future__ import annotations

from kiros.i18n import t


class KirosError(Exception):
    """A safe-to-display CLI error without provider payloads or credentials."""

    def __init__(self, key: str, /, **kw: object) -> None:
        super().__init__(key)
        self.key = key
        self.kw = kw

    def __str__(self) -> str:
        return t(self.key, **self.kw)
