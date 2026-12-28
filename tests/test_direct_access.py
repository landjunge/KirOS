"""Synthetic Bridge observations only. No provider, real workspace or credential calls."""

import json
import os
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace as NS
from uuid import UUID, uuid4

import pytest

from kiros import direct_access as access


@pytest.fixture
def endpoint(monkeypatch):
    team, member = str(uuid4()), str(uuid4())
    model = "example/text:free"
    ref = "4allpass:" + "ab" * 32
    session = "kiros#7"
    spec = dict(
        cli="kiros",
        api="approved",
        provider="openrouter",
        model=model,
        role="worker",
        workspace_id=team.upper(),
        member_id=member.upper(),
        access_id="work",
        credential_ref=ref,
        max_tokens=256,
        max_microusd=0,
        tools=[],
    )
    profile = NS(
        kind="openrouter_api",
        openrouter_credential_routes={model: NS(sources=[NS(reference=ref)])},
        openrouter_fallback_models=[],
        openrouter_mcp_operations=["file.read"],
        openrouter_mcp_tools=["read_query"],
        openrouter_max_output_tokens=128,
        openrouter_max_turns=2,
        openrouter_max_tool_calls=3,
    )
    policy = NS(agents=["approved", "kiros"], team_only_execution=False, roots=["/repo"])
    lane = NS(
        workspace_id=UUID(team),
        profile="approved",
        accounts={"work": ref},
        project_id="project",
        workflow_id="flow",
    )
    config = NS(
        principals={"kiros": policy},
        projects={"allowed": NS(path="/repo/foo"), "hidden": NS(path="/repo-other/bar")},
        agents={"approved": profile},
        workflow_control=NS(openrouter_workers={UUID(member): lane}),
        _effective_sha256="current",
    )
    choice = dict(
        id=model,
        paid=False,
        provider="openrouter",
        capabilities=["text", "tools"],
        catalog_revision={"revision": 2},
        tools=True,
        prices=[
            dict(component=k, amount="0", unit="token", currency="USD", status="official")
            for k in ("input", "output")
        ],
    )
    data = dict(
        id="approved",
        kind="openrouter_api",
        adapter_available=True,
        authentication_status="verified",
        selectable_models=[choice],
        tool_operations=["file.read"],
        model_catalog={
            "status": "available",
            "source": "tollgate",
            "catalog_revision": {"revision": 2},
            "selection_source": "tollgate_catalog_intersected_with_local_route_policy",
            "sync": {"synced": True, "stale_warning": False},
        },
        visible_handoff={
            "permission": dict(
                principal="kiros",
                operation="agent.execute",
                authorized=True,
                approval_required=False,
                config_revision="current",
            )
        },
    )
    budget = dict(
        limit=10, spent=10, reserved=0, available=0, actor_id=member, consumer_id="worker"
    )
    snapshot = {
        "agent_inventory": {
            "agents": [data, {"id": "other", "kind": "unknown"}],
            "cli_inventory": [{"cli": "kiros", "version": "2", "environment": "PRIVATE"}],
        },
        "session_whoami": {"principal": "kiros", "session": session},
        "team_list": {
            "teams": [
                {"id": "t", "owner": "kiros", "members": {"kiros": {"active": True}}},
                {"id": "forbidden", "members": {}},
            ]
        },
        "team_role_profiles": {"profiles": [{"id": "worker", "permissions": ["read"]}]},
        "team_kiros_sessions": {
            "team_id": "t",
            "workspace_id": team,
            "workspace_revision": "v",
            "profiles": [
                dict(
                    member_id=member,
                    cli="kiros",
                    model=model,
                    role="worker",
                    session={"id": session, "secret": "PRIVATE"},
                )
            ],
        },
        "team_kiros_models": {
            "cli": "kiros",
            "credential_status": "configured_access",
            "workspace_revision": "v",
            "status": "available",
            "models": [model],
            "pricing": {model: {"input": "0", "output": "0", "free": True}},
        },
    }
    registry = [
        dict(
            id=session,
            cli="kiros",
            bridge_session=session,
            state="running",
            pid=os.getpid(),
            owner_confirmed=True,
            team_id=team,
            member_id=member,
        )
    ]
    saved = dict(
        id=member,
        model=model,
        role="worker",
        cli="kiros",
        accessReference={"providerID": "openrouter", "accessID": "work"},
    )
    state = NS(
        spec=spec,
        profile=profile,
        choice=choice,
        data=data,
        snapshot=snapshot,
        lane=lane,
        budget=budget,
        stop=False,
        registry=registry,
        calls=[],
    )

    async def invoke(name, args):
        state.calls.append(name)
        assert args.get("team_id") != "forbidden"
        if name == "task_request":
            request = args["request"]
            assert request["operation"] == "tollgate.worker_budget.status"
            assert request["arguments"] == {"workspace_id": team, "member_id": member}
            return dict(
                id=request["task_id"],
                state="completed",
                result={
                    **request["arguments"],
                    "budget": budget,
                    "consumer_id": "worker",
                    "stopped": state.stop,
                },
            )
        return snapshot[name]

    @asynccontextmanager
    async def connect(**options):
        yield invoke

    monkeypatch.setattr(access.coordinator, "connection", connect)
    monkeypatch.setattr(access.coordinator, "load_bridge_config", lambda _: config)
    monkeypatch.setattr(access.host, "load", lambda: {"teams": [{"id": team, "members": [saved]}]})
    monkeypatch.setattr(access.host_session, "read_registry", lambda **kw: registry)
    monkeypatch.setattr(access, "_memory", lambda: 100)
    return state


