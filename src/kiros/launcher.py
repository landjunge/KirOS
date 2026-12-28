"""Console entry point. ``kiros --version`` answers without loading KiraBridge.

KiraBridge probes every CLI with ``--version`` under a short timeout; importing the
KiraBridge facade takes about a second, so the version answer must not wait for it.
"""

from __future__ import annotations

import sys

from kiros import __version__


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["--version"]:
        print(f"kiros {__version__}")
        return 0
    if args and args[0] == "account":
        from kiros.accounts import run

        return run(args[1:])
    if args and args[0] == "worker":
        from kiros.direct import run

        return run(args[1:])
    if args and args[0] == "vault":
        from kiros.vault_request import run

        return run(args[1:])
    from kiros.cli import main as run

    return run(argv)
