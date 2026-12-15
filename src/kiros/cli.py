"""Command line entry point: KirOS, the fourth CLI agent of the KiraBridge family."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import stat
import sys
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

from kiros import __version__, commands, coordinator, speech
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
    parser.add_argument("--instructions-file", metavar="FILE", help=t("help.instructions_file"))
    parser.add_argument("--order-profile", metavar="PROFILE", help=t("help.order_profile"))
    parser.add_argument("--speech-file", metavar="MP3", help=t("help.speech_file"))
    parser.add_argument("--recover-speech", metavar="TASK_ID", help=t("speech.recover_help"))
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


@dataclass(frozen=True)
class ChainStep:
    profile: str
    text: str | None
    target: Path | None
    operations: tuple[str, ...]


@dataclass(frozen=True)
class ChainPause:
    steps: tuple[ChainStep, ...]
    offset: int
    history: tuple[tuple[str, str], ...]


class Runtime:
    """The API profile selected for turns in the current KirOS process."""

    def __init__(self, options: dict, agent: str | None = None):
        self.options = options
        self._agent = agent
        self.chain_defaults: dict[str, str] = {}
        self.chain_pause: ChainPause | None = None
        self._engine: coordinator.Engine | None = None

    async def engine(self) -> coordinator.Engine:
        if self._engine is None:
            self._engine = await coordinator.engine(agent=self._agent, **self.options)
        return self._engine

    def current_api(self, offered: tuple[coordinator.Engine, ...]) -> coordinator.Engine | None:
        return self._engine or coordinator.default_engine(offered)

    def select_api(self, engine: coordinator.Engine) -> None:
        self._engine = engine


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
    provider_error: dict = field(default_factory=dict)
    speech_file: str | None = None


async def execute_turn(
    session: Session,
    text: str,
    runtime: Runtime,
    *,
    operations: tuple[str, ...] | None = None,
    task_id: str | None = None,
    on_approval=None,
    speech_file: Path | None = None,
) -> TurnResult:
    """Execute one turn for either surface, with no terminal output or history writes."""
    prompt = text if speech_file else session.prompt_for(text)
    if not text.strip():
        return TurnResult(task_id, error="failed", detail=KirosError("err.prompt_empty"))
    if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        return TurnResult(task_id, error="failed", detail=KirosError("err.prompt_too_big"))
    wait_for_approval = task_id is None
    use_tools = session.tools if operations is None else bool(operations)
    model = session.model
    try:
        engine = await runtime.engine()
        if speech_file:
            if not engine.speech_model:
                raise KirosError("speech.unavailable")
            if model is not None and model != engine.speech_model:
                raise KirosError("speech.model")
            if use_tools:
                raise KirosError("speech.tools")
            model = engine.speech_model
        else:
            _check_choice(engine, model, use_tools)
        if operations is not None and not set(operations).issubset(engine.tool_operations):
            raise KirosError("order.tool_unavailable")
        if use_tools:
            _check_workdir(Path.cwd())
        if operations is None:
            operations = engine.tool_operations if use_tools else ()
        options = dict(runtime.options)
        if speech_file:
            options["output"] = "speech"
        if not wait_for_approval:
            options.update(task_id=task_id, wait_for_approval=False)
        task = await coordinator.ask(
            engine.agent,
            prompt,
            cwd=os.getcwd(),
            timeout=TURN_TIMEOUT,
            on_approval=on_approval,
            model=model,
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
        provider = _provider_error(task)
        return TurnResult(
            task_id,
            evidence=evidence,
            state=state,
            error=code,
            detail=KirosError("send.failed", code=code),
            hint=_provider_hint(provider, state),
            provider_error=provider,
        )
    if speech_file:
        try:
            speech.save(speech_file, result, evidence)
        except KirosError as exc:
            return TurnResult(task_id, evidence=evidence, state=state, error=exc.key, detail=exc)
        return TurnResult(
            task_id,
            answer=t("speech.saved", path=str(speech_file)),
            evidence=evidence,
            state=state,
            success=True,
            speech_file=str(speech_file),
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


async def _send(
    session: Session,
    text: str,
    runtime: Runtime,
    outcome: dict | None = None,
    *,
    speech_file: Path | None = None,
    operations: tuple[str, ...] | None = None,
) -> bool:
    result = await execute_turn(
        session,
        text,
        runtime,
        operations=operations,
        on_approval=lambda url: print(t("send.approval", url=visible(url)), file=sys.stderr),
        speech_file=speech_file,
    )
    if outcome is not None:
        outcome["state"] = result.state
    if result.detail:
        print(str(result.detail), file=sys.stderr)
    if result.hint:
        print(result.hint, file=sys.stderr)
    if speech_file and result.state == "completed" and not result.success and result.task_id:
        print(t("speech.recover_task", task=visible(result.task_id)), file=sys.stderr)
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


def _provider_error(task: dict) -> dict:
    evidence = task.get("evidence") if isinstance(task.get("evidence"), dict) else {}
    detail = evidence.get("provider_error")
    if not isinstance(detail, dict):
        return {}
    public = {}
    provider, status = detail.get("provider"), detail.get("http_status")
    category = detail.get("category")
    if provider in ("openrouter", "groq"):
        public["provider"] = provider
    if type(status) is int and 100 <= status <= 599:
        public["http_status"] = status
    if isinstance(category, str) and category in {*PROVIDER_HINTS, "provider"}:
        public["category"] = category
    return public


def _provider_hint(provider: dict, state: str | None) -> str | None:
    """A plain sentence for a provider refusal KiraBridge classified."""
    key = PROVIDER_HINTS.get(provider.get("category"))
    if key is None:
        return None
    text = t(key)
    if state == "unknown":
        text += " " + t("send.partial")
    return text


def _run_request(
    session: Session,
    text: str,
    runtime: Runtime,
    *,
    speech_file: Path | None = None,
    outcome: dict | None = None,
    operations: tuple[str, ...] | None = None,
) -> bool | None:
    """Run one turn; Ctrl-C stops waiting (None). An accepted task is never resent."""
    try:
        return asyncio.run(
            _send(session, text, runtime, outcome, speech_file=speech_file, operations=operations)
        )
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


def _run_order(
    order_id: str,
    session: Session,
    text: str,
    runtime: Runtime,
    operations: tuple[str, ...],
    instructions_file: str | None,
    speech_path: str | None = None,
) -> int:
    task_id = order_task_id(order_id, runtime.options["principal"])
    status = 0
    try:
        if instructions_file is not None:
            text = _order_prompt(text, instructions_file)
        speech_file = speech.destination(speech_path) if speech_path else None
        result = asyncio.run(
            execute_turn(
                session,
                text,
                runtime,
                operations=operations,
                task_id=task_id,
                speech_file=speech_file,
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
            "tollgate_decision": tollgate.get("decision") if isinstance(tollgate, dict) else None,
        },
    }
    if result.speech_file:
        receipt["speech_file"] = result.speech_file
        for key in ("audio_bytes", "audio_sha256", "mime_type"):
            receipt["evidence"][key] = evidence.get(key)
    if result.provider_error:
        receipt["evidence"]["provider_error"] = result.provider_error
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
    runtime.select_api(selected)
    session.model = model
    print(
        t(
            "repl.api_selected",
            agent=selected.agent,
            model=visible(model or selected.configured_model or "?"),
        )
    )


def _set_chain_default(argument: str, runtime: Runtime) -> None:
    parts = argument.split()
    if not parts:
        for capability in ("text", "speech"):
            profile = runtime.chain_defaults.get(capability, "—")
            print(t("chain.default", capability=capability, agent=visible(profile)))
        return
    try:
        if len(parts) != 2 or parts[0] not in {"text", "speech"}:
            raise KirosError("chain.default_usage")
        capability, profile = parts
        if profile == "-":
            runtime.chain_defaults.pop(capability, None)
        else:
            offered = asyncio.run(coordinator.engines(**runtime.options))
            route = next((route for route in offered if route.agent == profile), None)
            if route is None:
                raise KirosError("repl.api_unknown")
            if capability == "speech" and not route.speech_model:
                raise KirosError("speech.unavailable")
            runtime.chain_defaults[capability] = route.agent
        print(t("chain.default", capability=capability, agent=visible(profile)))
    except KirosError as exc:
        print(str(exc), file=sys.stderr)


def _run_chain(session: Session, argument: str, runtime: Runtime) -> None:
    try:
        if len(argument.encode("utf-8")) > MAX_PROMPT_BYTES:
            raise KirosError("err.prompt_too_big")
        try:
            steps = json.loads(argument)
        except (ValueError, RecursionError):
            raise KirosError("chain.usage") from None
        if not isinstance(steps, list) or not 2 <= len(steps) <= 8:
            raise KirosError("chain.usage")
        offered = {
            route.agent: route for route in asyncio.run(coordinator.engines(**runtime.options))
        }
        prepared = []
        targets = set()
        for step in steps:
            if (
                not isinstance(step, dict)
                or set(step) - {"api", "prompt", "speech_file", "tools"}
                or ("tools" in step and type(step["tools"]) is not bool)
                or any(
                    not isinstance(value, str) or not value.strip()
                    for key, value in step.items()
                    if key != "tools"
                )
            ):
                raise KirosError("chain.usage")
            text = step.get("prompt")
            target = speech.destination(step["speech_file"]) if "speech_file" in step else None
            if text is None and (target is None or not prepared or prepared[-1].target is not None):
                raise KirosError("chain.usage")
            if target is not None:
                if target in targets:
                    raise KirosError("speech.destination")
                targets.add(target)
            try:
                if text is not None:
                    text.encode("utf-8")
            except UnicodeEncodeError:
                raise KirosError("chain.usage") from None
            capability = "speech" if target is not None else "text"
            profile = step.get("api") or runtime.chain_defaults.get(capability)
            if profile is None:
                raise KirosError("chain.no_default", capability=capability)
            selected = offered.get(profile)
            if selected is None:
                raise KirosError("repl.api_unknown")
            use_tools = step.get("tools", session.tools if target is None else False)
            if target is None:
                _check_choice(selected, None, use_tools)
            elif not selected.speech_model:
                raise KirosError("speech.unavailable")
            elif use_tools:
                raise KirosError("speech.tools")
            operations = selected.tool_operations if use_tools else ()
            prepared.append(ChainStep(selected.agent, text, target, operations))
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return
    _dispatch_chain(session, runtime, tuple(prepared), offered)


def _dispatch_chain(session, runtime, steps, offered, offset=0):
    original_model = session.model
    workflow = Runtime(runtime.options)
    runtime.chain_pause = None
    try:
        session.model = None
        for position in range(offset, len(steps)):
            step = steps[position]
            index = position + 1
            print(t("chain.step", index=index, total=len(steps), agent=step.profile), flush=True)
            workflow.select_api(offered[step.profile])
            text = step.text if step.text is not None else session.history[-1][1]
            outcome: dict = {}
            if (
                _run_request(
                    session,
                    text,
                    workflow,
                    speech_file=step.target,
                    outcome=outcome,
                    operations=step.operations,
                )
                is True
            ):
                continue
            if outcome.get("state") == "failed" and (
                outcome.get("error") == "tollgate_budget_reached"
            ):
                runtime.chain_pause = ChainPause(steps, position, tuple(session.history))
                print(t("chain.paused", index=index), file=sys.stderr)
            else:
                print(t("chain.stopped", index=index), file=sys.stderr)
            return
    finally:
        session.model = original_model


def _resume_chain(session: Session, argument: str, runtime: Runtime) -> None:
    pause = runtime.chain_pause
    try:
        if argument or pause is None:
            raise KirosError("chain.resume_missing")
        if tuple(session.history) != pause.history:
            raise KirosError("chain.resume_context")
        offered = {
            route.agent: route for route in asyncio.run(coordinator.engines(**runtime.options))
        }
        for step in pause.steps[pause.offset :]:
            route = offered.get(step.profile)
            if route is None:
                raise KirosError("repl.api_unknown")
            if step.target is None:
                _check_choice(route, None, bool(step.operations))
                if not set(step.operations).issubset(route.tool_operations):
                    raise KirosError("order.tool_unavailable")
            elif not route.speech_model:
                raise KirosError("speech.unavailable")
            else:
                speech.destination(str(step.target))
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return
    _dispatch_chain(session, runtime, pause.steps, offered, pause.offset)


def _set_model(session: Session, argument: str, runtime: Runtime) -> None:
    engine = _engine_or_none(runtime)
    if engine is None:
        return
    if engine.kind == "groq_api":
        print(t("repl.model_fixed", model=visible(engine.configured_model or "?")))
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
        elif command == "/api":
            _set_api(session, argument.strip(), runtime)
        elif command == "/chain-default":
            _set_chain_default(argument.strip(), runtime)
        elif command == "/chain-resume":
            _resume_chain(session, argument.strip(), runtime)
        elif command == "/chain":
            _run_chain(session, argument.strip(), runtime)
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
    if parsed.session_file is not None and _session_name(parsed.session_file) is None:
        print(t("err.session_file"), file=sys.stderr)
        return 2
    with commands.session_file_override(parsed.session_file):
        return _run_session(parsed, config)


def _recover_speech(parsed: argparse.Namespace) -> int:
    task_id = parsed.recover_speech
    if (
        not ORDER_ID.fullmatch(task_id)
        or not parsed.speech_file
        or parsed.prompt
        or parsed.order_id is not None
        or parsed.order_profile is not None
        or parsed.instructions_file is not None
        or parsed.allow_tool
        or parsed.tools
        or parsed.model is not None
        or parsed.api is not None
        or parsed.workdir is not None
    ):
        print(t("speech.recover_usage"), file=sys.stderr)
        return 2
    try:
        path = speech.destination(parsed.speech_file)
        principal = parsed.principal or coordinator.default_principal(parsed.bridge_config)
        task = asyncio.run(
            coordinator.call(
                "task_get",
                {"task_id": task_id},
                principal=principal,
                config_path=parsed.bridge_config,
            )
        )
        result = task.get("result")
        if (
            task.get("id") != task_id
            or task.get("state") != "completed"
            or task.get("error")
            or not isinstance(result, dict)
            or not isinstance(result.get("evidence"), dict)
            or result["evidence"].get("output") != "speech"
        ):
            raise KirosError("speech.unconfirmed")
        speech.save(path, result, result["evidence"])
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (KeyboardInterrupt, asyncio.CancelledError):
        return 130
    print(t("speech.saved", path=visible(str(path))))
    return 0


def _run_session(parsed: argparse.Namespace, config: Config) -> int:
    if parsed.recover_speech is not None:
        return _recover_speech(parsed)
    if parsed.order_id is not None:
        if not ORDER_ID.fullmatch(parsed.order_id) or not parsed.principal or parsed.tools:
            print(t("order.usage"), file=sys.stderr)
            return 2
    elif (
        parsed.allow_tool
        or parsed.instructions_file is not None
        or parsed.order_profile is not None
        or parsed.speech_file is not None
    ):
        print(t("order.usage"), file=sys.stderr)
        return 2
    if parsed.workdir is not None:
        folder = Path(parsed.workdir).expanduser()
        if not folder.is_dir():
            print(t("err.workdir", path=visible(str(folder))[:256]), file=sys.stderr)
            return 2
        os.chdir(folder)
    model = parsed.model or (config.model if parsed.speech_file is None else None)
    if model is not None and not MODEL_ID.fullmatch(model):
        print(t("model.unknown", model=visible(model)[:128]), file=sys.stderr)
        return 2
    tools = config.tools if parsed.tools is None else parsed.tools
    session = Session(model=model, tools=tools)
    principal = parsed.principal or coordinator.default_principal(parsed.bridge_config)
    capability = "speech" if parsed.speech_file is not None else "text"
    api = parsed.api or config.api_defaults.get(capability)
    runtime = Runtime({"principal": principal, "config_path": parsed.bridge_config}, api)
    runtime.chain_defaults.update(config.api_defaults)
    if parsed.order_id is not None:
        profile = config.order_profiles.get(parsed.order_profile) if parsed.order_profile else None
        if parsed.order_profile and profile is None:
            print(t("order.profile_unknown"), file=sys.stderr)
            return 2
        configured_tools = profile.allow_tools if profile else ()
        operations = tuple(
            sorted(set(parsed.allow_tool if parsed.allow_tool is not None else configured_tools))
        )
        instructions_file = parsed.instructions_file
        if instructions_file is None and profile:
            instructions_file = profile.instructions_file
        return _run_order(
            parsed.order_id,
            session,
            " ".join(parsed.prompt),
            runtime,
            operations,
            instructions_file,
            parsed.speech_file,
        )
    if parsed.prompt:
        outcome = _run_request(session, " ".join(parsed.prompt), runtime)
        return 130 if outcome is None else (0 if outcome else 2)
    if api is not None and _engine_or_none(runtime) is None:
        return 2
    current = os.environ.get(SESSION_ENVIRONMENT)
    name = _session_name(current) if current else None
    if name:
        print(t("repl.session", session=visible(name)))
    return _repl(session, runtime)


if __name__ == "__main__":
    raise SystemExit(main())
