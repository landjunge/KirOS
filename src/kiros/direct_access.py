"""Read-only, account-scoped discovery and admission for a single pinned worker turn.

Bridge policy, the host and TollGate remain authoritative. No environment key,
credential material, terminal history or arbitrary adapter payload is returned.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID

from kiros import __version__, accounts, coordinator, host, host_session, team_work, worker
from kiros.config import MODEL_ID
from kiros.errors import KirosError


def _memory():
    try:
        if sys.platform == "darwin":
            vm = subprocess.check_output(["/usr/bin/vm_stat"], timeout=2, text=True)
            page = re.search(r"page size of (\d+) bytes", vm)
            counts = re.findall(r"^Pages (?:free|inactive):\s+(\d+)", vm, re.M)
            if page and counts:
                return int(page[1]) * sum(map(int, counts))
        elif sys.platform == "linux":
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return None


def capacity() -> dict:
    """One local observation. Load is normalized by logical CPUs, not CPU percent."""
    cores = os.cpu_count()
    try:
        load = os.getloadavg()[0]
    except OSError:
        load = None
    ratio = load / cores if cores and load is not None else None
    return {
        "observed_at": time.time(),
        "platform": sys.platform,
        "host": os.uname().nodename,
        "cores": cores,
        "load_1m": load,
        "load_per_core": ratio,
        "memory_available_bytes": _memory(),
        "state": "unknown" if ratio is None else "busy" if ratio >= 1 else "available",
    }


def select_location(reports: dict, allowed: list) -> str | None:
    """Recommend a host for a new job only. The caller supplies authorized locations."""
    candidates = []
    for name in allowed:
        report = reports.get(name)
        if not isinstance(report, dict) or report.get("state") in {"blocked", "unavailable"}:
            continue
        row = report.get("capacity", report)
        if not isinstance(row, dict) or row.get("state") != "available":
            continue
        ratio, stamp = row.get("load_per_core"), row.get("observed_at")
        if type(stamp) not in (int, float) or not -5 <= time.time() - stamp <= 60:
            continue
        if type(ratio) not in (int, float) or not 0 <= ratio < 1:
            continue
        memory = row.get("memory_available_bytes")
        if memory is not None and (type(memory) is not int or memory <= 0):
            continue
        candidates.append((ratio, -(memory or 0), name))
    return min(candidates)[2] if candidates else None


def _fields(row, names):
    return {key: row[key] for key in names.split() if key in row}


def _rows(data, key):
    rows = data.get(key)
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


async def _read(invoke, name, **args):
    try:
        result = await invoke(name, args)
        if isinstance(result, dict) and not result.get("error"):
            return result
    except KirosError:
        pass
    return {}


def _profile(row, principal):
    permission = (row.get("visible_handoff") or {}).get("permission") or {}
    item = _fields(
        row,
        "id kind configured_model adapter_available executable_runnable "
        "supports_local_tools execution_mode authentication_status sandbox_mode",
    )
    item["permission"] = _fields(permission, "authorized approval_required reason")
    item["authentication_status"] = row.get("authentication_status") or "unknown"
    item["skills"] = None
    item["tools"] = [
        op
        for op in row.get("tool_operations") or []
        if isinstance(op, str) and re.fullmatch(r"[a-zA-Z0-9._-]{1,120}", op)
    ]
    item.update(_fields(row, "project_rules_enabled mcp_servers_enabled supports_owned_resume"))
    item["availability"] = (
        "available"
        if row.get("adapter_available") is True
        else ("unavailable" if row.get("adapter_available") is False else "unknown")
    )
    item["models"] = []
    item["blocked_models"] = [_fields(m, "id reason paid") for m in _rows(row, "blocked_models")]
    item["access"] = "api" if str(row.get("kind")).endswith("_api") else "unknown"
    item["provider"] = row["kind"].removesuffix("_api") if item["access"] == "api" else None
    if row.get("kind") != "openrouter_api":
        return item
    item.update(worker.catalog_status(row))
    catalog = row.get("model_catalog") or {}
    if (
        row.get("diagnostic_only")
        or permission.get("principal") != principal
        or catalog.get("source") != "tollgate"
        or item.get("revision") is None
        or catalog.get("selection_source") != "tollgate_catalog_intersected_with_local_route_policy"
    ):
        return item
    try:
        (engine,) = coordinator.inventory_engines({"agents": [row]})
    except KirosError:
        return item
    item["tools"] = list(engine.tool_operations)
    for choice in _rows(row, "selectable_models"):
        name = choice.get("id")
        if not isinstance(name, str) or not MODEL_ID.fullmatch(name):
            continue
        matches = [model for model in engine.models if model.id == name]
        if len(matches) != 1 or choice.get("provider") != "openrouter":
            continue
        model = matches[0]
        if (
            type(choice.get("paid")) is not bool
            or not isinstance(choice.get("capabilities"), list)
            or "text" not in choice["capabilities"]
            or choice.get("catalog_revision") != catalog.get("catalog_revision")
            or str(choice.get("lifecycle")).lower() in {"retired", "shutdown", "deprecated_removed"}
        ):
            continue
        item["models"].append(
            {
                **_fields(
                    choice, "id provider capabilities context_tokens max_output_tokens lifecycle"
                ),
                "paid": model.paid,
                "tools": model.tools and "tools" in choice["capabilities"],
                "usd_per_million": list(model.price_per_million)
                if model.price_per_million
                else None,
            }
        )
    return item


async def _teams(invoke, principal, ids):
    source = await _read(invoke, "team_list")
    if not isinstance(source.get("teams"), list):
        return None
    teams = []
    for row in _rows(source, "teams"):
        team = _fields(row, "id name revision coordinator")
        membership = (row.get("members") or {}).get(principal) or {}
        if membership.get("active") is not True or not team.get("id"):
            continue
        team["membership"] = _fields(membership, "role availability execution")
        data = await _read(invoke, "team_kiros_sessions", team_id=team["id"])
        if data.get("team_id") == team["id"]:
            team.update(
                _fields(data, "workspace_id workspace_revision workspace_name source_status")
            )
            team["profiles"] = []
            for entry in _rows(data, "profiles"):
                profile = _fields(entry, "member_id name cli model role state reason work_state")
                profile["session"] = _fields(entry.get("session") or {}, "id generation started")
                team["profiles"].append(profile)
            if (
                ids
                and row.get("owner") == principal
                and str(team.get("workspace_id")).lower() == ids[0]
            ):
                member = next(
                    (p for p in team["profiles"] if str(p.get("member_id")).lower() == ids[1]), None
                )
                if member:
                    quoted = await _read(
                        invoke,
                        "team_kiros_models",
                        team_id=team["id"],
                        cli=member["cli"],
                        workspace_id=ids[0],
                        member_id=ids[1],
                    )
                    if quoted.get("workspace_revision") and quoted[
                        "workspace_revision"
                    ] == team.get("workspace_revision"):
                        member["quote"] = _quote(quoted)
        teams.append(team)
    return teams


def _quote(row):
    result = _fields(row, "cli status credential_status reason")
    access = row.get("worker_access")
    if isinstance(access, dict):
        result["worker_access"] = _fields(access, "state model tools profile")
    pricing = row.get("pricing") or {}
    result["usd_per_million"] = {
        model: _fields(pricing[model], "input output cache_read cache_write free")
        for model in row.get("models") or []
        if isinstance(model, str) and isinstance(pricing.get(model), dict)
    }
    return result


def _inside(path, roots):
    target = Path(path)
    return target.is_absolute() and any(
        target.resolve().is_relative_to(Path(root).resolve())
        for root in roots
        if Path(root).is_absolute()
    )


async def inventory(principal, config_path=None, *, budget_ids=None) -> dict:
    """Inspect only the authenticated caller's memberships and granted profiles."""
    result = {
        "state": "blocked",
        "principal": None,
        "session": None,
        "capacity": capacity(),
        "profiles": [],
        "clis": [],
        "teams": None,
        "roles": None,
        "skills": None,
        "workflows": [],
        "budget": {},
        "blockers": [],
    }
    try:
        ids = None
        if budget_ids:
            workspace, member = budget_ids
            ids = [str(UUID(str(x))) for x in (workspace, member)]
        async with coordinator.connection(principal=principal, config_path=config_path) as invoke:
            result["session"] = await team_work.verify_account(invoke, principal)
            result["principal"] = principal
            info = await _read(invoke, "agent_inventory")
            if not isinstance(info.get("agents"), list):
                result["blockers"].append("inventory_unavailable")
                return result
            config = coordinator.load_bridge_config(config_path)
            policy = config.principals[principal]
            result["rights"] = {
                key: list(getattr(policy, key, []))
                for key in ("roots", "read_roots", "terminal_roots", "capabilities")
            }
            result["rights"]["team_only_execution"] = policy.team_only_execution
            result["projects"] = [
                {"name": name, "path": project.path}
                for name, project in getattr(config, "projects", {}).items()
                if _inside(project.path, policy.roots)
            ]
            result["profiles"] = [
                _profile(row, principal)
                for row in _rows(info, "agents")
                if row.get("id") in policy.agents
            ]
            result["clis"] = [
                _fields(
                    row,
                    "cli agent_id adapter version probe_status "
                    "executable_runnable cli_process_observed",
                )
                for row in _rows(info, "cli_inventory")
                if not row.get("agent_id") or row["agent_id"] in policy.agents
            ]
            visible = {row.get("cli") for row in result["clis"]}
            result["host_clis"] = [
                dict(
                    cli=name,
                    executable_present=bool(shutil.which(name)),
                    bridge_visible=name in visible,
                    authentication_status="unknown",
                )
                for name in host.CLIS
            ]
            result["client_version"] = __version__
            result["teams"] = await _teams(invoke, principal, ids)
            roles = await _read(invoke, "team_role_profiles", product="kiros")
            if isinstance(roles.get("profiles"), list):
                result["roles"] = [
                    _fields(row, "id scope team_selectable tasks permissions tools communication")
                    for row in _rows(roles, "profiles")
                ]
            if result["teams"]:
                bridge_team = result["teams"][0]["id"]
                for cli in host.CLIS:
                    if cli in policy.agents:
                        data = await _read(
                            invoke, "team_kiros_models", cli=cli, team_id=bridge_team
                        )
                        if data.get("cli") == cli:
                            result.setdefault("cli_models", {})[cli] = _quote(data)
            # A caller-supplied UUID pair is not an entitlement to inspect a budget.
            if ids and any(
                "quote" in profile and str(profile.get("member_id")).lower() == ids[1]
                for team in result["teams"] or []
                if str(team.get("workspace_id")).lower() == ids[0]
                for profile in team.get("profiles", [])
            ):
                try:
                    result["budget"] = await worker.budget(invoke, ids)
                except KirosError:
                    result["budget"] = {"state": "unknown"}
                lane = config.workflow_control.openrouter_workers.get(UUID(ids[1]))
                if (
                    lane
                    and lane.workspace_id == UUID(ids[0])
                    and lane.profile in policy.agents
                    and result["budget"].get("member_id") == ids[1]
                ):
                    result["workflows"].append(
                        {
                            "id": lane.workflow_id,
                            "project_id": lane.project_id,
                            "profile": lane.profile,
                            "scope": "tollgate",
                        }
                    )
            result["state"] = "available"
    except KirosError as error:
        result["blockers"].append(error.key)
    except (ValueError, TypeError, AttributeError, KeyError):
        result["blockers"].append("inventory_invalid")
    return result