async def test_inventory_scoped_projection(endpoint):
    spec = endpoint.spec
    result = await access.inventory("kiros", budget_ids=[spec["workspace_id"], spec["member_id"]])
    assert result["state"] == "available"
    assert result["budget"]["available"] == 0 and result["workflows"][0]["id"] == "flow"
    assert result["roles"][0]["permissions"] == ["read"]
    assert result["teams"][0]["profiles"][0]["session"] == {"id": "kiros#7"}
    assert result["profiles"][0]["models"][0]["usd_per_million"] == ["0", "0"]
    assert result["clis"] == [{"cli": "kiros", "version": "2"}]
    assert result["skills"] is None
    assert result["projects"] == [{"name": "allowed", "path": "/repo/foo"}]
    for private in ("PRIVATE", "forbidden", "other", spec["credential_ref"]):
        assert private not in json.dumps(result)


async def test_wrong_principal_never_reads_inventory_or_budget(endpoint):
    endpoint.snapshot["session_whoami"]["principal"] = "other"
    report = await access.inventory("kiros")
    assert report["state"] == "blocked" and report["principal"] is None
    assert endpoint.calls == ["session_whoami"]


async def test_scoped_free_ignores_zero_money_but_observes_stop_and_output(endpoint):
    endpoint.spec["tools"] = ["file.read"]
    report = await access.preflight(endpoint.spec, "kiros")
    assert report["state"] == "ready" and report["free_confirmed"]
    assert report["limits"] == dict(
        max_output_tokens=256, max_microusd=0, max_turns=2, max_tool_calls=3
    )
    endpoint.stop = True
    endpoint.spec["max_tokens"] = 255
    report = await access.preflight(endpoint.spec, "kiros")
    assert set(report["blockers"]) == {"workflow_stopped", "output_limit_exceeded"}


async def test_prepare_requires_owner_verified_revision_but_no_session(endpoint):
    endpoint.snapshot["session_whoami"]["session"] = None
    endpoint.registry.clear()
    report = await access.preflight(endpoint.spec, "kiros", prepare=True)
    assert report["state"] == "prepared" and report["session"] is None
    assert "session_unconfirmed" in (await access.preflight(endpoint.spec, "kiros"))["blockers"]
    endpoint.snapshot["team_kiros_models"]["workspace_revision"] = "changed"
    report = await access.preflight(endpoint.spec, "kiros", prepare=True)
    assert report["state"] == "blocked" and not report["free_confirmed"]


@pytest.mark.parametrize("issue", ["stale", "missing_prices", "fallback", "duplicate", "unpriced"])
async def test_unverified_catalog_cannot_claim_free(endpoint, issue):
    if issue == "stale":
        endpoint.data["model_catalog"]["sync"]["stale_warning"] = True
    elif issue == "missing_prices":
        endpoint.choice.pop("prices")
    elif issue == "fallback":
        endpoint.data["model_catalog"]["selection_source"] = "local_route_policy_fallback"
    elif issue == "duplicate":
        endpoint.data["selectable_models"].append(endpoint.choice.copy())
    else:
        endpoint.choice["prices"][0]["amount"] = "1"
    result = await access.preflight(endpoint.spec, "kiros")
    assert "model_price_unconfirmed" in result["blockers"] and not result["free_confirmed"]


async def test_paid_budget_rounded_up_and_bound_to_member(endpoint):
    from decimal import Decimal

    endpoint.choice.update(paid=True)
    endpoint.choice["prices"][0]["amount"] = "0.00001"
    endpoint.profile.openrouter_allow_paid = True
    endpoint.profile.openrouter_paid_max_output_tokens = 128
    endpoint.profile.openrouter_paid_max_prompt_bytes = 4096
    endpoint.profile.openrouter_paid_max_cost_usd = Decimal("0.0000091")
    endpoint.spec.update(workflow="flow", max_microusd=9)
    report = await access.preflight(endpoint.spec, "kiros")
    assert report["limits"]["max_microusd"] == 10
    assert set(report["blockers"]) == {"cost_limit_exceeded", "budget_unavailable"}
    endpoint.spec["max_microusd"] = 10
    endpoint.budget.update(available=10, spent=0)
    assert (await access.preflight(endpoint.spec, "kiros"))["state"] == "ready"
    endpoint.budget["actor_id"] = str(uuid4())
    assert "budget_unavailable" in (await access.preflight(endpoint.spec, "kiros"))["blockers"]


