"""Non-interactive worker role (SPEC K1): one KiraBridge task per process.

KiraBridge's ``kiros`` adapter starts ``kiros worker --json``, sends the prompt on
stdin and reads JSON lines from stdout: one ``started`` line, then exactly one
``result`` line. Tools follow the task's grant only: without ``--tools`` the run is
text only; with ``--tools`` reads run, and writes or commands need ``--auto-approve``
(the grant KiraBridge passes when Core allowed local tools). Nothing asks a person.

With ``--board`` and ``--order-entry`` the result is also recorded on the
ThreadDesk board through KiraBridge's ``record_completion`` hook, which writes,
reads the entry back and filters credential patterns. No worker history is kept.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path

from kirabridge.kiros_api import (
    KIROS_WORKER_PROTOCOL,
    CompletionInput,
    load_bridge_config,
    record_completion,
)

from kiros.config import parse_cost
from kiros.i18n import t
from kiros.keys import resolve_credential
from kiros.provider import (
    DEFAULT_MODEL,
    MAX_PROMPT_BYTES,
    KirosError,
    execute_prompt,
    tools_model,
    validate_model,
)
from kiros.tools import Approver, ToolHost

SUMMARY_LIMIT = 1500


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kiros worker", description=t("worker.description"))
    p.add_argument("--json", action="store_true", help=t("worker.help.json"))
    p.add_argument("--model", default=DEFAULT_MODEL, help=t("help.model"))
    p.add_argument("--allow-paid", action="store_true", help=t("help.allow_paid"))
    p.add_argument("--max-cost", type=_cost, default=Decimal("0"), help=t("help.max_cost"))
    p.add_argument("--tools", action="store_true", help=t("help.tools"))
    p.add_argument("--auto-approve", action="store_true", help=t("help.auto_approve"))
    p.add_argument("--board", help=t("worker.help.board"))
    p.add_argument("--order-entry", help=t("worker.help.order_entry"))
    p.add_argument("--task-id", default="kiros-worker", help=t("worker.help.task_id"))
    p.add_argument("--workspace", help=t("worker.help.workspace"))
    p.add_argument("--actor", default="KirOS worker", help=t("worker.help.actor"))
    return p


def _cost(value: str) -> Decimal:
    try:
        return parse_cost(value)
    except ValueError:
        raise argparse.ArgumentTypeError(t("cost.arg")) from None


def _emit(kind: str, **values: object) -> None:
    line = {"kiros_worker": KIROS_WORKER_PROTOCOL, "type": kind, **values}
    sys.stdout.write(json.dumps(line, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _read_prompt() -> str:
    data = sys.stdin.buffer.read(MAX_PROMPT_BYTES + 1)
    if len(data) > MAX_PROMPT_BYTES:
        raise KirosError("err.prompt_too_big")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise KirosError("worker.prompt_encoding") from None


def summary_of(text: str) -> str:
    """One line for the board hook; the hook itself rejects credential patterns."""
    return " ".join(text.split())[:SUMMARY_LIMIT] or "-"


def complete(args: argparse.Namespace, *, success: bool, text: str) -> dict:
    """Record the outcome via KiraBridge's hook and return its read-back evidence."""
    workspace = args.workspace
    if not workspace:
        workspace = load_bridge_config(None).threaddesk.workspace
    if not workspace:
        raise KirosError("worker.no_workspace")
    try:
        record = CompletionInput(
            board_id=args.board,
            order_entry_id=args.order_entry,
            task_id=args.task_id,
            status="completed" if success else "failed",
            summary=summary_of(text),
            actor=args.actor,
        )
    except ValueError:
        # KiraBridge's validator: bad ids, control characters or a credential pattern.
        raise KirosError("worker.completion_rejected") from None
    stored = record_completion(str(workspace), record, claim_next=False)
    completion = stored["completion"]
    if completion.get("storage_confirmed") is not True:
        raise KirosError("worker.unconfirmed")
    return {
        key: completion[key]
        for key in ("entry_id", "ordinal", "content_sha256", "storage_confirmed", "duplicate")
        if key in completion
    }


async def _execute(args: argparse.Namespace, prompt: str, credential):
    paid = validate_model(args.model, allow_paid=args.allow_paid, max_cost=args.max_cost)
    host = None
    if args.tools:
        # Nobody can answer a refusal here: a free model without tools runs on the
        # default tool model instead; the result line names the model used.
        args.model = tools_model(args.model)
        # Never interactive: writes and commands run only with the passed grant.
        approver = Approver(auto_approve=args.auto_approve, interactive=False)
        host = ToolHost(Path.cwd(), approve=approver)
    return await execute_prompt(
        prompt,
        model=args.model,
        allow_paid=paid,
        remaining_budget=args.max_cost,
        tool_host=host,
        credential=credential,
    )


def run(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    if bool(args.board) != bool(args.order_entry):
        print(t("worker.board_pair"), file=sys.stderr)
        return 2
    _emit("started")
    values: dict[str, object] = {"success": False, "text": "", "model": args.model}
    try:
        prompt = _read_prompt()
        credential = resolve_credential()
        result = asyncio.run(_execute(args, prompt, credential))
        values.update(
            success=result.success,
            text=result.text,
            model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            reported_cost_usd=(
                None if result.reported_cost_usd is None else str(result.reported_cost_usd)
            ),
        )
    except KirosError as exc:
        values["error"] = exc.key
        print(str(exc), file=sys.stderr)
    except Exception:
        values["error"] = "send.unconfirmed"
        print(t("send.unconfirmed"), file=sys.stderr)
    if args.board:
        try:
            values["completion"] = complete(
                args, success=values["success"] is True, text=str(values["text"])
            )
        except KirosError as exc:
            values.update(success=False, completion_error=exc.key)
            print(str(exc), file=sys.stderr)
        except Exception as exc:
            code = getattr(exc, "code", None)
            values.update(
                success=False,
                completion_error=code if isinstance(code, str) else "worker.completion_failed",
            )
            print(t("worker.completion_failed"), file=sys.stderr)
    _emit("result", **values)
    return 0 if values["success"] is True else 2
