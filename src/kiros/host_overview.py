"""Read-only host overview: which saved profile has which owned session.

The answer for a profile is one of four states, derived only from the saved
workspace and the session registry (never from a draft, a layout slot or a name):

``free``      no record of any holder may belong to the profile.
``running``   one record whose team, pid and generation are all verified.
``starting``  one record that reserves the profile before its process is reported.
``unknown``   anything that cannot be attributed or verified. Unknown is never free.

Nothing here writes, starts, stops or reconciles a session. It runs on macOS and
Linux; the process age comes from ``ps -o etime=``, which both provide.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import time

from kiros import host, host_origin, host_session
from kiros.errors import KirosError
from kiros.text import visible

STATES = ("free", "running", "starting", "unknown")
RESERVING = {"starting", "launching"}
# The process must be as old as its record says, in both directions: an older
# process predates the record and a younger one replaced it (pid reuse).
AGE_TOLERANCE = 5.0
MAX_PID = 2**31 - 1
# The local session identity ``<cli>#<n>``, as KiraBridge issues it.
SESSION_ID = re.compile(r"[a-z][a-z0-9_-]{0,40}#[1-9][0-9]{0,6}")
_ETIME = re.compile(r"(?:(?:(\d+)-)?(\d+):)?(\d+):(\d+)")


def process_age(pid: int) -> float | None:
    """Seconds the process has lived, or None when it cannot be read."""
    try:
        done = subprocess.run(
            ["ps", "-o", "etime=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env={"LC_ALL": "C", "PATH": "/bin:/usr/bin"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = _ETIME.fullmatch(done.stdout.strip()) if done.returncode == 0 else None
    if match is None:
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return float(((days * 24 + hours) * 60 + minutes) * 60 + seconds)


def _positive_pid(value: object) -> bool:
    return type(value) is int and 0 < value <= MAX_PID


def _finite(value: object) -> bool:
    return type(value) in {int, float} and math.isfinite(value)


def defective(record: object) -> bool:
    """A row that cannot even be read as a session record."""
    return (
        not isinstance(record, dict)
        or not isinstance(record.get("id"), str)
        or not record["id"]
        or record.get("cli") not in host.CLIS
        or not isinstance(record.get("state"), str)
    )


def _session(record: dict) -> dict:
    """Only well-typed values leave this module, so JSON output stays valid."""

    def text(key):
        value = record.get(key)
        return value if isinstance(value, str) else None

    pid = record.get("pid")
    started = record.get("started")
    return {
        "id": text("id"),
        "owner": text("owner"),
        "state": text("state"),
        "pid": pid if type(pid) is int else None,
        "generation": text("generation"),
        "bridge_session": text("bridge_session"),
        "detached": record.get("detached") if type(record.get("detached")) is bool else None,
        "started": started if _finite(started) else None,
    }


def _separate_local_sessions(left: dict, right: dict) -> bool:
    """Command sessions number their ids per team, so two teams may both own
    ``codex#1``. A session KiraBridge issued is unique across every team."""
    return (
        left.get("bridge_session") is None
        and right.get("bridge_session") is None
        and isinstance(left.get("team_id"), str)
        and isinstance(right.get("team_id"), str)
        and not host_session.same_workspace_id(left["team_id"], right["team_id"])
    )


def identity_problem(record: dict, others: list) -> str | None:
    """A contradiction between a record's CLI, id and bridge session, or a
    second live record that claims the same identity."""
    ident, bridge = record.get("id"), record.get("bridge_session")
    if (
        not isinstance(ident, str)
        or SESSION_ID.fullmatch(ident) is None
        or ident.split("#", 1)[0] != record.get("cli")
    ):
        return "identity_invalid"
    # KirOS and KiraBridge register a session under its own id. A pidless
    # command session carries no bridge session at all. Nothing else is valid.
    if bridge is not None and bridge != ident:
        return "identity_conflict"
    for other in others:
        if other is record or not isinstance(other, dict):
            continue
        if other.get("bridge_session") == ident:
            return "identity_duplicate"
        if other.get("id") == ident and not _separate_local_sessions(record, other):
            return "identity_duplicate"
    return None


