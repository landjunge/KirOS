"""Read-only projection of the KiraBridge team board and provider sessions."""

from __future__ import annotations

import math
import re

from kiros.errors import KirosError
from kiros.i18n import t
from kiros.text import visible

PAGE_SIZE = 50


def _checked(reply: dict) -> dict:
    if "error" in reply:
        error = reply["error"]
        code = error.get("code") if isinstance(error, dict) else None
        if isinstance(code, str) and re.fullmatch(r"[a-zA-Z0-9_]{1,80}", code):
            raise KirosError("coord.failed_code", code=code)
        raise KirosError("overview.invalid")
    return reply


def _text(value) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _rows(page: dict, key: str, team_id: str) -> list[dict]:
    rows = _checked(page).get(key)
    if not isinstance(rows, list) or any(
        not isinstance(row, dict) or row.get("team_id") != team_id for row in rows
    ):
        raise KirosError("overview.invalid")
    return rows


async def _sessions(team_id, invoke):
    result = await invoke("team_session_get", {"team_id": team_id, "member": "*"})
    error = result.get("error")
    if isinstance(error, dict) and error.get("code") == "team_role_denied":
        own = _checked(await invoke("team_session_get", {"team_id": team_id}))
        if "session" not in own:
            raise KirosError("overview.invalid")
        rows = [] if own["session"] is None else [own["session"]]
        return "own", _rows({"sessions": rows}, "sessions", team_id)
    return "team", _rows(result, "sessions", team_id)


def _metrics(source: dict) -> dict:
    # Only explicit counters and USD amounts. Never sum a partial board or print raw metadata.
    result = {}
    for group, fields in (
        (
            "usage",
            (
                "total_tokens",
                "input_tokens",
                "output_tokens",
                "prompt_tokens",
                "completion_tokens",
            ),
        ),
        ("budget", ("limit_tokens", "remaining_tokens", "limit_usd", "spent_usd", "remaining_usd")),
    ):
        values = source.get(group)
        selected = {}
        if isinstance(values, dict):
            for key in fields:
                value = values.get(key)
                if type(value) is int and 0 <= value < 2**63:
                    selected[key] = value
                elif (
                    key.endswith("_usd")
                    and type(value) is float
                    and math.isfinite(value)
                    and value >= 0
                ):
                    selected[key] = value
        result[group] = selected or None
    return result


def _task(row: dict) -> dict:
    evidence = row.get("evidence") or {}
    if not isinstance(evidence, dict) or not _text(row.get("id")):
        raise KirosError("overview.invalid")
    # Keep references, never the underlying request, result, or raw native evidence.
    refs = {
        k: evidence[k]
        for k in ("kind", "result_sha256", "core_result_sha256")
        if _text(evidence.get(k))
    }
    core = _text(row.get("core_task_id")) or _text(evidence.get("core_task_id"))
    if core:
        refs["core_task_id"] = core
    dependencies = row.get("depends_on")
    if not isinstance(dependencies, list) or not all(_text(v) for v in dependencies):
        dependencies = None
    return {
        "id": row["id"],
        "depends_on": dependencies,
        "title": _text(row.get("title")),
        "state": _text(row.get("state")),
        "blocker": _text(row.get("error")) or _text(evidence.get("reason")),
        "parent_id": _text(row.get("parent_id")),
        "evidence": refs,
        **_metrics(row),
    }