async def test_unsupported_options_never_silently_removed(endpoint):
    endpoint.spec.update(
        skills=["unknown"],
        reasoning="high",
        tools=["web.search"],
        workflow="other",
        role="housekeeper",
        cli="claude",
    )
    endpoint.lane.accounts["work"] = "env:OPENROUTER_API_KEY"
    endpoint.registry[0]["member_id"] = str(uuid4())
    report = await access.preflight(endpoint.spec, "kiros")
    assert set(report["blockers"]) >= {
        "skills_unsupported",
        "tools_unavailable",
        "workflow_unavailable",
        "role_unavailable",
        "credential_scope_unconfirmed",
        "reasoning_unsupported",
        "session_unconfirmed",
        "cli_dispatch_unsupported",
    }
    assert "OPENROUTER_API_KEY" not in json.dumps(report)


def test_location_only_fresh_allowed_reports():
    base = dict(observed_at=time.time(), state="available", load_per_core=0.25)
    reports = {
        "remote": dict(capacity=base),
        "local": dict(base, load_per_core=45),
        "old": dict(base, observed_at=time.time() - 70),
        "other": dict(base, load_per_core=0),
    }
    assert access.select_location(reports, ["remote", "local", "old"]) == "remote"
    assert access.select_location(reports, ["old", "local"]) is None


async def test_budget_not_queried_when_caller_not_team_owner(endpoint):
    endpoint.snapshot["team_list"]["teams"][0]["owner"] = "someone-else"
    spec = endpoint.spec
    await access.inventory("kiros", budget_ids=[spec["workspace_id"], spec["member_id"]])
    assert "task_request" not in endpoint.calls


async def test_auth_and_permissions_unknown_never_ready(endpoint):
    endpoint.data.pop("authentication_status")
    endpoint.data["visible_handoff"]["permission"]["approval_required"] = True
    endpoint.spec["cwd"] = "/repo-other/bar"
    report = await access.preflight(endpoint.spec, "kiros")
    assert set(report["blockers"]) == {
        "authentication_unconfirmed",
        "approval_required",
        "workspace_not_authorized",
    }
    assert "task_request" not in endpoint.calls


async def test_named_access_before_pty_needs_exact_owner_quote(endpoint):
    endpoint.snapshot["session_whoami"]["session"] = None
    endpoint.data.update(authentication_status="session_required", selectable_models=[])
    endpoint.spec["tools"] = ["file.read"]
    quote = endpoint.snapshot["team_kiros_models"]
    proof = dict(state="available", profile="approved", model=endpoint.spec["model"], tools=True)
    for wrong in (
        {},
        {"state": "unknown"},
        {"profile": "other"},
        {"model": "other"},
        {"tools": False},
    ):
        quote["worker_access"] = {**proof, **wrong} if wrong else {}
        assert (await access.preflight(endpoint.spec, "kiros", prepare=True))["state"] == "blocked"
    quote["worker_access"] = proof
    assert (await access.preflight(endpoint.spec, "kiros", prepare=True))["state"] == "prepared"
    assert (await access.preflight(endpoint.spec, "kiros"))["state"] == "blocked"


async def test_local_worker_requires_exact_alias_route_and_active_grant(endpoint, monkeypatch):
    from kiros import accounts

    ref = "kiros:openrouter:work"
    route = endpoint.profile.openrouter_credential_routes[endpoint.spec["model"]]
    endpoint.spec["credential_ref"] = ref
    endpoint.lane.accounts["work"] = ref
    route.sources[0].reference = ref
    assert (
        "credential_scope_unconfirmed"
        in (await access.preflight(endpoint.spec, "kiros"))["blockers"]
    )
    monkeypatch.setattr(accounts, "_clipboard", lambda: b"test-only")
    monkeypatch.setattr(accounts, "_item", lambda *args: True)
    accounts.add("openrouter", "work", "clipboard")
    assert (await access.preflight(endpoint.spec, "kiros", prepare=True))["state"] == "prepared"
    assert (await access.preflight(endpoint.spec, "kiros"))["state"] == "ready"
    route.sources[0].fallback_on = ["unavailable"]
    assert (
        "credential_route_unavailable"
        in (await access.preflight(endpoint.spec, "kiros"))["blockers"]
    )
    route.sources[0].fallback_on = []
    endpoint.spec["access_id"] = "other"
    endpoint.lane.accounts = {"other": ref}
    assert (
        "credential_scope_unconfirmed"
        in (await access.preflight(endpoint.spec, "kiros"))["blockers"]
    )
