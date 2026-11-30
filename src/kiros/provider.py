"""Small caller-side bridge to the supported KiraBridge KirOS facade."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from kirabridge.kiros_api import (
    OPENROUTER_FREE_MODELS,
    OPENROUTER_MEMORY_CREDENTIAL_SOURCE,
    OPENROUTER_PAID_MODELS,
    OPENROUTER_TOOL_MODELS,
    OpenRouterAdapter,
)

from kiros.i18n import t

# Free and tool-capable, so `/tools on` works without changing the model.
DEFAULT_MODEL = "particle-ai/particle-1:free"
MAX_PROMPT_BYTES = 262_144
MAX_OUTPUT_TOKENS = 1024
TOOL_MAX_TURNS = 8
TOOL_MAX_CALLS = 16
TOOL_RESULT_BYTES = 32768
TIMEOUT = 120
TOOL_TIMEOUT = 600  # the whole tool loop, including the user's approval answers


class KirosError(Exception):
    """A safe-to-display CLI error without provider payloads or credentials.

    Carries a catalog key; the text is rendered in the active language.
    """

    def __init__(self, key: str, /, **kw: object) -> None:
        super().__init__(key)
        self.key = key
        self.kw = kw

    def __str__(self) -> str:
        return t(self.key, **self.kw)


@dataclass(frozen=True)
class TurnResult:
    text: str
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None
    reported_cost_usd: Decimal | None
    reserved_cost_usd: Decimal
    success: bool


def validate_model(model: str, *, allow_paid: bool, max_cost: Decimal) -> bool:
    if model in OPENROUTER_FREE_MODELS:
        return False
    if model not in OPENROUTER_PAID_MODELS:
        raise KirosError("err.model_unlisted")
    if not allow_paid:
        raise KirosError("err.paid_needs_flag")
    if max_cost <= 0:
        raise KirosError("err.paid_needs_cost")
    return True


def validate_tools_model(model: str) -> None:
    if model not in OPENROUTER_TOOL_MODELS:
        models = ", ".join(sorted(m for m in OPENROUTER_TOOL_MODELS if m in OPENROUTER_FREE_MODELS))
        raise KirosError("err.tools_model", models=models)


def tools_model(model: str) -> str:
    """The model for a run with tools: a free model without tools becomes the default.

    Paid models are never swapped (another model would change the cost); one
    without tools is refused like before.
    """
    if model in OPENROUTER_TOOL_MODELS:
        return model
    if model in OPENROUTER_FREE_MODELS:
        return DEFAULT_MODEL
    validate_tools_model(model)
    return model


async def execute_prompt(
    prompt: str,
    *,
    model: str,
    allow_paid: bool,
    remaining_budget: Decimal,
    credential: Callable[[], str],
    adapter_factory=OpenRouterAdapter,
    tool_host=None,
) -> TurnResult:
    """One prompt; with ``tool_host`` KiraBridge's bounded tool loop calls KirOS tools.

    Tool turns are part of the same request: a paid run reserves its cost upper bound
    for every turn against the remaining session ceiling.
    """
    paid = validate_model(model, allow_paid=allow_paid, max_cost=remaining_budget)
    if tool_host is not None:
        validate_tools_model(model)
    if not prompt.strip():
        raise KirosError("err.prompt_empty")
    if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise KirosError("err.prompt_too_big")

    # Busy free models fall back to the other pinned free models; never for paid.
    fallbacks = [] if paid else sorted(m for m in OPENROUTER_FREE_MODELS if m != model)
    if tool_host is not None:
        fallbacks = [m for m in fallbacks if m in OPENROUTER_TOOL_MODELS]
    tools = list(tool_host.names) if tool_host is not None else []
    config = SimpleNamespace(
        model=model,
        openrouter_fallback_models=fallbacks,
        openrouter_max_prompt_bytes=MAX_PROMPT_BYTES,
        openrouter_max_output_tokens=MAX_OUTPUT_TOKENS,
        openrouter_max_turns=TOOL_MAX_TURNS if tools else 1,
        openrouter_max_tool_calls=TOOL_MAX_CALLS if tools else 1,
        openrouter_max_tool_result_bytes=TOOL_RESULT_BYTES,
        openrouter_allow_paid=paid,
        openrouter_paid_max_prompt_bytes=MAX_PROMPT_BYTES if paid else None,
        openrouter_paid_max_output_tokens=MAX_OUTPUT_TOKENS if paid else None,
        openrouter_paid_max_cost_usd=remaining_budget if paid else None,
        # The key reaches the adapter only through this in-memory callable
        # (kiros.keys.Credential); never argv, environment or config files.
        openrouter_credential_source=OPENROUTER_MEMORY_CREDENTIAL_SOURCE,
        openrouter_credential_provider=credential,
        api_key_env="OPENROUTER_API_KEY",
        openrouter_mcp_tools=tools,
        openrouter_mcp_operations=[],
        openrouter_mcp_read_roots=[],
    )
    args = SimpleNamespace(
        agent="kiros",
        prompt=prompt,
        timeout=TOOL_TIMEOUT if tools else TIMEOUT,
        cwd=str(Path.cwd()),
        mcp_grants=[],
        mcp_operations=[],
        mcp_read_roots=[],
    )

    async def no_op(_event: dict[str, Any]) -> None:
        return None

    try:
        adapter = adapter_factory() if tool_host is None else adapter_factory(tool_host=tool_host)
        result = await adapter.execute({"id": "kiros"}, args, config, [], no_op, no_op)
    except Exception as exc:
        raise _provider_error(exc, free=not paid) from None

    if not isinstance(result, dict) or not isinstance(result.get("evidence"), dict):
        raise KirosError("err.unconfirmed")
    evidence = result["evidence"]
    text = result.get("text")
    if not isinstance(text, str) or not text.strip():
        raise KirosError("err.no_text")
    reported_cost = _decimal_or_none(evidence.get("reported_cost_usd"))
    reserved_value = _decimal_or_none(evidence.get("paid_cost_upper_bound_usd"))
    reserved = (
        remaining_budget if paid and reserved_value is None else reserved_value or Decimal("0")
    )
    return TurnResult(
        text=text,
        model=str(evidence.get("selected_model") or model),
        prompt_tokens=_token_or_none(evidence.get("prompt_tokens")),
        completion_tokens=_token_or_none(evidence.get("completion_tokens")),
        reported_cost_usd=reported_cost,
        reserved_cost_usd=reserved,
        success=result.get("success") is True,
    )


def _decimal_or_none(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except Exception:
        return None
    return parsed if parsed.is_finite() and parsed >= 0 else None


def _token_or_none(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


_CATEGORIES = {"rate_limit", "authentication", "payment"}


def _provider_error(exc: Exception, *, free: bool) -> KirosError:
    """Map a KiraBridge error to a safe message; never uses exception text."""
    info = getattr(exc, "provider_error", None)
    category = info.get("category") if isinstance(info, dict) else None
    if category in _CATEGORIES:
        status = info.get("http_status")
        status = status if type(status) is int and 100 <= status <= 599 else "?"
        key = f"err.{category}" + ("_free" if category == "rate_limit" and free else "")
        return KirosError(key, status=status)
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code.replace("_", "").isalnum():
        return KirosError("err.failed_code", code=code)
    return KirosError("err.failed")
