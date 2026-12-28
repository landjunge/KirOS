"""One dedicated KirOS worker on the shared, generation-fenced PTY host."""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from kiros import host, host_commands, host_origin, host_session
from kiros.errors import KirosError


def resolve(team_id: str, member_id: str) -> tuple[dict, dict]:
    """Accept immutable IDs only. A CLI name, display name or old pane is not a route."""
    same = host_session.same_workspace_id
    teams = [t for t in host.load()["teams"] if same(t["id"], team_id)]
    if len(teams) != 1:
        raise KirosError("host.session_conflict")
    team = teams[0]
    members = [m for m in team["members"] if same(m["id"], member_id)]
    if len(members) != 1:
        raise KirosError("host.session_conflict")
    member = members[0]
    # RC110 treats an absent executionHost as local. A remote profile may
    # never be converted to a local one by changing its label during launch.
    if "executionHost" in member and (sys.platform != "darwin" or member["executionHost"] != "mac"):
        raise KirosError("host.worker_remote")
    if member["cli"] != "kiros" or member["role"] != "worker":
        raise KirosError("host.session_conflict")
    return team, member


def _origin(team, member, work_id, generation):
    if (
        not isinstance(work_id, str)
        or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.:-]{0,127}", work_id)
        or type(generation) is not int
        or generation < 1
    ):
        raise KirosError("host.session_invalid")
    return {
        **host_origin.snapshot(team, member),
        "work_id": work_id,
        "work_generation": generation,
        "model": member.get("model"),
    }


def _args(origin):
    return ["worker", "serve", origin["work_id"], "--generation", str(origin["work_generation"])]


def worker_command(command, env, origin, session_id):
    """Keep the gateway's verified CLI/model/profile. Pass identity only via its environment."""
    if len(command) % 2 != 1:
        raise KirosError("host.prepare_failed")
    # Running in a project directory must not import a project-local CLI or plugins.
    for key in ("PYTHONHOME", "PYTHONPATH", "PYTHONINSPECT"):
        env.pop(key, None)
    env.update(PYTHONNOUSERSITE="1", PYTHONSAFEPATH="1")
    options = dict(zip(command[1::2], command[2::2], strict=True))
    credential = env.get("KIRABRIDGE_SESSION_FILE")
    if (
        not credential
        or options.pop("--session-file", None) != credential
        or Path(credential).name != session_id.replace("#", "-") + ".json"
        or options.get("--model") != origin["model"]
        or set(options) - {"--model", "--api"}
    ):
        raise KirosError("host.identity")
    return [command[0], *_args(origin), *(s for pair in options.items() for s in pair)]


def _active(team_id, member_id):
    same = host_session.same_workspace_id
    rows = [
        r
        for r in host_session.read_registry(private=True)
        if r.get("state") != "ended"
        and same(r.get("team_id"), team_id)
        and same(r.get("member_id"), member_id)
    ]
    if len(rows) > 1:
        raise KirosError("host.session_conflict")
    return rows[0] if rows else None


def _request(record, origin, *, stop=False):
    if (
        not record
        or record.get("owner") != "python"
        or record.get("cli") != "kiros"
        or record.get("state") != "running"
        or not record.get("generation")
        or type(record.get("pid")) is not int
        or record["pid"] < 1
        or not re.fullmatch(r"kiros#[1-9][0-9]{0,6}", record["id"])
        or record.get("bridge_session") != record["id"]
        or record.get("origin") != {**origin, "generation": record["generation"]}
        or not isinstance(record.get("command"), list)
        or record["command"][1:6] != _args(origin)
        or not record.get("cwd")
    ):
        raise KirosError("host.session_conflict")
    keys = (
        "id",
        "team_id",
        "member_id",
        "generation",
        "pid",
        "origin",
        "command",
        "cwd",
        "owner",
        "bridge_session",
        "cli",
    )
    expected = {key: record[key] for key in keys}
    payload = {"action": "stop_direct", "expected": expected} if stop else {"action": "status"}
    try:
        result = host_session.client_request(
            record["id"],
            payload,
            max_response_bytes=65536,
            timeout=2 * host_session.END_TIMEOUT + 2 if stop else 2,
        )
    except OSError:
        raise KirosError("host.session_conflict") from None
    if (
        not isinstance(result, dict)
        or result.get("state") != ("ended" if stop else "running")
        or any(result.get(key) != value for key, value in expected.items())
    ):
        raise KirosError("host.session_conflict")
    return {
        "session_id": result["id"],
        "host_generation": result["generation"],
        "pid": result["pid"],
        "state": result["state"],
        "work_id": origin["work_id"],
        "generation": origin["work_generation"],
        "cwd": result["cwd"],
    }