def _verify(record: dict, others: list, *, alive, age, now) -> tuple[str, str | None]:
    """State and reason for one non-ended record of an attributed profile."""
    state = record.get("state")
    if record.get("owner") not in host_session.OWNERS:
        return "unknown", "owner_invalid"
    if (problem := identity_problem(record, others)) is not None:
        return "unknown", problem
    if state in RESERVING:
        return "starting", None
    if state != "running":
        return "unknown", "state_unrecognized"
    pid, generation = record.get("pid"), record.get("generation")
    if not _positive_pid(pid):
        return "unknown", "pid_missing"
    if not isinstance(generation, str) or not generation:
        return "unknown", "generation_missing"
    owner = record.get("owner")
    if owner == "python" and not generation.startswith(f"{pid}-"):
        return "unknown", "generation_mismatch"
    try:
        present = alive(pid)
    except (OSError, OverflowError, ValueError):
        return "unknown", "pid_unreadable"
    if not present:
        # Only this host can prove its own child is gone. A foreign holder may
        # live in a namespace this probe cannot see.
        return ("free", "pid_gone") if owner == "python" else ("unknown", "pid_gone_foreign")
    started = record.get("started")
    if not _finite(started) or not _finite(now):
        return "unknown", "pid_identity_unverified"
    expected = now - started
    if expected < -AGE_TOLERANCE:
        return "unknown", "start_in_future"
    try:
        observed = age(pid)
    except (OSError, ValueError, OverflowError):
        observed = None
    if not _finite(observed) or observed < 0:
        return "unknown", "pid_identity_unverified"
    if abs(observed - expected) > AGE_TOLERANCE:
        return "unknown", "pid_age_mismatch"
    return "running", None


def _attributed(record: dict, team: dict, member: dict) -> bool:
    return host_session.same_workspace_id(
        record.get("team_id"), team["id"]
    ) and host_session.same_workspace_id(record.get("member_id"), member["id"])


def _may_belong(record: dict, team: dict, member: dict) -> bool:
    """A record that names no usable team or member could be anyone's of that CLI."""
    if record.get("cli") != member["cli"]:
        return False
    team_id, member_id = record.get("team_id"), record.get("member_id")
    if not isinstance(team_id, str) or not team_id:
        return True
    if not host_session.same_workspace_id(team_id, team["id"]):
        return False
    return not isinstance(member_id, str) or not member_id


def profile_state(team: dict, member: dict, records: list, *, alive, age, now) -> dict:
    live = [r for r in records if not isinstance(r, dict) or r.get("state") != "ended"]
    own = [r for r in live if isinstance(r, dict) and _attributed(r, team, member)]
    loose = [
        r for r in live if isinstance(r, dict) and r not in own and _may_belong(r, team, member)
    ]
    state, reason, session = "free", None, None
    if any(defective(r) for r in live):
        state, reason = "unknown", "defective_record"
    elif len(own) > 1:
        state, reason = "unknown", "multiple_sessions"
    elif own and own[0].get("cli") != member["cli"]:
        state, reason = "unknown", "cli_mismatch"
        session = _session(own[0])
    elif own:
        state, reason = _verify(own[0], live, alive=alive, age=age, now=now)
        session = _session(own[0])
    if state in {"free", "starting", "running"} and loose:
        # Never report free (or a clean single session) beside a record that
        # might be the same profile.
        state, reason = "unknown", "unattributed_record"
    if state == "free":
        reason, session = None, None
    if session is not None:
        binding = host_origin.assess(own[0], team, running=state == "running")
        session["binding"] = binding
        if binding["changed"] and state == "running":
            state, reason = "unknown", "origin_changed"
    return {
        "member_id": member["id"],
        "name": member.get("name", ""),
        "cli": member["cli"],
        "model": member.get("model"),
        "role": member.get("role"),
        "state": state,
        "reason": reason,
        "session": session,
    }


