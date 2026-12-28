"""Resolve a short request against explicit owner grants and existing host profiles."""

import json
import os
import re
import subprocess
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from kiros import accounts, host, worker
from kiros.direct_board import clean, context, digest, history, require, settings
from kiros.worker_store import now


def checkout(spec):
    path = Path(spec["cwd"])
    require(path.is_absolute() and path.resolve() == path and path.is_dir(), "worker.cwd")

    def git(*args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        return subprocess.check_output(
            ["/usr/bin/git", "-C", str(path), *args],
            env=env,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        ).strip()

    require(
        git("rev-parse", "--show-toplevel") == str(path)
        and git("symbolic-ref", "--short", "HEAD") == spec["branch"],
        "worker.checkout",
    )
    return git("rev-parse", "HEAD")


def grant(key, binding):
    data = settings()
    require(key in data["grants"], "worker.permission")
    spec = data["grants"][key].copy()
    require(re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", key), "worker.permission")
    clean(json.dumps(spec, ensure_ascii=False), 32000)
    require(
        set(spec)
        <= {
            "team",
            "team_id",
            "member_id",
            "name",
            "owner",
            "thread",
            "device",
            "api",
            "model",
            "cwd",
            "branch",
            "role",
            "cli",
            "max_microusd",
            "max_tokens",
            "max_steps",
            "mode",
            "currency",
            "access_id",
            "provider",
            "credential_ref",
            "tools",
            "skills",
            "workflow",
            "reasoning",
            "include_thread",
            "bridge_team_id",
            "project_id",
        }
    )
    if "credential_ref" in spec:
        require(
            accounts.matches(spec.get("provider"), spec.get("access_id"), spec["credential_ref"]),
            "worker.vault",
        )
    if "project_id" in spec:
        require(spec["project_id"] == binding["owner"]["project_id"], "worker.scope")
    require(
        spec["owner"] == binding["owner"]["workspace_id"]
        and spec["thread"] == binding["owner"]["id"]
        and spec["device"] == os.uname().nodename,
        "worker.scope",
    )
    require(
        spec["currency"] == "USD"
        and spec["mode"] == "bridge"
        and spec["role"] in host.ROLES
        and spec["cli"] in host.CLIS
    )
    for k in ("max_tokens", "max_microusd", "max_steps"):
        require(type(spec[k]) is int and spec[k] >= 0)
    require(0 < spec["max_steps"] <= 32 and spec["max_tokens"] > 0)
    spec["workspace_id"] = spec["team_id"] = str(UUID(spec["team_id"])).upper()
    spec["member_id"] = str(UUID(spec["member_id"])).upper()
    require(isinstance(spec["tools"], list) and isinstance(spec.get("skills", {}), dict))
    for label, body in spec.get("skills", {}).items():
        clean(label, 100)
        clean(body)
    return spec


def member(spec, *, create=False):
    with host.edit() if create else _workspace() as workspace:
        tid, mid = spec["team_id"], spec["member_id"]
        teams = [t for t in workspace["teams"] if t["id"].upper() == tid]
        require(len(teams) <= 1)
        if not teams:
            require(create, "worker.team")
            selected = workspace.get("selectedTeamID")
            team = host.create_team(
                workspace,
                clean(spec["team"], 120),
                team_id=tid,
                bridge_team_id=spec.get("bridge_team_id"),
            )
            workspace["selectedTeamID"] = selected or tid
        else:
            team = teams[0]
        require(
            team["name"] == spec["team"] and team.get("bridgeTeamID") == spec.get("bridge_team_id")
        )
        matches = [m for m in team["members"] if m["id"].upper() == mid]
        require(len(matches) <= 1)
        expected = {k: spec[k] for k in ("cli", "role", "name", "model")}
        clean(expected["name"], 120)
        access = None
        if spec.get("access_id"):
            access = {"providerID": spec["provider"], "accessID": spec["access_id"]}
        if not matches:
            require(create, "worker.member")
            profile = host.add_member(team, **expected, member_id=mid, create_pane=False)
            if access:
                profile["accessReference"] = access
            selected = team["layout"]["selectedPaneID"]
            pane = host.append_pane(team, mid)
            team["layout"]["selectedPaneID"] = selected or pane["id"]
        else:
            profile = matches[0]
        require(
            all(profile.get(k) == v for k, v in expected.items())
            and profile.get("accessReference") == access,
            "worker.profile",
        )


def _workspace():
    from contextlib import nullcontext

    return nullcontext(host.load())


def validate(job):
    spec = job["direct"]
    require(grant(job["grant"], job["context"]) == spec, "worker.grant_changed")
    member(spec)
    head = checkout(spec)
    if not job.get("accepted") and job["generation"] == 1:
        require(head == job["head"], "worker.checkout")
    current = context(job["context"]["source"]["id"])
    for side in ("source", "owner"):
        require(
            all(
                current[side][key] == job["context"][side][key]
                for key in ("workspace_id", "id", "project_id", "context_sha256")
            ),
            "worker.context_changed",
        )
    return spec


def configure(store, data):
    require(set(data) == {"thread", "work_id", "grant", "order", "acceptance", "context"})
    clean(data["order"], 4000)
    clean(data["acceptance"], 2000)
    binding = context(data["thread"])
    require(binding == data["context"], "worker.context_changed")
    spec = grant(data["grant"], binding)
    head = checkout(spec)
    wid = data["work_id"]
    job = dict(
        schema=1,
        id=wid,
        direct=spec,
        grant=data["grant"],
        request_hash=digest(data),
        worker_id=str(uuid5(UUID(spec["member_id"]), spec["owner"] + ":" + spec["team_id"])),
        session_id=uuid4().hex,
        generation=1,
        api=spec["api"],
        model=spec["model"],
        state="configured",
        context=binding,
        updated=now(),
        head=head,
        steps=worker.make_steps([data["order"]]),
        acceptance=data["acceptance"],
        stop_usd=None,
        budget=None,
        handoff=None,
        events=[],
    )
    with store.writer():
        if store.path.exists():
            existing = store.read()
            require(existing.get("request_hash") == job["request_hash"], "worker.exists")
            return existing
        require(not history(job)["found"], "worker.exists")
        member(spec, create=True)
        store.save(job)
    return job
