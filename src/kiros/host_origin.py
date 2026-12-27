"""Immutable launch context. Workspace links are never evidence of live routing."""

from __future__ import annotations

from kiros import host
from kiros.errors import KirosError

FIELDS = ("team_id", "member_id", "pane_id", "bridge_team_id", "thread_id", "generation")


def _text(value):
    return value if isinstance(value, str) and value.strip() else None


def snapshot(team, member, pane_id=None):
    """Only a unique slot or an explicit member-owned slot identifies a pane."""
    from kiros.host_session import same_workspace_id as same

    panes = [
        p["id"]
        for p in team["layout"]["panes"]
        if same(p["memberID"], member["id"]) and (pane_id is None or same(p["id"], pane_id))
    ]
    if pane_id is not None and len(panes) != 1:
        raise KirosError("host.pane_unknown", pane=pane_id)
    return {
        "source": "launch",
        "team_id": team["id"],
        "member_id": member["id"],
        "pane_id": panes[0] if len(panes) == 1 else None,
        "bridge_team_id": _text(team.get("bridgeTeamID")),
        "thread_id": _text(team.get("threadID")),
    }


def workspace_snapshot(team_id, member_id, cli, env=None):
    """External owners supply local IDs only. Capture the saved context once."""
    from kiros.host_session import same_workspace_id as same

    partial = {"source": "workspace", "team_id": team_id, "member_id": member_id}
    try:
        teams = host.load(host.workspace_path(env))["teams"]
        pairs = [
            (t, m)
            for t in teams
            if same(t["id"], team_id)
            for m in t["members"]
            if same(m["id"], member_id) and m["cli"] == cli
        ]
        if len(pairs) == 1:
            return {**snapshot(*pairs[0]), "source": "workspace"}
    except (KirosError, ValueError, TypeError, AttributeError, KeyError):
        pass
    return partial


def assess(row, team=None, *, running=False, requested_pane=None):
    """Compare a historical snapshot with current metadata, without backfilling it."""
    from kiros.host_session import same_workspace_id as same

    raw = row.get("origin")
    if not isinstance(raw, dict):
        return {
            "status": "legacy" if raw is None else "incomplete",
            "origin": None,
            "live_state": "unknown",
            "changed": [],
            "missing": list(FIELDS),
        }
    source = raw.get("source")
    origin = {key: _text(raw.get(key)) for key in FIELDS}
    origin["source"] = source if source in ("launch", "workspace") else None
    # Native report_start publishes generation on the reserved row itself.
    # Preserve the gateway's exact registry digest and never amend the stored row.
    if (
        source == "workspace"
        and row.get("owner") == "swift"
        and row.get("owner_confirmed") is True
        and "reserved_at" in row
        and "generation" not in raw
    ):
        origin["generation"] = _text(row.get("generation"))
    changed = []
    for key in ("team_id", "member_id"):
        if origin[key] and not same(origin[key], row.get(key)):
            changed.append(key)
    if origin["generation"] and origin["generation"] != row.get("generation"):
        changed.append("generation")
    if team is not None:
        for key, saved in (("bridge_team_id", "bridgeTeamID"), ("thread_id", "threadID")):
            if key in raw and origin[key] != team.get(saved):
                changed.append(key)
        pane = origin["pane_id"]
        if pane and (
            sum(
                same(p.get("id"), pane) and same(p.get("memberID"), row.get("member_id"))
                for p in team["layout"]["panes"]
            )
            != 1
            or (requested_pane is not None and not same(pane, requested_pane))
        ):
            changed.append("pane_id")
    missing = [key for key, value in origin.items() if value is None]
    status = "unconfirmed"
    if changed:
        status = "changed"
    elif missing:
        status = "incomplete"
    elif running and team is not None and source == "launch" and row.get("owner") == "python":
        status = "matching"
    return {
        "status": status,
        "origin": origin,
        "live_state": "unknown",
        "changed": changed,
        "missing": missing,
    }