def _check_binding(spec, config, profile, ids, session, prepare, blockers):
    workspace, member = ids
    lane = config.workflow_control.openrouter_workers.get(UUID(member))
    access = spec.get("access_id")
    ref = spec.get("credential_ref")
    if (
        spec.get("provider") != "openrouter"
        or not lane
        or lane.workspace_id != UUID(workspace)
        or lane.profile != spec["api"]
        or not isinstance(access, str)
        or not access
        or not isinstance(ref, str)
        or not accounts.matches(spec.get("provider"), access, ref)
        or lane.accounts.get(access) != ref
        or list(lane.accounts.values()).count(ref) != 1
    ):
        blockers.append("credential_scope_unconfirmed")
    route = (profile.openrouter_credential_routes or {}).get(spec["model"])
    if (
        not route
        or len(route.sources) != 1
        or route.sources[0].reference != ref
        or getattr(route.sources[0], "fallback_on", ())
        or getattr(profile, "openrouter_auto_free", False)
        or profile.openrouter_fallback_models
    ):
        blockers.append("credential_route_unavailable")
    if spec.get("workflow") and (not lane or lane.workflow_id != spec["workflow"]):
        blockers.append("workflow_unavailable")
    members = [
        m
        for team in host.load()["teams"]
        if team["id"].lower() == workspace
        for m in team["members"]
        if m["id"].lower() == member
    ]
    if (
        len(members) != 1
        or members[0].get("model") != spec["model"]
        or members[0].get("cli") != "kiros"
        or members[0].get("role") != "worker"
        or members[0].get("accessReference") != {"providerID": "openrouter", "accessID": access}
    ):
        blockers.append("worker_binding_unconfirmed")
    if not prepare:
        sessions = [
            r
            for r in host_session.read_registry(private=True)
            if session in (r.get("id"), r.get("bridge_session"))
        ]
        if (
            not session
            or len(sessions) != 1
            or sessions[0].get("id") != session
            or sessions[0].get("bridge_session") != session
            or sessions[0].get("owner_confirmed") is not True
            or sessions[0].get("cli") != "kiros"
            or sessions[0].get("pid") != os.getpid()
            or sessions[0].get("state") != "running"
            or sessions[0].get("ended") is not None
            or str(sessions[0].get("member_id")).lower() != member
            or str(sessions[0].get("team_id")).lower() != workspace
        ):
            blockers.append("session_unconfirmed")