def _orphans(workspace: dict, records: list) -> list[dict]:
    """Live records that match no saved profile at all."""
    known = [(team, member) for team in workspace["teams"] for member in team["members"]]
    rows = []
    for record in records:
        if not isinstance(record, dict):
            rows.append({**_session({}), "cli": None, "state": "unknown"})
            continue
        if record.get("state") == "ended":
            continue
        if any(_attributed(record, team, member) for team, member in known):
            continue
        rows.append(
            {
                **_session(record),
                "cli": record.get("cli"),
                "state": "unknown",
                "binding": host_origin.assess(record),
            }
        )
    return rows


def read_registry_strict() -> list:
    """The registry as written. Anything but a JSON list is unreadable here,
    where the shared reader would quietly treat it as empty."""
    path = host_session.registry_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        raise KirosError("host.registry_unreadable") from None
    if not isinstance(data, list):
        raise KirosError("host.registry_unreadable")
    return data


def collect(
    workspace: dict,
    teams: list[dict] | None = None,
    *,
    records: list | None = None,
    alive=host_session.pid_alive,
    age=process_age,
    now: float | None = None,
) -> dict:
    """Overview of the given teams (default: all). Never writes."""
    unreadable = False
    if records is None:
        try:
            records = read_registry_strict()
        except KirosError:
            records, unreadable = [], True
    now = time.time() if now is None else now
    selected = workspace["teams"] if teams is None else teams
    result = []
    for team in selected:
        profiles = []
        for member in team["members"]:
            if unreadable:
                row = profile_state(team, member, [], alive=alive, age=age, now=now)
                row.update(state="unknown", reason="registry_unreadable")
            else:
                row = profile_state(team, member, records, alive=alive, age=age, now=now)
            profiles.append(row)
        result.append(
            {
                "id": team["id"],
                "name": team["name"],
                "bridge_team_id": team.get("bridgeTeamID"),
                "thread_id": team.get("threadID")
                if isinstance(team.get("threadID"), str)
                else None,
                "profiles": profiles,
            }
        )
    return {
        "teams": result,
        "unattributed": [] if unreadable else _orphans(workspace, records),
        "registry": "unreadable" if unreadable else "ok",
    }


def _identifier(value):
    return visible(value).replace("\n", "\\n").replace("\t", "\\t")


def _binding_text(session):
    info = session.get("binding")
    if not info:
        return ""
    origin = info["origin"]
    detail = f"  binding={info['status']} live=unknown"
    if origin:
        for field in host_origin.FIELDS:
            value = origin.get(field)
            detail += f"  start.{field}={_identifier(value) if value else '?'}"
    if info["changed"]:
        detail += "  changed=" + ",".join(info["changed"])
    return detail


def render(data: dict, unknown: str, empty: str) -> list[str]:
    lines = []
    for team in data["teams"]:
        link = (
            f"  configured.bridge={visible(team['bridge_team_id'])}"
            if team["bridge_team_id"]
            else ""
        )
        if team.get("thread_id"):
            link += f"  configured.thread={_identifier(team['thread_id'])}"
        lines.append(f"{visible(team['name'])}  {team['id']}{link}")
        if not team["profiles"]:
            lines.append("  " + empty)
        for row in team["profiles"]:
            session = row["session"] or {}
            detail = ""
            if session:
                detail = (
                    f"  {visible(str(session.get('id')))}  pid={session.get('pid')}"
                    f"  generation={visible(str(session.get('generation')))}"
                )
            detail += _binding_text(session)
            reason = f" ({row['reason']})" if row["reason"] else ""
            label = visible(row["name"] or row["cli"])
            state = row["state"].upper() if row["state"] == "unknown" else row["state"]
            lines.append(f"  {row['member_id']}  {label}  {row['cli']}  {state}{reason}{detail}")
    for record in data["unattributed"]:
        lines.append(
            f"{unknown}: {visible(str(record.get('id')))}  cli={visible(str(record.get('cli')))}"
            f"  pid={record.get('pid')}  generation={visible(str(record.get('generation')))}"
            + _binding_text(record)
        )
    if data["registry"] != "ok":
        lines.append(f"{unknown}: registry")
    return lines
