"""Command line entry point: KirOS, the fourth CLI agent of the KiraBridge family."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from kiros import __version__, commands, coordinator
from kiros.config import MODEL_ID, Config, load_config
from kiros.errors import KirosError
from kiros.i18n import LANGUAGES, set_language, t
from kiros.session import MAX_PROMPT_BYTES, Session, decimal_or_none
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
    parser.add_argument("--model", default=None, help=t("help.model"))
    parser.add_argument("--tools", action="store_true", default=None, help=t("help.tools"))
    parser.add_argument("--principal", default=None, help=t("coord.help.principal"))
    parser.add_argument("--bridge-config", default=None, help=t("coord.help.config"))
    parser.add_argument("--lang", choices=LANGUAGES, default=None, help=t("help.lang"))
    parser.add_argument("--workdir", default=None, help=t("help.workdir"))
    parser.add_argument("--session-file", default=None, help=t("help.session_file"))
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
    parts = ["KirOS"]
    if isinstance(model, str) and model:
        parts.append(visible(model)[:120])
    parts.append(_tokens(evidence.get("prompt_tokens"), evidence.get("completion_tokens")))
    calls = evidence.get("tool_call_count")
    if session.tools and type(calls) is int:
        parts.append(t("footer.tool_calls", calls=calls))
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


class Runtime:
    """The KiraBridge engine for this process, read once from the agent inventory."""

    def __init__(self, options: dict):
        self.options = options
        self._engine: coordinator.Engine | None = None

    async def engine(self) -> coordinator.Engine:
        if self._engine is None:
            self._engine = await coordinator.engine(**self.options)
        return self._engine


def _check_choice(engine: coordinator.Engine, model: str | None, tools: bool) -> None:
    """Refuse a model outside KiraBridge's list or tools the model or agent cannot use."""
    chosen = engine.model(model) if model else None
    if model and chosen is None:
        raise KirosError("model.unknown", model=visible(model)[:128])
    if tools:
        if not engine.tool_operations:
            raise KirosError("tools.unavailable", agent=engine.agent)
        effective = chosen or engine.model(engine.configured_model or "")
        if effective is not None and not effective.tools:
            raise KirosError("tools.model", model=effective.id)


def _check_workdir(cwd: Path) -> None:
    """File tools work in the task's directory; never the home folder or the root."""
    resolved = cwd.resolve()
    if resolved in {Path.home().resolve(), Path(resolved.anchor)}:
        raise KirosError("tools.cwd", path=resolved)


async def _send(session: Session, text: str, runtime: Runtime, outcome: dict | None = None) -> bool:
    """One turn. ``outcome`` receives the answer text or the error code."""
    outcome = {} if outcome is None else outcome
    outcome["error"] = "failed"
    prompt = session.prompt_for(text)
    if not text.strip():
        print(t("err.prompt_empty"), file=sys.stderr)
        return False
    if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        print(t("err.prompt_too_big"), file=sys.stderr)
        return False
    try:
        engine = await runtime.engine()
        _check_choice(engine, session.model, session.tools)
        if session.tools:
            _check_workdir(Path.cwd())
        task = await coordinator.ask(
            engine.agent,
            prompt,
            cwd=os.getcwd(),
            timeout=TURN_TIMEOUT,
            on_approval=lambda url: print(t("send.approval", url=visible(url)), file=sys.stderr),
            model=session.model,
            tools=engine.tool_operations if session.tools else (),
            **runtime.options,
        )
    except KirosError as exc:
        outcome["error"] = exc.key
        print(str(exc), file=sys.stderr)
        return False
    result = task.get("result") if isinstance(task.get("result"), dict) else {}
    evidence = result.get("evidence") if isinstance(result.get("evidence"), dict) else {}
    error = task.get("error") if isinstance(task.get("error"), dict) else None
    if task.get("state") != "completed" or error:
        code = (error or {}).get("code") or task.get("state") or "unknown"
        code = code if isinstance(code, str) and code.replace("_", "").isalnum() else "unknown"
        outcome["error"] = code
        print(t("send.failed", code=code), file=sys.stderr)
        hint = _provider_hint(task)
        if hint:
            print(hint, file=sys.stderr)
        return False
    answer = result.get("text")
    if not isinstance(answer, str) or not answer.strip():
        outcome["error"] = "no_text"
        print(t("send.no_text"), file=sys.stderr)
        return False
    outcome.pop("error")
    outcome["text"] = answer
    session.record(text, answer, evidence)
    print(visible(answer))
    print(_footer(session, evidence))
    return result.get("success") is not False


PROVIDER_HINTS = {
    "rate_limit": "send.rate_limit",
    "payment": "send.payment",
    "authentication": "send.authentication",
}


def _provider_hint(task: dict) -> str | None:
    """A plain sentence for a provider refusal KiraBridge classified (never its raw text)."""
    evidence = task.get("evidence") if isinstance(task.get("evidence"), dict) else {}
    detail = evidence.get("provider_error")
    category = detail.get("category") if isinstance(detail, dict) else None
    key = PROVIDER_HINTS.get(category) if isinstance(category, str) else None
    if key is None:
        return None
    text = t(key)
    if task.get("state") == "unknown":
        text += " " + t("send.partial")
    return text


def _run_request(session: Session, text: str, runtime: Runtime) -> bool | None:
    """Run one turn; Ctrl-C stops waiting (None). An accepted task is never resent."""
    try:
        return asyncio.run(_send(session, text, runtime))
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\n" + t("send.cancelled", task="kirabridge tasks --state running"), file=sys.stderr)
        return None


