"""``kiros host``: manage saved teams, profiles, layouts and owned CLI sessions.

The workspace document is shared with the native Family surface. Team, member and
layout actions edit that document. Linux starts an owned CLI process in a PTY
whose identity survives layout and team changes. On macOS new sessions start
in the visible KirOS workspace. The gateway issues the normal CLI identity.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path
from sys import platform
from uuid import uuid4

from kirabridge.bridge_core.models import BridgeError

from kiros import host, host_origin, host_session
from kiros.errors import KirosError
from kiros.i18n import t

SUPERVISOR_START_TIMEOUT = 8.0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kiros host", description=t("host.description"))
    groups = parser.add_subparsers(dest="group", required=True)

    team = groups.add_parser("team", help=t("host.team.description")).add_subparsers(
        dest="action", required=True
    )
    listing = team.add_parser("list", help=t("host.team.list"))
    listing.add_argument("--json", action="store_true")
    create = team.add_parser("create", help=t("host.team.create"))
    create.add_argument("name")
    create.add_argument("--thread", default=None)
    create.add_argument("--bridge-team", default=None)
    edit = team.add_parser("edit", help=t("host.team.edit"))
    edit.add_argument("team")
    edit.add_argument("--name", default=None)
    edit.add_argument("--thread", default=None)
    edit.add_argument("--bridge-team", default=None)
    delete = team.add_parser("delete", help=t("host.team.delete"))
    delete.add_argument("team")
    select = team.add_parser("select", help=t("host.team.select"))
    select.add_argument("team")

    member = groups.add_parser("member", help=t("host.member.description")).add_subparsers(
        dest="action", required=True
    )
    add = member.add_parser("add", help=t("host.member.add"))
    add.add_argument("team")
    add.add_argument("--cli", required=True, choices=host.CLIS)
    add.add_argument("--model", default=None)
    add.add_argument("--role", default="worker", help=t("host.member.role_help"))
    add.add_argument("--name", default="")
    roles = member.add_parser("roles", help=t("host.member.roles"))
    roles.add_argument("--json", action="store_true")
    roles.add_argument("--bridge-config", help=t("coord.help.config"))
    mlist = member.add_parser("list", help=t("host.member.list"))
    mlist.add_argument("team")
    mlist.add_argument("--json", action="store_true")
    remove = member.add_parser("remove", help=t("host.member.remove"))
    remove.add_argument("team")
    remove.add_argument("member")

    overview = groups.add_parser("overview", help=t("host.overview"))
    overview.add_argument("team", nargs="?")
    overview.add_argument("--json", action="store_true")
    overview.set_defaults(action="show")

    layout = groups.add_parser("layout", help=t("host.layout.description")).add_subparsers(
        dest="action", required=True
    )
    show = layout.add_parser("show", help=t("host.layout.show"))
    show.add_argument("team")
    show.add_argument("--json", action="store_true")
    mode = layout.add_parser("mode", help=t("host.layout.mode"))
    mode.add_argument("team")
    mode.add_argument("mode", choices=host.MODES)
    lselect = layout.add_parser("select", help=t("host.layout.select"))
    lselect.add_argument("team")
    lselect.add_argument("pane")
    resize = layout.add_parser("resize", help=t("host.layout.resize"))
    resize.add_argument("team")
    resize.add_argument("pane")
    resize.add_argument("--weight", type=float, default=None)
    resize.add_argument("--frame", default=None, help="x,y,width,height (free mode)")
    maximize = layout.add_parser("maximize", help=t("host.layout.maximize"))
    maximize.add_argument("team")
    maximize.add_argument("pane", help="pane id or 'none'")

    session = groups.add_parser("session", help=t("host.session.description")).add_subparsers(
        dest="action", required=True
    )
    start = session.add_parser("start", help=t("host.session.start"))
    start.add_argument("team")
    start.add_argument("member")
    start.add_argument("--pane", default=None, metavar="PANE_ID")
    start.add_argument("--workdir", default=None)
    start.add_argument("--command", default=None, help="explicit command to host (shlex)")
    slist = session.add_parser("list", help=t("host.session.list"))
    slist.add_argument("team", nargs="?")
    slist.add_argument("--json", action="store_true")
    for action in ("read", "write", "resize", "detach", "attach", "stop", "status"):
        sub = session.add_parser(action, help=t(f"host.session.{action}"))
        sub.add_argument("session")
        if action == "read":
            sub.add_argument("--tail", type=int, default=4096)
        if action == "write":
            sub.add_argument("text", nargs="+")
        if action == "resize":
            sub.add_argument("--rows", type=int, required=True)
            sub.add_argument("--cols", type=int, required=True)
    register = session.add_parser("register", help=t("host.session.register"))
    register.add_argument("--id", required=True)
    register.add_argument("--cli", required=True, choices=host.CLIS)
    register.add_argument("--team", required=True)
    register.add_argument("--member", required=True)
    register.add_argument("--owner", default="swift", choices=host_session.OWNERS)
    register.add_argument("--pid", type=int, default=None)
    register.add_argument("--generation", default=None)
    register.add_argument("--bridge-session", default=None)
    unregister = session.add_parser("unregister", help=t("host.session.unregister"))
    unregister.add_argument("session")
    return parser


def _team(workspace: dict, ref: str, *, unique=False) -> dict:
    matches = [
        team
        for team in workspace["teams"]
        if host_session.same_workspace_id(team["id"], ref) or team["name"] == ref
    ]
    if not matches:
        raise KirosError("host.team_unknown", team=ref)
    if unique and len(matches) != 1:
        raise KirosError("host.session_conflict")
    return matches[0]


def _member(team: dict, ref: str, *, unique=False) -> dict:
    matches = [
        m
        for m in team["members"]
        if host_session.same_workspace_id(m["id"], ref) or ref in (m["name"], m["cli"])
    ]
    if not matches:
        raise KirosError("host.member_unknown", member=ref)
    if unique and len(matches) != 1:
        raise KirosError("host.session_conflict")
    return matches[0]


def _pane(team: dict, ref: str) -> dict:
    for pane in team["layout"]["panes"]:
        if pane["id"] == ref:
            return pane
    raise KirosError("host.pane_unknown", pane=ref)


def _print(payload: dict | list, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif isinstance(payload, list):
        for line in payload:
            print(line)
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def _tracked_gateway(attempt, cli):
    """Observe issuance only for a host launch that owns a reservation."""
    try:
        from kirabridge.kiros_workspace import daemon
        from kirabridge.session_identity import SESSION_ID, credential_path
    except ImportError:
        raise KirosError("host.prepare_failed") from None

    async def gateway(tool, arguments, config):
        if tool == "session_issue":
            attempt["issuing"] = True
        result = await daemon(tool, arguments, config)
        if tool == "session_issue":
            identity = result.get("session")
            if (
                not isinstance(identity, str)
                or not SESSION_ID.fullmatch(identity)
                or identity.split("#", 1)[0] != cli
                or result.get("principal") != cli
                or result.get("file") != str(credential_path(config.data_dir, identity))
            ):
                raise KirosError("host.identity")
            attempt["issued"] = identity
        if tool == "session_end" and _ended(result, arguments["session_id"]):
            attempt["issuing"] = False
        return result

    return gateway


def _prepare(
    team: dict, member: dict, workdir: str | None
) -> tuple[list[str], str, dict, str | None]:
    """Resolve the launch command. Overridden in tests; real use goes via KiraBridge.

    The gateway issues the canonical session identity and records it in the shared
    host registry (owner ``python`` here); the supervisor then reports its pid.
    """
    import asyncio
    from uuid import UUID

    from kirabridge.kiros_api import load_bridge_config

    try:
        from kirabridge.kiros_workspace import prepare
    except ImportError:
        raise KirosError("host.prepare_failed") from None

    config = load_bridge_config()
    attempt = host_session.launch_attempt.get()
    options = {}
    if attempt is not None:
        attempt["config"] = config
        options["call"] = _tracked_gateway(attempt, member["cli"])

    bundled = str(Path(sys.executable).parent / "kiros")
    prepared = asyncio.run(
        prepare(
            member["cli"],
            member.get("model"),
            UUID(team["id"]),
            bundled,
            config,
            team_id=team.get("bridgeTeamID"),
            member_id=member["id"],
            owner="python",
            **options,
        )
    )
    command = [prepared["executable"], *prepared["arguments"]]
    cwd = workdir or prepared["directory"]
    env = {**os.environ, **prepared.get("environment", {})}
    return command, cwd, env, prepared.get("session")


def _spawn_supervisor(record: dict, command: list[str], cwd: str, env: dict) -> None:
    spec = json.dumps({"record": record, "command": command, "cwd": cwd, "env": env})
    err_path = host_session.err_log_path(record["id"])
    err_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(err_path, "ab", buffering=0) as err_handle:
        process = subprocess.Popen(
            [sys.executable, "-I", "-B", "-m", "kiros.host_supervisor"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=err_handle,
            start_new_session=True,
        )
    assert process.stdin is not None
    process.stdin.write(spec.encode())
    process.stdin.close()


def _ended(result, session_id):
    return (
        isinstance(result, dict)
        and result.get("session") == session_id
        and result.get("ended") is True
    )


def _end_issued(config, session_id):
    import asyncio

    from kirabridge.kiros_workspace import daemon

    # end() also unregisters by ID alone. Keep registry changes conditional.
    result = asyncio.run(daemon("session_end", {"session_id": session_id}, config))
    return _ended(result, session_id)


def _reserve_issued(attempt, session_id):
    return host_session.claim_external(
        {
            "id": session_id,
            "cli": attempt["cli"],
            "team_id": attempt["team_id"],
            "member_id": attempt["member_id"],
            "owner": "python",
            "state": "starting",
        }
    )


def _cancel_start(attempt):
    record = attempt.get("record")
    if record is None and attempt.get("issuing") and attempt.get("issued"):
        # The gateway may time out between issue and registration. Reserve
        # only this verified ID, never an incumbent returned by the claim.
        token = host_session.launch_attempt.set(attempt)
        try:
            _reserve_issued(attempt, attempt["issued"])
            record = attempt.get("record")
        finally:
            host_session.launch_attempt.reset(token)
    if record is None:
        if attempt.get("issuing"):
            # No verified registration. Never guess which credential to revoke.
            host_session.claim_external(
                {
                    "id": "pending-" + attempt["reservation_id"],
                    "team_id": attempt["team_id"],
                    "member_id": attempt["member_id"],
                    "cli": attempt["cli"],
                    "owner": "python",
                    "state": "unconfirmed",
                }
            )
        return
    if not host_session.transition_reservation(record, "starting", "unconfirmed"):
        return
    if record.get("bridge_session"):
        if attempt.get("issued") != record["id"]:
            return
        try:
            if not _end_issued(attempt["config"], record["id"]):
                return
        except Exception:
            # Unknown remote outcome: leave the local fence in place.
            return
    host_session.transition_reservation(record, "unconfirmed", "ended")


def _confirmed(record, team, pane_id):
    binding = host_origin.assess(record, team, requested_pane=pane_id)
    if binding["changed"] or (pane_id is not None and not (binding["origin"] or {}).get("pane_id")):
        raise KirosError("host.session_conflict")
    if record.get("state") != "running":
        raise KirosError("host.session_conflict")
    pid = record.get("pid")
    if record.get("owner") == "swift":
        if pid is None and record.get("owner_confirmed") is True:
            return record
        if type(pid) is int and pid > 0 and host_session.pid_alive(pid):
            return record
        raise KirosError("host.session_conflict")
    if (
        record.get("owner") != "python"
        or type(pid) is not int
        or pid <= 0
        or not record.get("generation")
    ):
        raise KirosError("host.session_conflict")
    try:
        status = host_session.client_request(record["id"], {"action": "status"})
    except (OSError, KirosError):
        raise KirosError("host.session_conflict") from None
    keys = (
        "id",
        "team_id",
        "member_id",
        "owner",
        "pid",
        "generation",
        "state",
        "bridge_session",
        "origin",
    )
    if (
        not isinstance(status, dict)
        or type(status.get("pid")) is not int
        or any(status.get(k) != record.get(k) for k in keys)
    ):
        raise KirosError("host.session_conflict")
    return record


def _start_session(args) -> dict:
    team = _team(host.load(), args.team, unique=True)
    member = _member(team, args.member, unique=True)
    pane_id = getattr(args, "pane", None)
    origin = host_origin.snapshot(team, member, pane_id)
    existing = host_session.find_active(host_session.read_registry(), team["id"], member["id"])
    if existing is not None:
        return _confirmed(existing, team, pane_id)
    if platform == "darwin":
        raise KirosError("host.session_visible_required")
    attempt = {
        "origin": origin,
        "reservation_id": uuid4().hex,
        "team_id": team["id"],
        "member_id": member["id"],
        "cli": member["cli"],
    }
    try:
        return _launch(args, team, member, attempt)
    except BaseException as exc:
        _cancel_start(attempt)
        if isinstance(exc, OSError):
            raise KirosError("host.prepare_failed") from None
        raise


def _launch(args, team, member, attempt):
    pane_id = getattr(args, "pane", None)
    if args.workdir is not None and not Path(args.workdir).is_dir():
        raise KirosError("host.workdir", path=args.workdir)
    if args.command:
        command = shlex.split(args.command)
        cwd = args.workdir or str(Path.cwd())
        env = dict(os.environ)
        with host_session._registry_lock():
            records = host_session.read_registry()
            existing = host_session.find_active(records, team["id"], member["id"])
            if existing is not None:
                return _confirmed(existing, team, pane_id)
            session_id = host_session.next_session_id(records, team["id"], member["cli"])
            record = {
                "id": session_id,
                "cli": member["cli"],
                "team_id": team["id"],
                "member_id": member["id"],
                "owner": "python",
                "bridge_session": None,
                "state": "starting",
                "pid": None,
                "generation": None,
                "detached": False,
                "started": time.time(),
                "ended": None,
                "command": command,
            }
            record["reservation_id"] = attempt["reservation_id"]
            record["origin"] = attempt["origin"].copy()
            attempt["record"] = record
            records.append(record)
            host_session.write_registry(records)
    else:
        token = host_session.launch_attempt.set(attempt)
        try:
            command, cwd, env, bridge_session = _prepare(team, member, args.workdir)
            if not bridge_session:
                raise KirosError("host.identity")
            record = attempt.get("record")
            if record is None:
                record = _reserve_issued(attempt, bridge_session)
            if record.get("reservation_id") != attempt["reservation_id"]:
                return _confirmed(record, team, pane_id)
            if (
                record["id"] != bridge_session
                or attempt.get("issued", bridge_session) != bridge_session
            ):
                raise KirosError("host.session_conflict")
            session_id = bridge_session
            if attempt.get("direct_worker"):
                from kiros.direct_pty import worker_command

                command = worker_command(command, env, attempt["origin"], session_id)
                record = {**record, "issued_worker": attempt.get("issued") == session_id}
            record = {**record, "command": command}
        except BridgeError as error:
            if error.code == "session_already_running":
                existing = host_session.find_active(
                    host_session.read_registry(), team["id"], member["id"]
                )
                if existing is not None:
                    return _confirmed(existing, team, pane_id)
                raise KirosError("host.session_conflict") from None
            raise KirosError("host.prepare_failed") from None
        finally:
            host_session.launch_attempt.reset(token)
    if not Path(cwd).is_dir():
        raise KirosError("host.workdir", path=cwd)
    _spawn_supervisor(record, command, cwd, env)
    deadline = time.monotonic() + SUPERVISOR_START_TIMEOUT
    while time.monotonic() < deadline:
        if host_session.socket_path(session_id).exists():
            current = host_session.find_active(
                host_session.read_registry(), team["id"], member["id"]
            )
            if (
                current
                and current["id"] == session_id
                and current.get("reservation_id") == attempt["reservation_id"]
                and current.get("state") == "running"
            ):
                return _confirmed(current, team, pane_id)
        time.sleep(0.1)
    raise KirosError("host.start_timeout", session=session_id)


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    try:
        return _dispatch(args)
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return 2


def _dispatch(args) -> int:
    group, action = args.group, args.action
    if group == "session":
        return _session(args)
    if group == "overview":
        from kiros import host_overview

        workspace = host.load()
        teams = [_team(workspace, args.team)] if args.team else None
        data = host_overview.collect(workspace, teams)
        if args.json:
            _print(data, True)
        else:
            lines = host_overview.render(data, t("host.overview.unknown"), t("host.overview.empty"))
            _print(lines or [t("host.overview.empty")], False)
        return 0
    if group == "team" and action == "list":
        with host.edit() as workspace:
            rows = [
                f"{team['id']}  {team['name']}  ({len(team['members'])} profiles)"
                for team in workspace["teams"]
            ]
            _print(rows if not args.json else workspace["teams"], args.json)
        return 0
    if group == "team" and action == "create":
        with host.edit() as workspace:
            team = host.create_team(
                workspace, args.name, thread_id=args.thread, bridge_team_id=args.bridge_team
            )
            print(team["id"])
        return 0
    if group == "team" and action == "edit":
        with host.edit() as workspace:
            team = _team(workspace, args.team)
            if args.name is not None:
                if not args.name.strip():
                    raise KirosError("host.team_name")
                team["name"] = args.name.strip()
            if args.thread is not None:
                team["threadID"] = None if args.thread == "none" else args.thread
            if args.bridge_team is not None:
                team["bridgeTeamID"] = None if args.bridge_team == "none" else args.bridge_team
        return 0
    if group == "team" and action == "delete":
        with host.edit() as workspace:
            host.delete_team(workspace, _team(workspace, args.team)["id"])
        return 0
    if group == "team" and action == "select":
        with host.edit() as workspace:
            workspace["selectedTeamID"] = _team(workspace, args.team)["id"]
        return 0
    if group == "member" and action == "roles":
        profiles = host.team_role_profiles(args.bridge_config)
        if args.json:
            ids = list(host.ROLES) if profiles is None else [p["id"] for p in profiles]
            _print({"selectable_role_ids": ids, "profiles": profiles}, True)
        elif profiles is None:
            print(t("host.roles_unknown", ids=", ".join(host.ROLES)))
        elif not profiles:
            print(t("host.roles_empty"))
        else:
            for profile in profiles:
                print(profile["id"])
                for field in host.ROLE_PROFILE_FIELDS:
                    print(f"  {field}  {json.dumps(profile[field], ensure_ascii=False)}")
        return 0
    if group == "member" and action == "add":
        with host.edit() as workspace:
            member = host.add_member(
                _team(workspace, args.team),
                args.cli,
                model=args.model,
                role=args.role,
                name=args.name,
            )
            print(member["id"])
        return 0
    if group == "member" and action == "list":
        with host.edit() as workspace:
            team = _team(workspace, args.team)
            rows = [
                f"{m['id']}  {m['cli']}  {m['role']}  {m['model'] or '-'}  {m['name']}"
                for m in team["members"]
            ]
            _print(rows if not args.json else team["members"], args.json)
        return 0
    if group == "member" and action == "remove":
        with host.edit() as workspace:
            team = _team(workspace, args.team)
            host.remove_member(team, _member(team, args.member)["id"])
        return 0
    if group == "layout" and action == "show":
        with host.edit() as workspace:
            team = _team(workspace, args.team)
            frames = host.pane_frames(team)
            if args.json:
                _print({"mode": team["layout"]["mode"], "panes": frames}, True)
            else:
                for frame in frames:
                    mark = "*" if frame["visible"] else " "
                    print(
                        f"{mark} {frame['paneID']}  x={frame['x']:.3f} y={frame['y']:.3f} "
                        f"w={frame['width']:.3f} h={frame['height']:.3f}"
                    )
        return 0
    if group == "layout" and action == "mode":
        with host.edit() as workspace:
            host.set_mode(_team(workspace, args.team), args.mode)
        return 0
    if group == "layout" and action == "select":
        with host.edit() as workspace:
            team = _team(workspace, args.team)
            host.select_pane(team, _pane(team, args.pane)["id"])
        return 0
    if group == "layout" and action == "resize":
        frame = None
        if args.frame:
            parts = [float(p) for p in args.frame.split(",")]
            if len(parts) != 4:
                raise KirosError("host.frame")
            frame = dict(zip(("x", "y", "width", "height"), parts, strict=True))
        with host.edit() as workspace:
            team = _team(workspace, args.team)
            host.resize_pane(team, _pane(team, args.pane)["id"], weight=args.weight, frame=frame)
        return 0
    if group == "layout" and action == "maximize":
        with host.edit() as workspace:
            team = _team(workspace, args.team)
            target = None if args.pane == "none" else _pane(team, args.pane)["id"]
            host.maximize(team, target)
        return 0
    raise KirosError("host.action")


def _session(args) -> int:
    action = args.action
    if action == "start":
        _print(_start_session(args), True)
        return 0
    if action == "list":
        records = host_session.reconcile()
        if args.team:
            team_id = _team(host.load(), args.team)["id"]
            records = [
                r for r in records if host_session.same_workspace_id(r.get("team_id"), team_id)
            ]
        if args.json:
            _print(records, True)
        else:
            for record in records:
                print(
                    f"{record['id']}  {record['state']}  owner={record.get('owner', 'python')}  "
                    f"pid={record.get('pid')}  detached={record.get('detached')}"
                )
            if not records:
                print(t("host.session.empty"))
        return 0
    if action == "register":
        with host.edit() as workspace:
            team = _team(workspace, args.team, unique=True)
            member = _member(team, args.member, unique=True)
        record = host_session.register_external(
            {
                "id": args.id,
                "cli": args.cli,
                "team_id": team["id"],
                "member_id": member["id"],
                "owner": args.owner,
                "pid": args.pid,
                "generation": args.generation,
                "bridge_session": args.bridge_session or args.id,
            }
        )
        _print(record, True)
        return 0
    if action == "unregister":
        removed = host_session.unregister(args.session)
        _print({"id": args.session, "unregistered": removed}, True)
        return 0
    request = {"action": action}
    if action == "read":
        request["tail"] = args.tail
    elif action == "write":
        request["text"] = " ".join(args.text)
    elif action == "resize":
        request["rows"], request["cols"] = args.rows, args.cols
    response = host_session.client_request(args.session, request)
    if action == "read":
        if response.get("error"):
            print(response["error"], file=sys.stderr)
            return 2
        print(response.get("output", ""), end="")
    else:
        _print(response, True)
    return 2 if response.get("error") else 0
