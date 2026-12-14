"""Team channel and MCP subcommands (``team``, ``mcp``) and their REPL forms.

Agents (Claude, Codex, Qwen, ...) are KiraBridge's: reach them through the team
channel or KiraBridge's own tools, not through a second client in KirOS.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

from kiros import coordinator
from kiros.errors import KirosError
from kiros.i18n import t

SUBCOMMANDS = ("team", "mcp", "host")


def _bridge_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--session-file", metavar="FILE", help=t("help.session_file"))
    parser.add_argument("--principal", default=None, help=t("coord.help.principal"))
    parser.add_argument("--bridge-config", default=None, help=t("coord.help.config"))


def _write_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--key", default=None, help=t("work.help.key"))
    _bridge_options(parser)


def _parser(name: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=f"kiros {name}", description=t(f"{name}.description"))
    if name == "team":
        actions = parser.add_subparsers(dest="action", required=True)
        send = actions.add_parser("send", help=t("team.help.send"))
        send.add_argument("team_id")
        send.add_argument("recipient")
        send.add_argument("text", nargs="+")
        send.add_argument("--kind", default="note", choices=coordinator.MESSAGE_KINDS)
        send.add_argument("--reply-to", default=None)
        send.add_argument("--to-session", metavar="SESSION", help=t("team.help.to_session"))
        _bridge_options(send)
        overview = actions.add_parser("overview", help=t("team.help.overview"), allow_abbrev=False)
        overview.add_argument("team_id")
        overview.add_argument("--work-id", metavar="WORK_ID", help=t("detail.help"))
        overview.add_argument("--json", action="store_true")
        _bridge_options(overview)
        inbox = actions.add_parser("inbox", help=t("team.help.inbox"))
        inbox.add_argument("team_id", nargs="?")
        inbox.add_argument("--json", action="store_true")
        _bridge_options(inbox)
        assign = actions.add_parser("assign", help=t("work.help.assign"))
        assign.add_argument("team_id")
        assign.add_argument("assignee")
        assign.add_argument("title")
        assign.add_argument("text", nargs="+")
        assign.add_argument("--parent", default=None, metavar="WORK")
        assign.add_argument(
            "--assignee-session", metavar="SESSION", help=t("work.help.assignee_session")
        )
        _write_options(assign)
        claim = actions.add_parser("claim", help=t("work.help.claim"))
        claim.add_argument("team_id")
        claim.add_argument("work_id")
        _write_options(claim)
        progress = actions.add_parser("progress", help=t("work.help.progress"))
        progress.add_argument("team_id")
        progress.add_argument("work_id")
        progress.add_argument("text", nargs="+")
        progress.add_argument("--blocked", action="store_true", help=t("work.help.blocked"))
        _write_options(progress)
        complete = actions.add_parser("complete", help=t("work.help.complete"))
        complete.add_argument("team_id")
        complete.add_argument("work_id")
        complete.add_argument("text", nargs="*")
        complete.add_argument("--failed", action="store_true", help=t("work.help.failed"))
        _write_options(complete)
        lead = actions.add_parser("coordinator", help=t("work.help.coordinator"))
        steps = lead.add_subparsers(dest="step", required=True)
        status = steps.add_parser("status", help=t("work.help.status"))
        status.add_argument("team_id")
        status.add_argument("--json", action="store_true")
        _bridge_options(status)
        handoff = steps.add_parser("handoff", help=t("work.help.handoff"))
        handoff.add_argument("team_id")
        handoff.add_argument("target", metavar="PRINCIPAL")
        handoff.add_argument("session_id")
        handoff.add_argument("--state", default="", help=t("work.help.state"))
        _write_options(handoff)
        codex = actions.add_parser("codex-once", help=t("team.help.codex_once"))
        codex.add_argument("team_id")
        codex.add_argument("message_id")
        codex.add_argument("--codex", type=Path, required=True)
        codex.add_argument("--workdir", type=Path, required=True)
        codex.add_argument("--session-file", metavar="FILE", help=t("help.session_file"))
        codex.add_argument("--bridge-config", default=None, help=t("coord.help.config"))
    else:  # mcp
        actions = parser.add_subparsers(dest="action", required=True)
        _bridge_options(actions.add_parser("tools", help=t("mcp.help.tools")))
        call = actions.add_parser("call", help=t("mcp.help.call"))
        call.add_argument("tool")
        call.add_argument("arguments", nargs="?", default="{}")
        _bridge_options(call)
    return parser


@contextmanager
def session_file_override(path: str | None):
    """Keep the CLI's explicit sender for this invocation, including the entire REPL."""
    if path is None:
        yield
        return
    if not path:
        raise KirosError("err.session_file")
    key = coordinator.SESSION_ENVIRONMENT
    previous = os.environ.get(key)
    os.environ[key] = str(Path(path).absolute())
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = previous