def _receive_turn(session: Session, text: str, runtime: Runtime) -> None:
    """A REPL turn. If KiraBridge typed this line for a sender, answer that sender.

    The working row stays the last row until the turn ends: KiraBridge reads it as
    proof that Return took the line.
    """
    print(t("repl.working"), flush=True)
    try:
        message = asyncio.run(coordinator.addressed(text, **runtime.options))
    except (KirosError, KeyboardInterrupt):
        message = None
    # A team delivery carries KiraBridge's routing note; the model gets the request only.
    request = message["body"] if message and isinstance(message.get("body"), str) else text
    outcome: dict = {}
    try:
        asyncio.run(_send(session, request, runtime, outcome))
    except (KeyboardInterrupt, asyncio.CancelledError):
        outcome = {"error": "cancelled"}
        print("\n" + t("send.cancelled", task="kirabridge tasks --state running"), file=sys.stderr)
    if message is None:
        return
    reply = outcome.get("text") or t("reply.failed", code=outcome.get("error", "unknown"))
    try:
        sent = asyncio.run(coordinator.answer(message, reply, **runtime.options))
    except (KirosError, KeyboardInterrupt):
        sent = {"error": {"code": "unsent"}}
    sender = visible(str(message.get("sender", "?")))[:80]
    if sent.get("error"):
        code = (sent.get("error") or {}).get("code", "unknown")
        print(t("reply.unsent", sender=sender, code=visible(str(code))[:80]), file=sys.stderr)
    else:
        print(t("reply.sent", sender=sender))


def _engine_or_none(runtime: Runtime) -> coordinator.Engine | None:
    try:
        return asyncio.run(runtime.engine())
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return None


def _set_model(session: Session, argument: str, runtime: Runtime) -> None:
    engine = _engine_or_none(runtime)
    if engine is None:
        return
    if not argument:
        current = session.model or engine.configured_model or "?"
        for model in engine.models:
            marks = [t("model.paid") if model.paid else t("model.free")]
            if model.tools:
                marks.append(t("model.tools"))
            pointer = "*" if model.id == current else " "
            print(f"{pointer} {model.id} ({', '.join(marks)})")
        return
    try:
        _check_choice(engine, argument, session.tools)
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return
    session.model = argument
    print(t("repl.model", model=argument))


def _set_tools(session: Session, argument: str, runtime: Runtime) -> None:
    if argument not in {"", "on", "off"}:
        print(t("repl.tools_usage"), file=sys.stderr)
        return
    if argument == "on":
        engine = _engine_or_none(runtime)
        if engine is None:
            return
        try:
            _check_choice(engine, session.model, True)
        except KirosError as exc:
            print(str(exc), file=sys.stderr)
            return
        session.tools = True
    elif argument == "off":
        session.tools = False
    print(t("repl.tools_on" if session.tools else "repl.tools_off"))


def _repl(session: Session, runtime: Runtime) -> int:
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
        elif command == "/model":
            _set_model(session, argument.strip(), runtime)
        elif command == "/tools":
            _set_tools(session, argument.strip(), runtime)
        elif commands.repl_command(command, argument.strip()):
            pass
        elif command.startswith("/"):
            print(t("repl.unknown"), file=sys.stderr)
        else:
            _receive_turn(session, line, runtime)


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
    if len(rest) >= 3 and rest[0] == "--session-file" and rest[2] in ("team", "mcp"):
        return commands.run(rest[2], rest[3:], session_file=rest[1])
    if len(rest) >= 2 and rest[0].startswith("--session-file=") and rest[1] in ("team", "mcp"):
        return commands.run(rest[1], rest[2:], session_file=rest[0].partition("=")[2])
    if rest and rest[0] in commands.SUBCOMMANDS:
        return commands.run(rest[0], rest[1:])
    return _run(_parser().parse_args(args), config)


SESSION_ENVIRONMENT = coordinator.SESSION_ENVIRONMENT


def _session_name(path: str) -> str | None:
    """The session id from KiraBridge's credential file; the key is never read out."""
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    name = value.get("session") if isinstance(value, dict) else None
    return name if isinstance(name, str) and len(name) <= 64 else None


def _run(parsed: argparse.Namespace, config: Config) -> int:
    if parsed.session_file is not None:
        if _session_name(parsed.session_file) is None:
            print(t("err.session_file"), file=sys.stderr)
            return 2
        # KiraBridge's local client sends this session with every call (X-KiraBridge-Session).
        os.environ[SESSION_ENVIRONMENT] = str(Path(parsed.session_file).absolute())
    if parsed.workdir is not None:
        folder = Path(parsed.workdir).expanduser()
        if not folder.is_dir():
            print(t("err.workdir", path=visible(str(folder))[:256]), file=sys.stderr)
            return 2
        os.chdir(folder)
    model = parsed.model or config.model
    if model is not None and not MODEL_ID.fullmatch(model):
        print(t("model.unknown", model=visible(model)[:128]), file=sys.stderr)
        return 2
    tools = config.tools if parsed.tools is None else parsed.tools
    session = Session(model=model, tools=tools)
    principal = parsed.principal or coordinator.default_principal(parsed.bridge_config)
    runtime = Runtime({"principal": principal, "config_path": parsed.bridge_config})
    if parsed.prompt:
        outcome = _run_request(session, " ".join(parsed.prompt), runtime)
        return 130 if outcome is None else (0 if outcome else 2)
    current = os.environ.get(SESSION_ENVIRONMENT)
    name = _session_name(current) if current else None
    if name:
        print(t("repl.session", session=visible(name)))
    return _repl(session, runtime)


if __name__ == "__main__":
    raise SystemExit(main())
