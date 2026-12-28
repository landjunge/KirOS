"""Command line entry point: KirOS, the fourth CLI agent of the KiraBridge family."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shlex
import stat
import sys
from dataclasses import dataclass, field
from hashlib import sha256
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
ORDER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kiros", description=t("help.description"), epilog=t("help.subcommands")
    )
    parser.add_argument("--version", action="version", version=f"kiros {__version__}")
    parser.add_argument("--model", default=None, help=t("help.model"))
    parser.add_argument("--api", metavar="PROFILE", help=t("help.api"))
    parser.add_argument("--tools", action="store_true", default=None, help=t("help.tools"))
    parser.add_argument("--principal", default=None, help=t("coord.help.principal"))
    parser.add_argument("--bridge-config", default=None, help=t("coord.help.config"))
    parser.add_argument("--lang", choices=LANGUAGES, default=None, help=t("help.lang"))
    parser.add_argument("--workdir", default=None, help=t("help.workdir"))
    parser.add_argument("--session-file", default=None, help=t("help.session_file"))
    parser.add_argument("--order-id", metavar="ID", help=t("help.order_id"))
    parser.add_argument("--housekeeper", action="store_true", help=t("help.housekeeper"))
    parser.add_argument("--instructions-file", metavar="FILE", help=t("help.instructions_file"))
    parser.add_argument(
        "--allow-tool", action="append", metavar="OPERATION", help=t("help.allow_tool")
    )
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


def _workspace_worker_model(session_id: str) -> str | None:
    """Read the saved model only for the current process's registered workspace worker."""
    from kiros import host, host_session

    matches = [
        row
        for row in host_session.read_registry()
        if session_id in (row.get("id"), row.get("bridge_session"))
    ]
    if not matches:
        return None
    if len(matches) != 1:
        raise KirosError("model.workspace_unconfirmed")
    row = matches[0]
    if (
        row.get("id") != session_id
        or row.get("bridge_session") != session_id
        or row.get("cli") != "kiros"
        or row.get("pid") != os.getpid()
        or row.get("state") != "running"
        or row.get("ended") is not None
    ):
        raise KirosError("model.workspace_unconfirmed")
    matches = [
        member
        for team in host.load()["teams"]
        if host_session.same_workspace_id(team["id"], row.get("team_id"))
        for member in team["members"]
        if host_session.same_workspace_id(member["id"], row.get("member_id"))
    ]
    if len(matches) != 1 or matches[0]["cli"] != "kiros":
        raise KirosError("model.workspace_unconfirmed")
    model = matches[0].get("model")
    if not isinstance(model, str) or not MODEL_ID.fullmatch(model):
        raise KirosError("model.workspace_unconfirmed")
    return model


class Runtime:
    """The API profile selected for turns in the current KirOS process."""

    def __init__(self, options: dict, agent: str | None = None):
        self.options = options
        self._agent = agent
        self._engine: coordinator.Engine | None = None
        self._workspace_worker = False

    def refresh_worker_model(self, session: Session) -> None:
        path = os.environ.get(coordinator.SESSION_ENVIRONMENT)
        session_id = _session_name(path) if path else None
        saved = _workspace_worker_model(session_id) if session_id else None
        if saved is not None:
            self._workspace_worker = True
            session.model = saved
            self._engine = None
        elif self._workspace_worker:
            raise KirosError("model.workspace_unconfirmed")

    async def engine(self) -> coordinator.Engine:
        if self._engine is None:
            self._engine = await coordinator.engine(agent=self._agent, **self.options)
        return self._engine

    def current_api(self, offered: tuple[coordinator.Engine, ...]) -> coordinator.Engine | None:
        return self._engine or coordinator.default_engine(offered)

    def select_api(self, engine: coordinator.Engine) -> None:
        self._agent = engine.agent
        self._engine = engine


def _check_choice(engine: coordinator.Engine, model: str | None, tools: bool) -> None:
    """Refuse a model outside KiraBridge's list or tools the model or agent cannot use."""
    if engine.kind == "openrouter_api" and not engine.models and model is None:
        raise KirosError("worker.catalog")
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


@dataclass(frozen=True)
class TurnResult:
    task_id: str | None = None
    answer: str | None = None
    evidence: dict = field(default_factory=dict)
    state: str | None = None
    success: bool = False
    error: str | None = None
    detail: KirosError | None = None
    hint: str | None = None


