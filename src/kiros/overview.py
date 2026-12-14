"""Read-only projection of the KiraBridge team board and provider sessions."""

from __future__ import annotations

from kiros.errors import KirosError
from kiros.i18n import t
from kiros.text import visible

HISTORICAL = {"completed", "failed", "cancelled", "unknown"}
PAGE_SIZE = 50


def _checked(reply: dict) -> dict:
    if "error" in reply:
        error = reply["error"]
        code = error.get("code") if isinstance(error, dict) else None
        if isinstance(code, str) and code.replace("_", "").isalnum():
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

    after = 0
    while True:
        page = await invoke(
            "team_work_list", {"team_id": team_id, "after": after, "limit": PAGE_SIZE}
        )
        rows = _rows(page, "work", team_id)
        if not rows:
            break
        cursor = page.get("next_cursor")
        if type(cursor) is not int or cursor <= after:
            raise KirosError("overview.invalid")
        for row in rows:
            member(row.get("assignee"))["work"].append(_task(row))
        after = cursor
        if len(rows) < PAGE_SIZE:
            break

    # These shared records carry no authoritative token usage or spend envelope.
    return {
        "team_id": team_id,
        "coordinator": _text(team.get("coordinator")),
        "session_scope": scope,
        "members": members,
        "tokens": None,
        "budget": None,
    }


def _show(value: str | None) -> str:
    return visible(" ".join(value.split())) if value else t("overview.unknown")


def render(data: dict) -> str:
    unknown = t("overview.unknown")
    lines = [
        f"Team {_show(data['team_id'])} · {t('overview.coordinator')} {_show(data['coordinator'])}"
        f" · Tokens {unknown} · Budget {unknown}"
    ]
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
            lines.append("  " + t("overview.empty"))
            continue
        # The board is ordered by creation. Never hide open or session-linked work.
        for task in reversed(work):
            if task is not work[-1] and task["state"] in HISTORICAL and task["id"] != linked:
                continue
            title = _show(task["title"])
            if len(title) > 72:
                title = title[:71] + "…"
            lines.append(
                f"  {t('overview.task')} [{_show(task['state'])}] {_show(task['id'])} {title}"
            )
            refs = ", ".join(
                f"{key}={_show(value)[:12]}…" if key.endswith("_sha256") else _show(value)
                for key, value in task["evidence"].items()
            )
            deps = task["depends_on"]
            relation = unknown if deps is None else ", ".join(map(_show, deps)) or "—"
            if task["parent_id"]:
                relation += f" · {t('overview.parent')} {_show(task['parent_id'])}"
            lines.append(
                f"    {t('overview.blocker')} {_show(task['blocker'])}"
                f" · {t('overview.dependencies')} {relation}"
                f" · {t('overview.evidence')} {refs or unknown}"
            )
    return "\n".join(lines)
