"""Resolve a previously issued private KiraBridge identity; never create a new grant."""

import asyncio
import json
import os
from pathlib import Path

from kirabridge.roles import RoleProfilesConfig, housekeeper_assignment

from kiros import coordinator as c

work = Path.home() / ".local/state/kiros/hausmeister-490"


def verify():
    os.chdir(work)
    os.umask(0o077)
    binding = json.loads((work / "binding.json").read_text())
    os.environ[c.SESSION_ENVIRONMENT] = binding["file"]
    who = asyncio.run(c.call("session_whoami", {}))
    if who.get("principal") != "local" or who.get("session") != binding["session"]:
        raise RuntimeError("session")
    roles = RoleProfilesConfig(housekeeper=dict(principal="local", session_id=binding["session"]))
    return housekeeper_assignment(roles, "local", who["session"])