async def execute_turn(
    session: Session,
    text: str,
    runtime: Runtime,
    *,
    operations: tuple[str, ...] | None = None,
    task_id: str | None = None,
    on_approval=None,
    on_budget_pause=None,
    housekeeper_order: str | None = None,
) -> TurnResult:
    """Execute one turn for either surface, with no terminal output or history writes."""
    prompt = session.prompt_for(text)
    if not text.strip():
        return TurnResult(task_id, error="failed", detail=KirosError("err.prompt_empty"))
    if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        return TurnResult(task_id, error="failed", detail=KirosError("err.prompt_too_big"))
    wait_for_approval = task_id is None
    use_tools = session.tools if operations is None else bool(operations)
    try:
        runtime.refresh_worker_model(session)
        engine = await runtime.engine()
        _check_choice(engine, session.model, use_tools)
        if engine.dispatch_error:
            raise KirosError(engine.dispatch_error)
        if operations is not None and not set(operations).issubset(engine.tool_operations):
            raise KirosError("order.tool_unavailable")
        if use_tools:
            _check_workdir(Path.cwd())
        if operations is None:
            operations = engine.tool_operations if use_tools else ()
        options = dict(runtime.options)
        if not wait_for_approval:
            options.update(task_id=task_id, wait_for_approval=False)
        if housekeeper_order is not None:
            options["housekeeper_order"] = housekeeper_order
        if on_budget_pause is not None:
            options["on_budget_pause"] = on_budget_pause
        task = await coordinator.ask(
            engine.agent,
            prompt,
            cwd=os.getcwd(),
            timeout=TURN_TIMEOUT,
            on_approval=on_approval,
            model=session.model,
            tools=operations,
            **options,
        )
    except KirosError as exc:
        return TurnResult(task_id, error=exc.key, detail=exc)
    task_id = task.get("id") or task_id
    state = task.get("state")
    if task.get("approval_required") and not wait_for_approval:
        return TurnResult(task_id, state=state, error="approval_required")
    result = task.get("result") if isinstance(task.get("result"), dict) else {}
    evidence = result.get("evidence") if isinstance(result.get("evidence"), dict) else {}
    error = task.get("error") if isinstance(task.get("error"), dict) else None
    if state != "completed" or error:
        code = (error or {}).get("code") or state or "unknown"
        code = code if isinstance(code, str) and code.replace("_", "").isalnum() else "unknown"
        return TurnResult(
            task_id,
            evidence=evidence,
            state=state,
            error=code,
            detail=KirosError("send.failed", code=code),
            hint=_provider_hint(task),
        )
    answer = result.get("text")
    if not isinstance(answer, str) or not answer.strip():
        return TurnResult(
            task_id,
            evidence=evidence,
            state=state,
            error="no_text",
            detail=KirosError("send.no_text"),
        )
    return TurnResult(task_id, answer, evidence, state, success=result.get("success") is not False)


def _confirm_budget_resume() -> None:
    print(t("send.tollgate_budget"), file=sys.stderr, flush=True)
    try:
        while input(t("send.tollgate_resume")) != "":
            pass
    except EOFError:
        raise KeyboardInterrupt from None


async def _send(
    session: Session,
    text: str,
    runtime: Runtime,
    outcome: dict | None = None,
    *,
    interactive=False,
) -> bool:
    result = await execute_turn(
        session,
        text,
        runtime,
        on_approval=lambda url: print(t("send.approval", url=visible(url)), file=sys.stderr),
        on_budget_pause=_confirm_budget_resume if interactive else None,
    )
    if result.detail:
        print(str(result.detail), file=sys.stderr)
    if result.hint:
        print(result.hint, file=sys.stderr)
    if result.answer is not None:
        session.record(text, result.answer, result.evidence)
        print(visible(result.answer))
        print(_footer(session, result.evidence))
        if outcome is not None:
            outcome.pop("error", None)
            outcome["text"] = result.answer
    elif outcome is not None:
        outcome["error"] = result.error
    return result.success


PROVIDER_HINTS = {
    "rate_limit": "send.rate_limit",
    "payment": "send.payment",
    "authentication": "send.authentication",
}


def _provider_hint(task: dict) -> str | None:
    """A plain sentence for a provider refusal KiraBridge classified (never its raw text)."""
    error = task.get("error")
    if isinstance(error, dict) and error.get("code") == "tollgate_budget_denied":
        return t("send.tollgate_budget") + " " + t("send.partial")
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