def run(name: str, argv: list[str], *, session_file: str | None = None) -> int:
    if name == "host":
        from kiros import host_commands

        return host_commands.run(argv)
    args = _parser(name).parse_args(argv)
    path = args.session_file if session_file is None else session_file
    try:
        if session_file is not None and args.session_file is not None:
            raise KirosError("err.session_file")
        with session_file_override(path):
            return asyncio.run(_coordinate(name, args))
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n" + t("send.cancelled"), file=sys.stderr)
        return 130


async def _coordinate(name: str, args: argparse.Namespace) -> int:
    if name == "team" and args.action == "codex-once":
        executable, cwd = args.codex, args.workdir.resolve()
        if (
            not executable.is_absolute()
            or not executable.is_file()
            or not os.access(executable, os.X_OK)
            or not cwd.is_dir()
            or cwd in {Path.home().resolve(), Path(cwd.anchor)}
        ):
            raise KirosError("codex.team_paths")
        result = await coordinator.codex_team_once(
            args.team_id,
            args.message_id,
            executable=executable,
            cwd=cwd,
            config_path=args.bridge_config,
        )
        print(json.dumps(result, ensure_ascii=False))
        return 0
    principal = args.principal or coordinator.default_principal(args.bridge_config)
    options = {"principal": principal, "config_path": args.bridge_config}
    if name == "mcp" and args.action == "tools":
        print("\n".join(await coordinator.list_tools(**options)))
        return 0
    if name == "mcp":
        try:
            arguments = json.loads(args.arguments)
        except ValueError:
            raise KirosError("mcp.arguments") from None
        if not isinstance(arguments, dict):
            raise KirosError("mcp.arguments")
        result = await coordinator.call(args.tool, arguments, **options)
    elif args.action == "overview" and args.work_id is not None:
        from kiros import overview_work

        result = await overview_work.read(args.team_id, args.work_id, **options)
        print(json.dumps(result, indent=2) if args.json else overview_work.render(result))
        return 0
    elif args.action == "overview":
        from kiros import overview

        async with coordinator.connection(**options) as invoke:
            result = await overview.read(args.team_id, invoke)
        print(json.dumps(result, indent=2) if args.json else overview.render(result))
        return 0
    elif args.action in WORK_ACTIONS:
        return await _work(args, options)
    elif args.action == "send":
        result = await coordinator.send(
            args.team_id,
            args.recipient,
            " ".join(args.text),
            kind=args.kind,
            reply_to=args.reply_to,
            recipient_session=args.to_session,
            **options,
        )
    else:
        result = await coordinator.inbox(args.team_id, **options)
        if not args.json and not result.get("error"):
            print("\n".join(coordinator.format_messages(result)) or t("team.empty"))
            return 0
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result.get("error") else 0


WORK_ACTIONS = ("assign", "claim", "progress", "complete", "coordinator")


async def _work(args: argparse.Namespace, options: dict) -> int:
    from kiros import team_work

    if args.action == "coordinator" and args.step == "status":
        result = await team_work.coordinator_status(args.team_id, **options)
        if not args.json and not result.get("error"):
            print("\n".join(team_work.format_status(result)))
            return 0
    elif args.action == "coordinator":
        result = await team_work.coordinator_handoff(
            args.team_id,
            args.target,
            args.session_id,
            work_state=args.state,
            key=args.key,
            **options,
        )
    elif args.action == "assign":
        result = await team_work.assign(
            args.team_id,
            args.assignee,
            args.title,
            " ".join(args.text),
            parent_id=args.parent,
            assignee_session=args.assignee_session,
            key=args.key,
            **options,
        )
    elif args.action == "claim":
        result = await team_work.claim(args.team_id, args.work_id, key=args.key, **options)
    elif args.action == "progress":
        result = await team_work.progress(
            args.team_id,
            args.work_id,
            " ".join(args.text),
            blocked=args.blocked,
            key=args.key,
            **options,
        )
    else:
        result = await team_work.complete(
            args.team_id,
            args.work_id,
            " ".join(args.text),
            success=not args.failed,
            key=args.key,
            **options,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result.get("error") else 0


def repl_command(command: str, argument: str) -> bool:
    """Handle team commands in the REPL; False if not one of them."""
    parts = argument.split()
    if command == "/send":
        if len(parts) < 3:
            print(t("repl.send_usage"), file=sys.stderr)
            return True
        argv = ["send", *parts[:2], "--", argument.split(None, 2)[2]]
        _quiet(lambda: run("team", argv))
        return True
    if command == "/overview":
        _quiet(lambda: run("team", ["overview", *parts]))
        return True
    if command == "/inbox":
        _quiet(lambda: run("team", ["inbox", *parts[:1]]))
        return True
    return False


def _quiet(action) -> None:
    try:
        action()
    except SystemExit:  # argparse usage errors stay inside the REPL
        pass
