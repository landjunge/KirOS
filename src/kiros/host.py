"""KirOS workspace host: saved teams, launch profiles and terminal layouts.

This is the portable (headless) core of the KirOS CLI session host. It reads and
writes the same workspace document as the native Family surface
(``~/.config/kirabridge/kiros-workspace.json``, ``{version, workspace}``) so the
terminal, the Mac app and other platforms share one saved configuration. Teams
hold launch profiles (CLI, model, role) and a layout of reusable pane slots; the
live process and its session identity reside in the session host
(:mod:`kiros.host_session`), never in this document.

The layout engine turns a mode (single, grid, horizontal, vertical, free) plus
per-pane weights and free frames into concrete canvas fractions. Maximizing and
selecting change only the presentation; the panes and their sessions stay put.
"""

from __future__ import annotations

import fcntl
import json
import math
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from kiros.errors import KirosError

VERSION = 1
CLIS = ("codex", "claude", "qwen", "grok", "opencode", "kiros")
# The v1 workspace is shared with the native Family surface.
ROLES = ("coordinator", "worker")
ROLE_PROFILE_FIELDS = ("tasks", "permissions", "tools", "communication")
MODES = ("single", "grid", "horizontal", "vertical", "free")
BRIDGE_TEAM_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
NAME_LIMIT = 120
_EPS = 1e-9


def new_id() -> str:
    return str(uuid4()).upper()


def workspace_path(env=None) -> Path:
    if env is None:
        env = os.environ
        if not env.get("KIROS_WORKSPACE_FILE"):
            from kirabridge import paths

            if paths.layout_active() or not env.get("XDG_CONFIG_HOME"):
                return paths.config_dir() / "kiros-workspace.json"
    if env.get("KIROS_WORKSPACE_FILE"):
        return Path(env["KIROS_WORKSPACE_FILE"])
    base = env.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "kirabridge" / "kiros-workspace.json"


def empty_workspace() -> dict:
    return {"teams": [], "selectedTeamID": None}


def default_frame(offset: int = 0) -> dict:
    shift = (offset % 5) * 0.05
    return {"x": 0.05 + shift, "y": 0.06 + shift, "width": 0.68, "height": 0.68}


def _finite_positive(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def _fits_canvas(frame: dict) -> bool:
    x, y = frame.get("x"), frame.get("y")
    w, h = frame.get("width"), frame.get("height")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (x, y, w, h)):
        return False
    return x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= 1.0 + _EPS and y + h <= 1.0 + _EPS


def validate(workspace: dict) -> None:
    """Mirror the native store's rules; raise KirosError on the first violation."""
    if not isinstance(workspace, dict) or not isinstance(workspace.get("teams"), list):
        raise KirosError("host.store_invalid")
    teams = workspace["teams"]
    seen_teams: set[str] = set()
    seen_members: set[str] = set()
    seen_panes: set[str] = set()
    for team in teams:
        tid = team.get("id")
        if not isinstance(tid, str) or tid in seen_teams:
            raise KirosError("host.duplicate_id")
        seen_teams.add(tid)
        name = team.get("name")
        if not isinstance(name, str) or not name.strip():
            raise KirosError("host.team_name")
        bridge = team.get("bridgeTeamID")
        if bridge is not None and (
            not isinstance(bridge, str) or not BRIDGE_TEAM_ID.fullmatch(bridge)
        ):
            raise KirosError("host.bridge_team_id")
        members = team.get("members")
        if not isinstance(members, list):
            raise KirosError("host.store_invalid")
        coordinators = 0
        member_ids: set[str] = set()
        for member in members:
            mid = member.get("id")
            if not isinstance(mid, str) or mid in seen_members:
                raise KirosError("host.duplicate_id")
            seen_members.add(mid)
            member_ids.add(mid)
            if member.get("cli") not in CLIS:
                raise KirosError("host.cli")
            if member.get("role") not in ROLES:
                raise KirosError("host.role")
            if member.get("role") == "coordinator":
                coordinators += 1
            model = member.get("model")
            if model is not None and not isinstance(model, str):
                raise KirosError("host.store_invalid")
        if coordinators > 1:
            raise KirosError("host.coordinators")
        layout = team.get("layout")
        if not isinstance(layout, dict) or layout.get("mode") not in MODES:
            raise KirosError("host.mode")
        panes = layout.get("panes")
        if not isinstance(panes, list):
            raise KirosError("host.store_invalid")
        for pane in panes:
            pid = pane.get("id")
            if not isinstance(pid, str) or pid in seen_panes:
                raise KirosError("host.duplicate_id")
            seen_panes.add(pid)
            if pane.get("memberID") not in member_ids:
                raise KirosError("host.member_missing")
            if not isinstance(pane.get("frame"), dict) or not _fits_canvas(pane["frame"]):
                raise KirosError("host.frame")
            if not _finite_positive(pane.get("horizontalWeight")) or not _finite_positive(
                pane.get("verticalWeight")
            ):
                raise KirosError("host.weight")
        selected = layout.get("selectedPaneID")
        if selected is not None and selected not in {p.get("id") for p in panes}:
            raise KirosError("host.pane_missing")
    selected_team = workspace.get("selectedTeamID")
    if selected_team is not None and selected_team not in seen_teams:
        raise KirosError("host.team_missing")


