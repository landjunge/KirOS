"""Detached supervisor entry: keep one hosted CLI session alive across CLI calls.

The calling ``kiros host session start`` spawns this module detached and writes a
JSON launch spec to its stdin. The supervisor owns the PTY and serves the session
socket until the child exits or a client stops it.
"""

from __future__ import annotations

import json
import sys

from kiros.host_session import supervisor_main


def main(argv: list[str] | None = None) -> int:
    spec = json.load(sys.stdin)
    return supervisor_main(spec["record"], spec["command"], spec["cwd"], spec["env"])


if __name__ == "__main__":
    raise SystemExit(main())