def order_task_id(order_id: str, principal: str) -> str:
    """Derive the Core idempotency key from the existing order and its owner."""
    key = sha256(f"{principal}\0{order_id}".encode()).hexdigest()
    return f"kiros-order-{key}"


def _order_prompt(text: str, instructions_file: str) -> str:
    """Load one explicitly selected regular UTF-8 file as prompt text."""
    try:
        path = Path(instructions_file).expanduser()
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise KirosError("order.instructions_unreadable")
            with os.fdopen(fd, "rb", closefd=False) as source:
                data = source.read(MAX_PROMPT_BYTES + 1)
        finally:
            os.close(fd)
    except (OSError, RuntimeError, ValueError):
        raise KirosError("order.instructions_unreadable") from None
    if len(data) > MAX_PROMPT_BYTES:
        raise KirosError("err.prompt_too_big")
    try:
        instructions = data.decode("utf-8")
    except UnicodeDecodeError:
        raise KirosError("order.instructions_not_text") from None
    if not instructions.strip() or "\x00" in instructions:
        raise KirosError("order.instructions_not_text")
    return f"{instructions}\n\n{text}" if text else instructions


def _catalog_revision(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    epoch, revision = value.get("epoch"), value.get("revision")
    if not isinstance(epoch, str) or not epoch.strip():
        return None
    if type(revision) is not int or revision < 0:
        return None
    return {"epoch": epoch, "revision": revision}


def _run_order(
    order_id: str,
    session: Session,
    text: str,
    runtime: Runtime,
    operations: tuple[str, ...],
    instructions_file: str | None,
    housekeeper: bool = False,
) -> int:
    task_id = order_task_id(order_id, runtime.options["principal"])
    status = 0
    try:
        if instructions_file is not None:
            text = _order_prompt(text, instructions_file)
        result = asyncio.run(
            execute_turn(
                session,
                text,
                runtime,
                operations=operations,
                task_id=task_id,
                housekeeper_order=order_id if housekeeper else None,
            )
        )
    except KirosError as exc:
        result = TurnResult(task_id, error=exc.key)
    except (KeyboardInterrupt, asyncio.CancelledError):
        result = TurnResult(task_id, error="cancelled")
        status = 130
    evidence = result.evidence
    cost = decimal_or_none(evidence.get("reported_cost_usd"))
    tollgate = evidence.get("tollgate")
    receipt = {
        "order_id": order_id,
        "task_id": result.task_id,
        "state": result.state,
        "success": result.success,
        "text": result.answer,
        "error": result.error or (None if result.success else "agent_unsuccessful"),
        "evidence": {
            "selected_model": evidence.get("selected_model"),
            "prompt_tokens": evidence.get("prompt_tokens"),
            "completion_tokens": evidence.get("completion_tokens"),
            "tool_call_count": evidence.get("tool_call_count"),
            "reported_cost_usd": str(cost) if cost is not None else None,
            "tollgate_catalog_revision": _catalog_revision(
                evidence.get("tollgate_catalog_revision")
            ),
            "tollgate_decision": tollgate.get("decision") if isinstance(tollgate, dict) else None,
        },
    }
    print(json.dumps(receipt, ensure_ascii=False))
    return status or (0 if result.success else 2)


def _receive_turn(session: Session, text: str, runtime: Runtime) -> None:
    """A REPL turn. If KiraBridge typed this line for a sender, answer that sender.

    The working row stays the last row until the turn ends: KiraBridge reads it as
    proof that Return took the line.
    """
    print(t("repl.working"), flush=True)
    try:
        message = asyncio.run(coordinator.addressed(text, **runtime.options))
    except (KirosError, KeyboardInterrupt, asyncio.CancelledError):
        print(t("repl.origin_unknown"), file=sys.stderr)
        return
    # A team delivery carries KiraBridge's routing note; the model gets the request only.
    request = message["body"] if message and isinstance(message.get("body"), str) else text
    outcome: dict = {}
    # Addressed turns share usage totals, never the interactive transcript.
    local_history = session.history
    if message is not None:
        session.history = []
    try:
        asyncio.run(_send(session, request, runtime, outcome, interactive=sys.stdin.isatty()))
    except (KeyboardInterrupt, asyncio.CancelledError):
        outcome = {"error": "cancelled"}
        print("\n" + t("send.cancelled", task="kirabridge tasks --state running"), file=sys.stderr)
        return
    finally:
        session.history = local_history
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


def _set_api(session: Session, argument: str, runtime: Runtime) -> None:
    try:
        offered = asyncio.run(coordinator.engines(**runtime.options))
        current = runtime.current_api(offered)
        current_agent = current.agent if current is not None else None
        if not argument:
            for route in offered:
                pointer = "*" if route.agent == current_agent else " "
                print(f"{pointer} {route.agent} ({route.kind})")
            return
        selected = next((route for route in offered if route.agent == argument), None)
        if selected is None:
            raise KirosError("repl.api_unknown")
        model = session.model if selected.agent == current_agent else None
        _check_choice(selected, model, session.tools)
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return
    if selected.agent != current_agent:
        session.reset_conversation()
    runtime.select_api(selected)
    session.model = model
    print(
        t(
            "repl.api_selected",
            agent=selected.agent,
            model=visible(model or selected.configured_model or "?"),
        )
    )


def _set_model(session: Session, argument: str, runtime: Runtime) -> None:
    engine = _engine_or_none(runtime)
    if engine is None:
        return
    if engine.kind == "groq_api":
        print(t("repl.model_fixed", model=visible(engine.configured_model or "?")))
        return
    if not argument:
        current = session.model or engine.configured_model or "?"
        print(t("model.access", agent=engine.agent))
        if engine.dispatch_error:
            print(t(engine.dispatch_error), file=sys.stderr)
        for model in engine.models:
            marks = [t("model.paid") if model.paid else t("model.free")]
            if model.price_per_million is not None:
                input_price, output_price = model.price_per_million
                marks.append(t("model.price", input=input_price, output=output_price))
            elif model.paid:
                marks.append(t("model.price_unavailable"))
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
        elif command == "/api":
            _set_api(session, argument.strip(), runtime)
        elif command == "/model":
            _set_model(session, argument.strip(), runtime)
        elif command == "/tools":
            _set_tools(session, argument.strip(), runtime)
        elif command in ("/task", "/doctor"):
            from kiros.worker import run

            try:
                run([command[1:], *shlex.split(argument)], Config(model=session.model), runtime)
            except ValueError:
                print(t("worker.plan"), file=sys.stderr)
            except SystemExit:
                # Local argparse help or syntax errors must never close a managed session.
                continue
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
    if rest and rest[0] == "account":
        from kiros.accounts import run

        return run(rest[1:])
    if rest and rest[0] == "vault":
        from kiros.vault_request import run

        return run(rest[1:])
    if rest and rest[0] in ("task", "doctor"):
        from kiros.worker import run

        return run(rest, config)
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
    if parsed.session_file is not None and _session_name(parsed.session_file) is None:
        print(t("err.session_file"), file=sys.stderr)
        return 2
    with commands.session_file_override(parsed.session_file):
        return _run_session(parsed, config)


def _run_session(parsed: argparse.Namespace, config: Config) -> int:
    if parsed.order_id is not None:
        if not ORDER_ID.fullmatch(parsed.order_id) or not parsed.principal or parsed.tools:
            print(t("order.usage"), file=sys.stderr)
            return 2
    elif parsed.allow_tool or parsed.instructions_file is not None or parsed.housekeeper:
        print(t("order.usage"), file=sys.stderr)
        return 2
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
    runtime = Runtime({"principal": principal, "config_path": parsed.bridge_config}, parsed.api)
    if parsed.order_id is not None:
        operations = tuple(sorted(set(parsed.allow_tool or ())))
        return _run_order(
            parsed.order_id,
            session,
            " ".join(parsed.prompt),
            runtime,
            operations,
            parsed.instructions_file,
            parsed.housekeeper,
        )
    if parsed.prompt:
        outcome = _run_request(session, " ".join(parsed.prompt), runtime)
        return 130 if outcome is None else (0 if outcome else 2)
    if parsed.api is not None and _engine_or_none(runtime) is None:
        return 2
    current = os.environ.get(SESSION_ENVIRONMENT)
    name = _session_name(current) if current else None
    if name:
        print(t("repl.session", session=visible(name)))
    return _repl(session, runtime)


if __name__ == "__main__":
    raise SystemExit(main())
