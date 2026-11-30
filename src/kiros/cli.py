"""Command line entry point for KirOS."""

from __future__ import annotations

import argparse
import asyncio
import sys
from decimal import Decimal

from kirabridge.kiros_api import OPENROUTER_FREE_MODELS, OPENROUTER_PAID_MODELS

from kiros import __version__, commands
from kiros.config import Config, load_config, parse_cost
from kiros.i18n import LANGUAGES, set_language, t
from kiros.keys import key_status, resolve_credential
from kiros.provider import DEFAULT_MODEL, KirosError, execute_prompt, validate_model
from kiros.session import Session

try:  # line editing for input(); no history file is ever persisted
    import readline  # noqa: F401
except ImportError:  # pragma: no cover - e.g. Windows
    pass


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kiros", description=t("help.description"), epilog=t("help.subcommands")
    )
    parser.add_argument("--version", action="version", version=f"kiros {__version__}")
    parser.add_argument("--model", default=None, help=t("help.model"))
    parser.add_argument("--max-cost", type=_cost, default=None, help=t("help.max_cost"))
    parser.add_argument(
        "--allow-paid",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=t("help.allow_paid"),
    )
    parser.add_argument("--lang", choices=LANGUAGES, default=None, help=t("help.lang"))
    parser.add_argument("prompt", nargs="*", help=t("help.prompt"))
    return parser


def _cost(value: str) -> Decimal:
    try:
        return parse_cost(value)
    except ValueError:
        parsed = None
        try:
            parsed = Decimal(value)
        except Exception:
            pass
        key = "cost.range" if parsed is not None and parsed.is_finite() else "cost.arg"
        raise argparse.ArgumentTypeError(t(key)) from None


def _print_models() -> None:
    print(t("models.free"))
    for model in sorted(OPENROUTER_FREE_MODELS):
        print(f"  {model}")
    print(t("models.paid"))
    for model in sorted(OPENROUTER_PAID_MODELS):
        print(f"  {model}")


def _cost_status(session: Session) -> str:
    actual = (
        f"${session.reported_cost_usd:.6f} USD"
        if session.reported_cost_known
        else t("cost.unknown")
    )
    return t(
        "cost.status",
        actual=actual,
        ceiling=f"{session.max_cost:.6f}",
        remaining=f"{session.remaining_budget:.6f}",
    )


def _footer(session: Session, result) -> str:
    tokens = (
        t("footer.tokens", prompt=result.prompt_tokens, completion=result.completion_tokens)
        if result.prompt_tokens is not None and result.completion_tokens is not None
        else t("footer.tokens_unknown")
    )
    if result.reported_cost_usd is None:
        cost = t("footer.cost_unknown")
    else:
        cost = f"${result.reported_cost_usd:.6f} USD"
    remaining = (
        " · " + t("footer.remaining", remaining=f"{session.remaining_budget:.6f}")
        if session.max_cost
        else ""
    )
    return f"{result.model} · {tokens} · {cost}{remaining}"


def _is_paid(session: Session) -> bool:
    return session.model not in OPENROUTER_FREE_MODELS and session.allow_paid


def _check_budget(session: Session) -> None:
    """Refuse a paid request before sending when the session ceiling is used up."""
    if session.model in OPENROUTER_PAID_MODELS and session.max_cost > 0:
        if session.remaining_budget <= 0:
            raise KirosError("err.budget_exhausted")


_NOT_SENT = {"err.budget_exhausted"}


async def _send(session: Session, text: str) -> bool:
    try:
        _check_budget(session)
        validate_model(
            session.model, allow_paid=session.allow_paid, max_cost=session.remaining_budget
        )
        prompt = session.prompt_for(text)
        result = await execute_prompt(
            prompt,
            model=session.model,
            allow_paid=session.allow_paid,
            remaining_budget=session.remaining_budget,
            credential=session.credential,
        )
    except KirosError as exc:
        if _is_paid(session) and exc.key not in _NOT_SENT:
            session.reserve_unknown_paid_attempt()
        print(str(exc), file=sys.stderr)
        return False
    except Exception:
        # An unclassified provider error may follow a transmitted request. Fail
        # closed for paid use and do not expose raw exception/provider details.
        if _is_paid(session):
            session.reserve_unknown_paid_attempt()
        print(t("send.unconfirmed"), file=sys.stderr)
        return False

    session.record(text, result)
    print(result.text)
    if not result.success:
        print(t("send.incomplete"), file=sys.stderr)
    print(_footer(session, result))
    return result.success


def _run_request(session: Session, text: str) -> bool | None:
    """Run one request; Ctrl-C cancels it (None). Paid cancels reserve the budget."""
    try:
        return asyncio.run(_send(session, text))
    except (KeyboardInterrupt, asyncio.CancelledError):
        # The request may already have been transmitted: outcome is uncertain.
        if _is_paid(session):
            session.reserve_unknown_paid_attempt()
        print("\n" + t("send.cancelled"), file=sys.stderr)
        return None


def _select_model(session: Session, value: str) -> None:
    validate_model(value, allow_paid=session.allow_paid, max_cost=session.remaining_budget)
    session.model = value


def _repl(session: Session) -> int:
    while True:
        try:
            line = input("kiros> ").strip()
        except EOFError:
            print()
            return 0
        except KeyboardInterrupt:
            print()
            return 0
        if not line:
            continue
        command, _, argument = line.partition(" ")
        if command == "/quit":
            return 0
        if command == "/help":
            print(t("repl.help"))
            continue
        if command == "/cost":
            print(_cost_status(session))
            continue
        if command == "/new":
            session.reset_conversation()
            print(t("repl.new"))
            continue
        if command == "/model":
            if not argument:
                print(session.model)
                continue
            try:
                _select_model(session, argument.strip())
            except KirosError as exc:
                print(str(exc), file=sys.stderr)
                continue
            print(t("repl.model", model=session.model))
            continue
        if commands.repl_command(command, argument.strip()):
            continue
        if command.startswith("/"):
            print(t("repl.unknown"), file=sys.stderr)
            continue
        _run_request(session, line)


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
    if rest == ["models"]:
        _print_models()
        return 0
    if rest == ["key", "status"]:
        try:
            lines = key_status()
        except Exception:
            lines = [t("key.status_failed")]
        print("\n".join(lines))
        return 0
    if rest and rest[0] in commands.SUBCOMMANDS:
        return commands.run(rest[0], rest[1:])

    parsed = _parser().parse_args(args)
    return _run(parsed, config)


def _run(parsed: argparse.Namespace, config: Config) -> int:
    allow_paid = parsed.allow_paid if parsed.allow_paid is not None else bool(config.allow_paid)
    max_cost = parsed.max_cost if parsed.max_cost is not None else config.max_cost or Decimal("0")
    session = Session(
        model=parsed.model or config.default_model or DEFAULT_MODEL,
        max_cost=max_cost,
        allow_paid=allow_paid,
    )
    try:
        validate_model(
            session.model, allow_paid=session.allow_paid, max_cost=session.remaining_budget
        )
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if allow_paid and max_cost <= 0:
        print(t("err.allow_paid_cost"), file=sys.stderr)
        return 2
    # Resolve the key once per session; a broker refusal ends here, before any
    # provider request (SPEC S5).
    try:
        session.credential = resolve_credential()
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception:
        print(t("key.failed"), file=sys.stderr)
        return 2
    if parsed.prompt:
        outcome = _run_request(session, " ".join(parsed.prompt))
        return 130 if outcome is None else (0 if outcome else 2)
    return _repl(session)


if __name__ == "__main__":
    raise SystemExit(main())