def _require_private(path: Path) -> None:
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise KirosError("host.store_private", path=path)


@contextmanager
def _locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = path.parent / f".{path.name}.lock"
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        _require_private(Path(lock))
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def load(path: Path | None = None) -> dict:
    path = workspace_path() if path is None else path
    try:
        _require_private(path)
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty_workspace()
    except (OSError, ValueError):
        raise KirosError("host.store_unreadable", path=path) from None
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise KirosError("host.store_version", path=path)
    workspace = data.get("workspace")
    validate(workspace)
    return workspace


def _write(workspace: dict, expected: dict, path: Path) -> None:
    """Validate, check optimistic concurrency and replace atomically. Caller holds the lock."""
    validate(workspace)
    if load(path) != expected:
        raise KirosError("host.store_changed")
    payload = json.dumps(
        {"version": VERSION, "workspace": workspace},
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    fd, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def save(workspace: dict, *, expected: dict, path: Path | None = None) -> None:
    """Atomic, private, optimistic-concurrency save (same contract as the app)."""
    path = workspace_path() if path is None else path
    with _locked(path):
        _write(workspace, expected, path)


@contextmanager
def edit(path: Path | None = None):
    """Load, mutate under one held lock, then save; a concurrent change aborts the save."""
    path = workspace_path() if path is None else path
    with _locked(path):
        workspace = load(path)
        expected = json.loads(json.dumps(workspace))
        yield workspace
        if workspace != expected:
            _write(workspace, expected, path)


def find_team(workspace: dict, team_id: str) -> dict:
    for team in workspace["teams"]:
        if team["id"] == team_id:
            return team
    raise KirosError("host.team_unknown", team=team_id)


def find_member(team: dict, member_id: str) -> dict:
    for member in team["members"]:
        if member["id"] == member_id:
            return member
    raise KirosError("host.member_unknown", member=member_id)


def find_pane(team: dict, pane_id: str) -> dict:
    for pane in team["layout"]["panes"]:
        if pane["id"] == pane_id:
            return pane
    raise KirosError("host.pane_unknown", pane=pane_id)


def create_team(
    workspace: dict, name: str, *, thread_id=None, bridge_team_id=None, team_id=None
) -> dict:
    if not isinstance(name, str) or not name.strip() or len(name) > NAME_LIMIT:
        raise KirosError("host.team_name")
    team = {
        "id": team_id if team_id is not None else new_id(),
        "name": name.strip(),
        "threadID": thread_id,
        "bridgeTeamID": bridge_team_id,
        "members": [],
        "layout": {"mode": "single", "panes": [], "selectedPaneID": None},
    }
    workspace["teams"].append(team)
    workspace["selectedTeamID"] = team["id"]
    return team


def delete_team(workspace: dict, team_id: str) -> None:
    team = find_team(workspace, team_id)
    workspace["teams"].remove(team)
    if workspace.get("selectedTeamID") == team_id:
        workspace["selectedTeamID"] = workspace["teams"][0]["id"] if workspace["teams"] else None


def team_role_profiles(config_path: str | None = None) -> list[dict] | None:
    """Read selectable profiles. Only an older facade without the export returns None."""
    from kirabridge import kiros_api

    if not hasattr(kiros_api, "team_role_profiles"):
        return None
    try:
        config = kiros_api.load_bridge_config(config_path) if config_path else None
        profiles = kiros_api.team_role_profiles(config, product="kiros")
    except Exception:
        raise KirosError("host.roles_unreadable") from None
    if not isinstance(profiles, list):
        raise KirosError("host.roles_unreadable")

    selectable = []
    seen = set()
    for profile in profiles:
        if (
            not isinstance(profile, dict)
            or not isinstance(profile.get("id"), str)
            or profile.get("scope") not in ("team", "global")
            or type(profile.get("team_selectable")) is not bool
            or any(field not in profile for field in ROLE_PROFILE_FIELDS)
        ):
            raise KirosError("host.roles_unreadable")
        role = profile["id"]
        if profile["scope"] != "team" or not profile["team_selectable"] or role not in ROLES:
            continue
        if role in seen:
            raise KirosError("host.roles_unreadable")
        seen.add(role)
        keys = ("id", "scope", "team_selectable", *ROLE_PROFILE_FIELDS, "product")
        selectable.append({key: profile[key] for key in keys if key in profile})
    return selectable


def add_member(
    team: dict, cli: str, *, model=None, role="worker", name="", member_id=None, create_pane=True
) -> dict:
    if cli not in CLIS:
        raise KirosError("host.cli")
    if role not in ROLES:
        raise KirosError("host.role")
    profiles = team_role_profiles()
    if profiles is not None and not any(profile["id"] == role for profile in profiles):
        raise KirosError("host.role_unselectable")
    if role == "coordinator" and any(m["role"] == "coordinator" for m in team["members"]):
        raise KirosError("host.coordinators")
    member = {
        "id": member_id if member_id is not None else new_id(),
        "name": name,
        "cli": cli,
        "model": model,
        "role": role,
    }
    team["members"].append(member)
    if create_pane:
        append_pane(team, member["id"])
    return member


def remove_member(team: dict, member_id: str) -> None:
    member = find_member(team, member_id)
    team["members"].remove(member)
    for pane in [p for p in team["layout"]["panes"] if p["memberID"] == member_id]:
        remove_pane(team, pane["id"])


def append_pane(team: dict, member_id: str) -> dict:
    find_member(team, member_id)
    layout = team["layout"]
    pane = {
        "id": new_id(),
        "memberID": member_id,
        "frame": default_frame(len(layout["panes"])),
        "horizontalWeight": 1.0,
        "verticalWeight": 1.0,
    }
    layout["panes"].append(pane)
    layout["selectedPaneID"] = pane["id"]
    return pane


def remove_pane(team: dict, pane_id: str) -> None:
    layout = team["layout"]
    pane = find_pane(team, pane_id)
    index = layout["panes"].index(pane)
    layout["panes"].remove(pane)
    if layout.get("selectedPaneID") == pane_id:
        rest = layout["panes"]
        layout["selectedPaneID"] = rest[min(index, len(rest) - 1)]["id"] if rest else None


def set_mode(team: dict, mode: str) -> None:
    if mode not in MODES:
        raise KirosError("host.mode")
    team["layout"]["mode"] = mode


def select_pane(team: dict, pane_id: str) -> None:
    find_pane(team, pane_id)
    team["layout"]["selectedPaneID"] = pane_id


def resize_pane(team: dict, pane_id: str, *, weight=None, frame=None) -> None:
    pane = find_pane(team, pane_id)
    if weight is not None:
        if not _finite_positive(weight):
            raise KirosError("host.weight")
        pane["horizontalWeight"] = float(weight)
        pane["verticalWeight"] = float(weight)
    if frame is not None:
        if not isinstance(frame, dict) or not _fits_canvas(frame):
            raise KirosError("host.frame")
        pane["frame"] = {k: float(frame[k]) for k in ("x", "y", "width", "height")}


def maximize(team: dict, pane_id: str | None) -> None:
    if pane_id is not None:
        find_pane(team, pane_id)
    team["layout"]["maximizedPaneID"] = pane_id


def pane_frames(team: dict) -> list[dict]:
    """Concrete canvas fractions per pane for the current mode and maximization.

    Each entry is ``{paneID, x, y, width, height, visible}``. Hidden panes keep
    their slot (and their running session); only their presentation collapses.
    """
    layout = team["layout"]
    panes = layout["panes"]
    mode = layout["mode"]
    selected = layout.get("selectedPaneID")
    maximized = layout.get("maximizedPaneID")
    frames: dict[str, dict] = {}

    if maximized is not None:
        for pane in panes:
            full = pane["id"] == maximized
            frames[pane["id"]] = _frame(0, 0, 1, 1) if full else _hidden()
    elif mode == "single":
        target = selected or (panes[0]["id"] if panes else None)
        for pane in panes:
            frames[pane["id"]] = _frame(0, 0, 1, 1) if pane["id"] == target else _hidden()
    elif mode == "free":
        for pane in panes:
            f = pane["frame"]
            frames[pane["id"]] = _frame(f["x"], f["y"], f["width"], f["height"])
    elif mode == "grid":
        count = len(panes)
        cols = math.ceil(math.sqrt(count)) if count else 1
        rows = math.ceil(count / cols) if count else 1
        for index, pane in enumerate(panes):
            row, col = divmod(index, cols)
            frames[pane["id"]] = _frame(col / cols, row / rows, 1 / cols, 1 / rows)
    elif mode in {"horizontal", "vertical"}:
        key = "horizontalWeight" if mode == "horizontal" else "verticalWeight"
        total = sum(pane[key] for pane in panes) or 1.0
        cursor = 0.0
        for pane in panes:
            share = pane[key] / total
            if mode == "horizontal":
                frames[pane["id"]] = _frame(cursor, 0, share, 1)
            else:
                frames[pane["id"]] = _frame(0, cursor, 1, share)
            cursor += share
    return [{"paneID": pane["id"], **frames.get(pane["id"], _hidden())} for pane in panes]


def _frame(x: float, y: float, width: float, height: float) -> dict:
    return {"x": x, "y": y, "width": width, "height": height, "visible": True}


def _hidden() -> dict:
    return {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0, "visible": False}