async def _prepare_price(invoke, principal, ids, model, *, required=None):
    teams = await _teams(invoke, principal, ids)
    matches = [
        p.get("quote", {})
        for team in teams or []
        if str(team.get("workspace_id")).lower() == ids[0]
        for p in team.get("profiles", [])
        if str(p.get("member_id")).lower() == ids[1]
        and p.get("cli") == "kiros"
        and p.get("role") == "worker"
        and p.get("model") == model
    ]
    if len(matches) != 1:
        return None
    quote = matches[0]
    if required:
        access = quote.get("worker_access", {})
        if (
            access.get("state") != "available"
            or access.get("model") != model
            or access.get("profile") != required["api"]
            or (required.get("tools") and access.get("tools") is not True)
        ):
            return None
    if (
        quote.get("credential_status") != "configured_access"
        or quote.get("status") != "available"
        or quote.get("cli") != "kiros"
    ):
        return None
    price = quote["usd_per_million"].get(model)
    if not price or type(price.get("free")) is not bool:
        return None
    if any(
        not isinstance(price.get(k), str)
        or not re.fullmatch(r"[0-9]{1,24}(?:\.[0-9]{1,32})?(?:[eE][+-]?[0-9]{1,2})?", price[k])
        for k in ("input", "output")
    ):
        return None
    values = tuple(Decimal(price[k]) for k in ("input", "output"))
    if (
        set(price) != {"input", "output", "free"}
        or not all(v.is_finite() and v >= 0 for v in values)
        or price["free"] != (not any(values))
    ):
        return None
    return [format(v, "f") for v in values]


