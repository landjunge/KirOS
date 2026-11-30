"""`kiros models sync`: check the pinned model list against OpenRouter's public catalog.

The list stays pinned in KiraBridge (SPEC section 8, item 4). This command only reads
the public catalog (no key is sent), checks prices and tool support of every pinned
model and names free tool-capable candidates. Nothing is adopted: a change to the
list is a reviewed KiraBridge change that needs the user's explicit approval.
"""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from kirabridge.kiros_api import (
    OPENROUTER_DEEPSEEK_MAX_PRICE,
    OPENROUTER_FREE_MODELS,
    OPENROUTER_PAID_MODELS,
    OPENROUTER_TOOL_MODELS,
)

from kiros.provider import KirosError
from kiros.tools import visible

MODELS_API = "https://openrouter.ai/api/v1/models"
MAX_CATALOG_BYTES = 4194304
TIMEOUT = 20
MAX_CANDIDATES = 10
ID_LIMIT = 120
MILLION = Decimal(1000000)


@dataclass
class Report:
    problems: list[tuple[str, dict]] = field(default_factory=list)
    notes: list[tuple[str, dict]] = field(default_factory=list)
    ok: list[str] = field(default_factory=list)
    candidates: list[tuple[str, int]] = field(default_factory=list)


def fetch_catalog(opener=urllib.request.urlopen) -> list[dict]:
    """The public catalog; bounded, and without any credential."""
    request = urllib.request.Request(MODELS_API, headers={"Accept": "application/json"})
    try:
        with opener(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_CATALOG_BYTES + 1)
    except Exception:
        raise KirosError("sync.unreachable") from None
    if len(raw) > MAX_CATALOG_BYTES:
        raise KirosError("sync.invalid")
    try:
        data = json.loads(raw).get("data")
    except (ValueError, AttributeError, UnicodeDecodeError):
        raise KirosError("sync.invalid") from None
    if not isinstance(data, list):
        raise KirosError("sync.invalid")
    return [item for item in data if isinstance(item, dict) and isinstance(item.get("id"), str)]


def _per_million(pricing: object, key: str) -> Decimal | None:
    value = pricing.get(key) if isinstance(pricing, dict) else None
    try:
        price = Decimal(str(value)) * MILLION
    except (InvalidOperation, ValueError):
        return None
    return price if price.is_finite() and price >= 0 else None


def _tools(item: dict) -> bool:
    params = item.get("supported_parameters")
    return isinstance(params, list) and "tools" in params


def _name(text: str) -> str:
    return visible(" ".join(text.split()))[:ID_LIMIT]


def _price(value: Decimal) -> str:
    return f"{value.normalize():f}"


def compare(catalog: list[dict]) -> Report:
    report = Report()
    by_id = {item["id"]: item for item in catalog}
    for model in sorted(OPENROUTER_FREE_MODELS | OPENROUTER_PAID_MODELS):
        item = by_id.get(model)
        if item is None:
            report.problems.append(("sync.missing", {"model": model}))
            continue
        before = len(report.problems)
        prompt = _per_million(item.get("pricing"), "prompt")
        completion = _per_million(item.get("pricing"), "completion")
        if prompt is None or completion is None:
            report.problems.append(("sync.no_price", {"model": model}))
        elif model in OPENROUTER_FREE_MODELS:
            if prompt or completion:
                report.problems.append(
                    (
                        "sync.not_free",
                        {
                            "model": model,
                            "prompt": _price(prompt),
                            "completion": _price(completion),
                        },
                    )
                )
        else:
            ceiling_in = Decimal(str(OPENROUTER_DEEPSEEK_MAX_PRICE["prompt"]))
            ceiling_out = Decimal(str(OPENROUTER_DEEPSEEK_MAX_PRICE["completion"]))
            if prompt > ceiling_in or completion > ceiling_out:
                report.problems.append(
                    (
                        "sync.over_ceiling",
                        {
                            "model": model,
                            "prompt": _price(prompt),
                            "completion": _price(completion),
                            "max_prompt": _price(ceiling_in),
                            "max_completion": _price(ceiling_out),
                        },
                    )
                )
        pinned_tools = model in OPENROUTER_TOOL_MODELS
        if pinned_tools and not _tools(item):
            report.problems.append(("sync.tools_lost", {"model": model}))
        elif not pinned_tools and _tools(item):
            report.notes.append(("sync.tools_new", {"model": model}))
        if len(report.problems) == before:
            report.ok.append(model)
    pinned = OPENROUTER_FREE_MODELS | OPENROUTER_PAID_MODELS
    free_tools = []
    for item in catalog:
        if item["id"] in pinned or not item["id"].endswith(":free") or not _tools(item):
            continue
        if _per_million(item.get("pricing"), "prompt") != 0:
            continue
        if _per_million(item.get("pricing"), "completion") != 0:
            continue
        context = item.get("context_length")
        context = context if isinstance(context, int) and context > 0 else 0
        free_tools.append((_name(item["id"]), context))
    free_tools.sort(key=lambda pair: (-pair[1], pair[0]))
    report.candidates = free_tools[:MAX_CANDIDATES]
    return report


def sync(fetch=None) -> int:
    """Print the check; 0 when every pinned model is fine, 1 on a problem, 2 on error."""
    import sys

    from kiros.i18n import t

    try:
        report = compare((fetch or fetch_catalog)())
    except KirosError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(t("sync.source", url=MODELS_API))
    for model in report.ok:
        print("  " + t("sync.ok", model=model))
    for key, values in report.problems:
        print("  " + t(key, **values))
    for key, values in report.notes:
        print("  " + t(key, **values))
    if report.candidates:
        print(t("sync.candidates"))
        for model, context in report.candidates:
            print(f"  {model}" + (t("sync.context", tokens=context) if context else ""))
    print(t("sync.adopt"))
    return 1 if report.problems else 0
