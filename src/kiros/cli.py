"""Command line entry point: a terminal chat with the KiraBridge agents."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from kiros import __version__, commands, coordinator
from kiros.config import AGENT_NAME, Config, load_config
from kiros.errors import KirosError
from kiros.i18n import LANGUAGES, set_language, t
from kiros.session import DEFAULT_AGENT, MAX_PROMPT_BYTES, Session, decimal_or_none
from kiros.text import visible

try:  # line editing for input(); no history file is ever persisted
    import readline  # noqa: F401
except ImportError:  # pragma: no cover - e.g. Windows
    pass

TURN_TIMEOUT = 300.0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kiros", description=t("help.description"), epilog=t("help.subcommands")
    )
    parser.add_argument("--version", action="version", version=f"kiros {__version__}")
    parser.add_argument("--agent", default=None, help=t("help.agent"))
    parser.add_argument("--principal", default="local", help=t("coord.help.principal"))
    parser.add_argument("--bridge-config", default=None, help=t("coord.help.config"))
    parser.add_argument("--lang", choices=LANGUAGES, default=None, help=t("help.lang"))
    parser.add_argument("prompt", nargs="*", help=t("help.prompt"))
    return parser


def _tokens(prompt: object, completion: object) -> str:
    if type(prompt) is int and type(completion) is int:
        return t("footer.tokens", prompt=prompt, completion=completion)
    return t("footer.tokens_unknown")


def _cost(value) -> str:
    return t("footer.cost_unknown") if value is None else f"${value:.6f} USD"


def _footer(session: Session, evidence: dict) -> str:
    model = evidence.get("selected_model")
    parts = [session.agent]
    if isinstance(model, str) and model:
        parts.append(visible(model)[:120])
    parts.append(_tokens(evidence.get("prompt_tokens"), evidence.get("completion_tokens")))
    parts.append(_cost(decimal_or_none(evidence.get("reported_cost_usd"))))
    tollgate = evidence.get("tollgate")
    if isinstance(tollgate, dict) and isinstance(tollgate.get("decision"), str):
        parts.append(t("footer.tollgate", decision=visible(tollgate["decision"])[:40]))
    return " · ".join(parts)


def _cost_status(session: Session) -> str:
    tokens = (
        _tokens(session.prompt_tokens, session.completion_tokens)
        if session.tokens_known
        else t("footer.tokens_unknown")
    )
    cost = _cost(session.reported_cost_usd if session.cost_known else None)
    return t("cost.status", tokens=tokens, cost=cost)


async def _send(session: Session, text: str, options: dict) -> bool:
    prompt = session.prompt_for(text)
    if not text.strip():
        print(t("err.prompt_empty"), file=sys.stderr)
        return False
    if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        print(t("err.prompt_too_big"), file=sys.stderr)
        return False
    try:
        task = await coordinator.ask(
            session.agent,
            prompt,
            cwd=os.getcwd(),
            timeout=TURN_TIMEOUT,
            on_approval=lambda url: print(t("send.approval", url=visible(url)), file=sys.stderr),
            **options,
        )
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return False
    result = task.get("result") if isinstance(task.get("result"), dict) else {}
    evidence = result.get("evidence") if isinstance(result.get("evidence"), dict) else {}
    error = task.get("error") if isinstance(task.get("error"), dict) else None
    if task.get("state") != "completed" or error:
        code = (error or {}).get("code") or task.get("state") or "unknown"
        code = code if isinstance(code, str) and code.replace("_", "").isalnum() else "unknown"
        print(t("send.failed", code=code), file=sys.stderr)
        return False
    answer = result.get("text")
    if not isinstance(answer, str) or not answer.strip():
        print(t("send.no_text"), file=sys.stderr)
        return False
    session.record(text, answer, evidence)
    print(visible(answer))
    print(_footer(session, evidence))
    return result.get("success") is not False


def _run_request(session: Session, text: str, options: dict) -> bool | None:
    """Run one turn; Ctrl-C stops waiting (None). An accepted task is never resent."""
    try:
        return asyncio.run(_send(session, text, options))
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\n" + t("send.cancelled", task="kirabridge tasks --state running"), file=sys.stderr)
        return None


def _set_agent(session: Session, argument: str, options: dict) -> None:
    if not argument:
        print(t("repl.agent", agent=session.agent))
        return
    try:
        permitted = {name for name, _kind, ok in asyncio.run(coordinator.agents(**options)) if ok}
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return
    if argument not in permitted:
        print(t("agents.unknown", agent=visible(argument)[:60]), file=sys.stderr)
        return
    session.agent = argument
    session.reset_conversation()
    print(t("repl.agent", agent=session.agent))


def _repl(session: Session, options: dict) -> int:
    while True:
        try:
            line = input("kiros> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        command, _, argument = line.partition(" ")
        if command == "/quit":
            return 0
        if command == "/help":
            print(t("repl.help"))
        elif command == "/cost":
            print(_cost_status(session))
        elif command == "/new":
            session.reset_conversation()
            print(t("repl.new"))
        elif command == "/agent":
            _set_agent(session, argument.strip(), options)
        elif commands.repl_command(command, argument.strip()):
            pass
        elif command.startswith("/"):
            print(t("repl.unknown"), file=sys.stderr)
        else:
            _run_request(session, line, options)


def _print_agents(args: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="kiros agents")
    parser.add_argument("--principal", default="local", help=t("coord.help.principal"))
    parser.add_argument("--bridge-config", default=None, help=t("coord.help.config"))
    parsed = parser.parse_args(args)
    try:
        rows = asyncio.run(
            coordinator.agents(principal=parsed.principal, config_path=parsed.bridge_config)
        )
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    for name, kind, permitted in rows:
        print(f"{name} ({kind})" + ("" if permitted else t("agents.denied")))
    if not rows:
        print(t("agents.none"))
    return 0


def _pre_language(args: list[str]) -> str | None:
    pre = argparse.ArgumentParser(add_help=False, exit_on_error=False)
    pre.add_argument("--lang", choices=LANGUAGES, default=None)
    try:
        return pre.parse_known_args(args)[0].lang
    except (argparse.ArgumentError, SystemExit):
        return None


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cli_lang = _pre_language(args)
    set_language(cli_lang or "de")
    try:
        config = load_config()
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    set_language(cli_lang or config.language or "de")

    rest = [a for i, a in enumerate(args) if a != "--lang" and (i == 0 or args[i - 1] != "--lang")]
    if rest and rest[0] == "agents":
        return _print_agents(rest[1:])
    if rest and rest[0] in commands.SUBCOMMANDS:
        return commands.run(rest[0], rest[1:])
    return _run(_parser().parse_args(args), config)


def _run(parsed: argparse.Namespace, config: Config) -> int:
    agent = parsed.agent or config.agent or DEFAULT_AGENT
    if not AGENT_NAME.fullmatch(agent):
        print(t("agents.unknown", agent=visible(agent)[:60]), file=sys.stderr)
        return 2
    session = Session(agent=agent)
    options = {"principal": parsed.principal, "config_path": parsed.bridge_config}
    if parsed.prompt:
        outcome = _run_request(session, " ".join(parsed.prompt), options)
        return 130 if outcome is None else (0 if outcome else 2)
    return _repl(session, options)


if __name__ == "__main__":
    raise SystemExit(main())
