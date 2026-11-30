"""K1 subcommands: ``worker``, ``team``, ``mcp`` and ``acp`` (plus their REPL forms)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from kiros import coordinator, worker
from kiros.acp import ASK_MODES, TURN_TIMEOUT, ACPSession, command_for
from kiros.i18n import t
from kiros.provider import KirosError
from kiros.tools import Approver, visible

SUBCOMMANDS = ("worker", "team", "mcp", "acp")


def _bridge_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--principal", default="local", help=t("coord.help.principal"))
    parser.add_argument("--bridge-config", default=None, help=t("coord.help.config"))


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
        _bridge_options(send)
        inbox = actions.add_parser("inbox", help=t("team.help.inbox"))
        inbox.add_argument("team_id", nargs="?")
        inbox.add_argument("--json", action="store_true")
        _bridge_options(inbox)
    elif name == "mcp":
        actions = parser.add_subparsers(dest="action", required=True)
        _bridge_options(actions.add_parser("tools", help=t("mcp.help.tools")))
        call = actions.add_parser("call", help=t("mcp.help.call"))
        call.add_argument("tool")
        call.add_argument("arguments", nargs="?", default="{}")
        _bridge_options(call)
    else:  # acp
        parser.add_argument("agent", help=t("acp.help.agent"))
        parser.add_argument("prompt", nargs="*", help=t("acp.help.prompt"))
        parser.add_argument("--timeout", type=float, default=TURN_TIMEOUT)
        parser.add_argument("--auto-approve", action="store_true", help=t("acp.help.auto_approve"))
    return parser


def run(name: str, argv: list[str]) -> int:
    if name == "worker":
        return worker.run(argv)
    parser = _parser(name)
    # `kiros acp qwen --auto-approve "prompt"`: options may follow the agent.
    args = parser.parse_intermixed_args(argv) if name == "acp" else parser.parse_args(argv)
    try:
        if name == "acp":
            return asyncio.run(_acp(args))
        return asyncio.run(_coordinate(name, args))
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n" + t("send.cancelled"), file=sys.stderr)
        return 130


async def _coordinate(name: str, args: argparse.Namespace) -> int:
    options = {"principal": args.principal, "config_path": args.bridge_config}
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
    elif args.action == "send":
        result = await coordinator.send(
            args.team_id,
            args.recipient,
            " ".join(args.text),
            kind=args.kind,
            reply_to=args.reply_to,
            **options,
        )
    else:
        result = await coordinator.inbox(args.team_id, **options)
        if not args.json and not result.get("error"):
            print("\n".join(coordinator.format_messages(result)) or t("team.empty"))
            return 0
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result.get("error") else 0


async def _acp(args: argparse.Namespace) -> int:
    command = command_for(args.agent)
    approver = Approver(auto_approve=args.auto_approve)
    agent = Path(args.agent).name
    try:
        async with ACPSession(
            command,
            timeout=args.timeout,
            approve=approver,
            agent=agent,
            ask_mode=ASK_MODES.get(args.agent),  # names only; a path keeps its own mode
        ) as session:
            if args.prompt:
                return await _acp_turn(session, " ".join(args.prompt))
            interactive = sys.stdin.isatty()
            while True:
                line = await asyncio.to_thread(_read_line, "acp> " if interactive else "")
                if line is None or line.strip() == "/quit":
                    return 0
                if line.strip() and await _acp_turn(session, line.strip()):
                    return 2
    except KirosError:
        raise
    except Exception as exc:
        # The ACP outcome is unknown; nothing is resent.
        raise _acp_error(exc) from None


async def _acp_turn(session: ACPSession, text: str) -> int:
    answer, stop = await session.prompt(text)
    print(answer)
    if stop != "end_turn":
        print(t("acp.stopped", reason=visible(stop)), file=sys.stderr)
        return 2
    return 0


def _read_line(prompt: str) -> str | None:
    try:
        return input(prompt) if prompt else sys.stdin.readline() or None
    except EOFError:
        return None


def _acp_error(exc: Exception) -> KirosError:
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code.replace("_", "").isalnum():
        return KirosError("acp.failed_code", code=code)
    return KirosError("acp.failed")


def repl_command(command: str, argument: str) -> bool:
    """Handle ``/send``, ``/inbox`` and ``/acp`` in the REPL; False if not one of them."""
    parts = argument.split()
    if command == "/send":
        if len(parts) < 3:
            print(t("repl.send_usage"), file=sys.stderr)
            return True
        argv = ["send", *parts[:2], "--", argument.split(None, 2)[2]]
        _quiet(lambda: run("team", argv))
        return True
    if command == "/inbox":
        _quiet(lambda: run("team", ["inbox", *parts[:1]]))
        return True
    if command == "/acp":
        if len(parts) < 2:
            print(t("repl.acp_usage"), file=sys.stderr)
            return True
        _quiet(lambda: run("acp", [parts[0], "--", argument.split(None, 1)[1]]))
        return True
    return False


def _quiet(action) -> None:
    try:
        action()
    except SystemExit:  # argparse usage errors stay inside the REPL
        pass