def _limits(profile, free, tools):
    turns = profile.openrouter_max_turns if tools else 1
    tokens = (
        profile.openrouter_max_output_tokens if free else profile.openrouter_paid_max_output_tokens
    )
    if not free and (
        not profile.openrouter_allow_paid
        or not profile.openrouter_paid_max_cost_usd
        or not profile.openrouter_paid_max_prompt_bytes
    ):
        return None
    if not tokens or not turns:
        return None
    return {
        "max_output_tokens": tokens * turns,
        "max_microusd": 0
        if free
        else int(
            (profile.openrouter_paid_max_cost_usd * 1_000_000).to_integral_value(
                rounding=ROUND_CEILING
            )
        ),
        "max_turns": turns,
        "max_tool_calls": profile.openrouter_max_tool_calls if tools else 0,
    }


async def preflight(spec, principal, config_path=None, *, prepare=False) -> dict:
    """Check a saved access before launch, or the exact worker session before dispatch."""
    blockers = []
    result = {
        "state": "blocked",
        "principal": None,
        "session": None,
        "blockers": blockers,
        "budget": {},
        "free_confirmed": False,
        "limits": {},
    }
    try:
        ids = [str(UUID(str(spec[key]))) for key in ("workspace_id", "member_id")]
        if spec.get("cli") != "kiros":
            blockers.append("cli_dispatch_unsupported")
        if spec.get("role") != "worker":
            blockers.append("role_unavailable")
        if spec.get("reasoning"):
            blockers.append("reasoning_unsupported")
        if spec.get("skills"):
            blockers.append("skills_unsupported")
        for key in ("max_microusd", "max_tokens"):
            if type(spec.get(key)) is not int or spec[key] < 0:
                blockers.append("invalid_limits")
                return result
        api, name = spec["api"], spec["model"]
        if not MODEL_ID.fullmatch(name):
            blockers.append("model_invalid")
            return result
        tools = spec.get("tools") or []
        async with coordinator.connection(principal=principal, config_path=config_path) as invoke:
            session = await team_work.verify_account(invoke, principal)
            result.update(session=session, principal=principal)
            config = coordinator.load_bridge_config(config_path)
            policy = config.principals[principal]
            source = await _read(invoke, "agent_inventory")
            rows = [r for r in _rows(source, "agents") if r.get("id") == api]
            profile = config.agents.get(api)
            if (
                len(rows) != 1
                or not profile
                or profile.kind != "openrouter_api"
                or rows[0].get("kind") != "openrouter_api"
                or api not in policy.agents
            ):
                blockers.append("engine.missing")
                return result
            row = rows[0]
            info = _profile(row, principal)
            permission = (row.get("visible_handoff") or {}).get("permission") or {}
            if (
                permission.get("principal") != principal
                or permission.get("authorized") is not True
                or permission.get("operation") != "agent.execute"
                or policy.team_only_execution
                or row.get("adapter_available") is not True
                or row.get("diagnostic_only")
                or not permission.get("config_revision")
                or permission["config_revision"] != config._effective_sha256
            ):
                blockers.append("profile_unconfirmed")
            if spec.get("cwd") and not _inside(spec["cwd"], policy.roots):
                blockers.append("workspace_not_authorized")
            waiting = (
                prepare and session is None and info["authentication_status"] == "session_required"
            )
            if not waiting and info["authentication_status"] not in (
                "available",
                "authenticated",
                "verified",
            ):
                blockers.append("authentication_unconfirmed")
            if permission.get("approval_required") is not False:
                blockers.append("approval_required")
            _check_binding(spec, config, profile, ids, session, prepare, blockers)
            if not waiting and any(m.get("id") == name for m in info["blocked_models"]):
                blockers.append("model_blocked")
            model = next((m for m in info["models"] if m["id"] == name), None)
            if prepare:
                price = await _prepare_price(
                    invoke, principal, ids, name, required=spec if waiting else None
                )
            else:
                price = model and model["usd_per_million"]
            if tools and (
                (not waiting and (not model or not model["tools"]))
                or not set(tools) <= set(info.get("tools", []))
                or not set(tools) <= set(profile.openrouter_mcp_operations)
                or not profile.openrouter_mcp_tools
                or (
                    coordinator.WRITE_OPERATIONS.intersection(tools)
                    and info.get("supports_local_tools") is not True
                )
            ):
                blockers.append("tools_unavailable")
            if not price:
                blockers.append("model_price_unconfirmed")
                return result
            result["usd_per_million"] = price
            free = result["free_confirmed"] = all(Decimal(p) == 0 for p in price)
            if free and spec.get("workflow"):
                blockers.append("workflow_not_enforced")
            limits = _limits(profile, free, tools)
            if not limits:
                blockers.append("limits_unconfirmed")
                return result
            result["limits"] = limits
            if limits["max_output_tokens"] > spec["max_tokens"]:
                blockers.append("output_limit_exceeded")
            if limits["max_microusd"] > spec["max_microusd"]:
                blockers.append("cost_limit_exceeded")
            if any(
                reason in blockers
                for reason in (
                    "credential_scope_unconfirmed",
                    "worker_binding_unconfirmed",
                    "session_unconfirmed",
                    "profile_unconfirmed",
                    "workspace_not_authorized",
                )
            ):
                return result
            try:
                result["budget"] = await worker.budget(invoke, ids)
            except KirosError:
                result["budget"] = {"state": "unknown"}
            budget = result["budget"]
            if budget.get("stopped") is True:
                blockers.append("workflow_stopped")
            if not free and budget.get("available", -1) < limits["max_microusd"]:
                blockers.append("budget_unavailable")
    except KirosError as error:
        blockers.append(error.key)
    except (ValueError, TypeError, AttributeError, KeyError, InvalidOperation):
        blockers.append("invalid_profile")
    if not blockers:
        result["state"] = "prepared" if prepare else "ready"
    return result