def launch(team_id, member_id, cwd, work_id, generation):
    """Launch only the fixed worker entry point, never a supplied shell or a terminal paste."""
    team, member = resolve(team_id, member_id)
    origin = _origin(team, member, work_id, generation)
    cwd = os.path.realpath(cwd)
    record = _active(team_id, member_id)
    if not record:
        attempt = {
            "origin": origin,
            "reservation_id": uuid4().hex,
            "team_id": team["id"],
            "member_id": member["id"],
            "cli": "kiros",
            "direct_worker": True,
        }
        try:
            record = host_commands._launch(
                SimpleNamespace(command=None, workdir=cwd), team, member, attempt
            )
        except BaseException as exc:
            host_commands._cancel_start(attempt)
            if isinstance(exc, OSError):
                raise KirosError("host.prepare_failed") from None
            raise
    if record.get("cwd") != cwd:
        raise KirosError("host.session_conflict")
    return _request(record, origin)


def status(team_id, member_id, work_id, generation):
    return _request(
        _active(team_id, member_id), _origin(*resolve(team_id, member_id), work_id, generation)
    )


def stop(team_id, member_id, work_id, generation, session_id, host_generation):
    record = _active(team_id, member_id)
    if not record or record["id"] != session_id or record.get("generation") != host_generation:
        raise KirosError("host.session_conflict")
    return _request(record, _origin(*resolve(team_id, member_id), work_id, generation), stop=True)


def confirm_child(team_id, member_id, work_id, generation):
    """The PTY child may execute just before the supervisor publishes its socket."""
    from kiros.cli import SESSION_ENVIRONMENT, _session_name

    path = os.environ.get(SESSION_ENVIRONMENT)
    identity = _session_name(path) if path else None
    if not identity or not os.isatty(0) or os.tcgetpgrp(0) != os.getpid():
        raise KirosError("host.identity")
    deadline = time.monotonic() + host_commands.SUPERVISOR_START_TIMEOUT
    while True:
        record = _active(team_id, member_id)
        if not record or record["id"] != identity:
            raise KirosError("host.identity")
        if record.get("state") == "running" and host_session.socket_path(identity).exists():
            break
        if time.monotonic() >= deadline:
            raise KirosError("host.start_timeout", session=identity)
        time.sleep(0.05)
    if record.get("pid") != os.getpid() or record.get("cwd") != os.getcwd():
        raise KirosError("host.identity")
    return _request(record, _origin(*resolve(team_id, member_id), work_id, generation))


def finish(session) -> bool:
    """One revocation attempt, only for this issued, ended worker. Keep the host history."""
    try:
        from kirabridge.kiros_api import load_bridge_config

        if (
            session.running
            or session.cli != "kiros"
            or session.owner != "python"
            or session.id != session.bridge_session
            or not (session.origin or {}).get("work_id")
            or not any(
                row.get("state") == "ended"
                and host_session._same_process(row, session)
                and row.get("origin") == session.origin
                for row in host_session.read_registry(private=True)
            )
        ):
            return False
        return host_commands._end_issued(load_bridge_config(), session.id)
    except Exception:
        # Never include daemon payloads or credentials in the supervisor log.
        return False


def bind_process(session, issued):
    """Match KiraBridge's kernel identity for an owned child before publication."""
    from kirabridge.process_lifecycle import process_generation

    if (
        session.owner != "python"
        or session.id != session.bridge_session
        or session.cli != "kiros"
        or not session.origin
        or not session.origin.get("work_id")
        or session.command[1:6] != _args(session.origin)
    ):
        raise KirosError("host.identity")
    identity = process_generation(session.pid)
    if not identity or identity["pid"] != session.pid or not session.poll():
        raise KirosError("host.identity")
    session.generation = f"{identity['boot']}:{identity['pid']}:{identity['birth']}"
    session.origin["generation"] = session.generation
    session.owner_confirmed = issued is True