async def read(team_id: str, invoke) -> dict:
    team = _checked(await invoke("team_get", {"team_id": team_id}))
    if team.get("id") != team_id or not isinstance(team.get("members"), dict):
        raise KirosError("overview.invalid")
    members = {}

    def member(name):
        if not _text(name):
            raise KirosError("overview.invalid")
        return members.setdefault(name, {"session": None, "work": []})

    for name, profile in team["members"].items():
        if not isinstance(profile, dict):
            raise KirosError("overview.invalid")
        if profile.get("active") is True:
            member(name)["role"] = _text(profile.get("role"))

    scope, sessions = await _sessions(team_id, invoke)
    for row in sessions:
        if row.get("state") == "cleared":
            continue
        entry = member(row.get("principal"))
        if entry["session"] is not None:
            raise KirosError("overview.invalid")
        entry["session"] = {k: _text(row.get(k)) for k in ("session_id", "state", "work_id")}

    page = await invoke("team_work_list", {"team_id": team_id, "compact": True, "limit": PAGE_SIZE})
    error = page.get("error")
    if isinstance(error, dict) and (
        error.get("code") in ("invalid_arguments", "invalid_params", "unknown_tool")
        or (
            error.get("code") == "tool_error" and "compact" in str(error.get("message", "")).lower()
        )
    ):
        raise KirosError("overview.unsupported")
    _checked(page)
    # Older servers may silently ignore unknown arguments. Never follow their cursor.
    if page.get("compact") is False or ("truncated" not in page and "work" in page):
        raise KirosError("overview.unsupported")
    rows = _rows(page, "work", team_id)
    if type(page.get("truncated")) is not bool or len(rows) > PAGE_SIZE:
        raise KirosError("overview.invalid")
    for row in rows:
        member(row.get("assignee"))["work"].append(_task(row))

    return {
        "team_id": team_id,
        "coordinator": _text(team.get("coordinator")),
        "session_scope": scope,
        "members": members,
        "truncated": page["truncated"],
        "tokens": None,
        "budget": None,
    }


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _show(value: str | None, limit: int = 72) -> str:
    if not value:
        return t("overview.unknown")
    # Escape first so terminal control bytes cannot hide the truncation marker.
    clean = visible(" ".join(value.split())).encode("utf-8", "backslashreplace").decode()
    return _clip(clean, limit)


def _figures(data: dict) -> str:
    def fields(values):
        if not values:
            return t("overview.unknown")
        return ", ".join(f"{key}={value}" for key, value in values.items())

    return f"{t('overview.usage')} {fields(data['usage'])} · Budget {fields(data['budget'])}"


def render(data: dict) -> str:
    unknown = t("overview.unknown")
    lines = [
        f"Team {_show(data['team_id'])} · {t('overview.coordinator')} {_show(data['coordinator'])}"
        f" · Tokens {unknown} · Budget {unknown}"
    ]
    if data["truncated"]:
        lines.append(t("overview.truncated"))
    if data["session_scope"] == "own":
        lines.append(t("overview.own"))
    for name, member in data["members"].items():
        session = member["session"] or {}
        state = _show(session.get("state"))
        linked = session.get("work_id")
        if linked:
            state += f" → {_show(linked)}"
        lines.append(f"{_show(name)} · {t('overview.session')} {state}")
        work = member["work"]
        if not work:
            lines.append("  " + t("overview.not_shown" if data["truncated"] else "overview.empty"))
            continue
        for task in work:
            title = _show(task["title"])
            lines.append(
                f"  {t('overview.task')} [{_show(task['state'])}] {_show(task['id'])} {title}"
            )
            refs = ", ".join(
                f"{key}={_show(value)[:12]}…" if key.endswith("_sha256") else _show(value)
                for key, value in task["evidence"].items()
            )
            deps = task["depends_on"]
            relation = (
                unknown if deps is None else _clip(", ".join(map(_show, deps[:5])), 96) or "—"
            )
            if deps and len(deps) > 5:
                relation += " …"
            if task["parent_id"]:
                relation += f" · {t('overview.parent')} {_show(task['parent_id'])}"
            lines.append(
                f"    {t('overview.blocker')} {_show(task['blocker'])}"
                f" · {t('overview.dependencies')} {relation}"
                f" · {t('overview.evidence')} {refs or unknown}"
            )
            lines.append("    " + _figures(task))
    return "\n".join(lines)
