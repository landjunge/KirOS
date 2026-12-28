"""Versioned JSON interface for KirOS worker admission, control and receipts."""

import argparse
import asyncio
import json
import re
import sys
import uuid

from kiros import direct_access, direct_pty, direct_runner, host_session, worker
from kiros.direct_board import (
    clean,
    context,
    history,
    local,
    publish,
    remote,
    require,
    settings,
    trace,
)
from kiros.direct_plan import configure, grant, member, validate
from kiros.errors import KirosError
from kiros.worker_store import Journal

ACTIONS = (
    "inventory",
    "context",
    "configure",
    "check",
    "start",
    "status",
    "change",
    "answer",
    "pause",
    "resume",
    "stop",
    "verify",
    "switch",
    "recover",
    "reconcile",
    "trace",
    "placement",
    "capacity",
    "serve",
    "rpc",
)
INPUT = {
    "configure",
    "switch",
    "change",
    "answer",
    "verify",
    "recover",
    "rpc",
    "pause",
    "resume",
    "stop",
}


def public(job):
    spec = job["direct"]
    return {
        **worker.summary(job),
        **{
            k: job[k]
            for k in (
                "grant",
                "worker_id",
                "session_id",
                "generation",
                "context",
                "check",
                "pty",
                "error",
                "head",
                "checkpoint",
                "question",
                "acceptance",
            )
            if k in job
        },
        "profile": {
            k: spec[k]
            for k in (
                "name",
                "team_id",
                "member_id",
                "cli",
                "role",
                "device",
                "cwd",
                "branch",
                "tools",
                "max_tokens",
                "max_microusd",
                "max_steps",
                "currency",
                "mode",
                "reasoning",
                "provider",
                "workflow",
            )
            if k in spec
        },
        "skills": list(spec.get("skills", {})),
        "steps": [
            {
                k: s[k]
                for k in (
                    "task_id",
                    "state",
                    "usage",
                    "selected_model",
                    "tollgate",
                    "event",
                    "error",
                    "pause",
                    "change",
                )
                if k in s
            }
            for s in job["steps"]
        ],
    }


def check(job):
    spec = validate(job)
    inactive(job)
    if spec["cli"] == "kiros" and spec["role"] == "worker":
        direct_pty.resolve(spec["team_id"], spec["member_id"])
    result = asyncio.run(
        direct_access.preflight(
            direct_runner.remaining(job), settings().get("principal", "local"), prepare=True
        )
    )
    if result["state"] == "prepared":
        from kiros.coordinator import load_bridge_config

        policy = load_bridge_config().principals.get("kiros")
        if not policy or spec["api"] not in policy.agents:
            result["state"] = "blocked"
            result["blockers"].append("worker_principal_unavailable")
    if direct_access.capacity()["state"] != "available":
        result["state"] = "blocked"
        result["blockers"].append("capacity_unavailable")
    return result


def launch(store, job):
    spec = job["direct"]
    require(job["state"] in ("configured", "blocked"), "worker.busy")
    job["check"] = check(job)
    job["budget"] = job["check"]["budget"]
    if job["check"]["state"] != "prepared":
        direct_runner.save(store, job, "blocked")
        return public(job)
    board = history(job)
    extra = {}
    if job["generation"] > 1:
        require(
            board["last"]["event"] in ("stopped", "failed")
            and board["last"]["generation"] == job["generation"] - 1
        )
        extra["reply_to"] = job.get("checkpoint") or board["last"]["event_id"]
    else:
        require(not board["found"], "worker.exists")
        require(board["revision"] == job["context"]["owner"]["revision"], "worker.context_changed")
    require(
        not any(
            s["state"] not in ("pending", "completed", "cancelled", "failed", "blocked")
            for s in job["steps"]
        ),
        "worker.unknown",
    )
    publish(
        job,
        "reassigned" if extra else "assigned",
        json.dumps(
            dict(
                order=job["steps"][0]["prompt"],
                acceptance=job["acceptance"],
                device=spec["device"],
                api=job["api"],
                model=job["model"],
                head=job["head"],
                branch=spec["branch"],
                cli=spec["cli"],
                member=spec["member_id"],
                max_microusd=spec["max_microusd"],
                max_tokens=spec["max_tokens"],
            ),
            ensure_ascii=False,
        ),
        snapshot=board,
        **extra,
    )
    direct_runner.save(store, job, "starting")
    try:
        job["pty"] = direct_pty.launch(
            spec["team_id"], spec["member_id"], spec["cwd"], job["id"], job["generation"]
        )
    except Exception:
        direct_runner.save(store, job, "unknown")
        publish(job, "unknown", "PTY launch unconfirmed")
        raise
    store.save(job)
    return public(job)


def inactive(job):
    spec = job["direct"]
    require(
        not any(
            row.get("state") != "ended"
            and host_session.same_workspace_id(row.get("member_id"), spec["member_id"])
            for row in host_session.read_registry(private=True)
        ),
        "worker.busy",
    )


def replace(store, job, action, data):
    inactive(job)
    spec = grant(data["grant"], job["context"])
    previous = job["direct"]
    require(data["session_id"] == job["session_id"] and data["generation"] == job["generation"])
    require(all(spec[k] == previous[k] for k in ("cwd", "branch")))
    if action == "recover":
        require(job["state"] in ("failed", "stopped"))
        board = history(job)
        require(
            board["last"]["event"] == job["state"]
            and board["last"]["session_id"] == job["session_id"]
        )
        require(
            all(
                s["state"] in ("pending", "completed", "cancelled", "failed", "blocked")
                for s in job["steps"]
            ),
            "worker.unknown",
        )
        require(len(job["steps"]) <= spec["max_steps"], "worker.step_limit")
        if job["steps"][-1]["state"] == "pending" and "order" in data:
            job["steps"][-1]["prompt"] = clean(data["order"], 4000)
        if job["steps"][-1]["state"] not in ("pending", "completed"):
            require(len(job["steps"]) < spec["max_steps"])
            job["steps"].extend(worker.make_steps([clean(data["order"], 4000)]))
        require(all(spec[k] <= previous[k] for k in ("max_tokens", "max_microusd", "max_steps")))

        if job["steps"][-1]["state"] == "completed":
            require(len(job["steps"]) < spec["max_steps"])
            job["steps"].extend(worker.make_steps([clean(data["order"], 4000)]))
        job.update(session_id=uuid.uuid4().hex, generation=job["generation"] + 1)
        for key in ("pty", "accepted", "error", "paused", "stop", "question"):
            job.pop(key, None)
    else:
        require(job["state"] in ("configured", "blocked"))
        require(not history(job)["found"])
        if "context" in data:
            current = context(job["context"]["source"]["id"])
            require(
                current == data["context"]
                and current["owner"]["id"] == job["context"]["owner"]["id"]
                and current["owner"]["workspace_id"] == job["context"]["owner"]["workspace_id"],
                "worker.context_changed",
            )
            job["context"] = current
        job["session_id"] = uuid.uuid4().hex
    inactive({"direct": spec})
    member(spec, create=True)
    job["worker_id"] = str(
        uuid.uuid5(uuid.UUID(spec["member_id"]), spec["owner"] + ":" + spec["team_id"])
    )
    job.pop("check", None)
    job["budget"] = None
    job.update(grant=data["grant"], direct=spec, api=spec["api"], model=spec["model"])
    validate(job)
    direct_runner.save(store, job, "configured")
    return public(job)


def control(job, action, data):
    require(
        data["session_id"] == job["session_id"] and data["generation"] == job["generation"],
        "host.identity",
    )
    operation = data["operation_id"]
    require(re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", operation))
    extra = {}
    if action == "verify":
        require(job["state"] == "result" and data["acceptance"] == job["acceptance"])
        kind = "verified"
        extra.update(evidence_ref=clean(data["evidence_ref"], 500), reply_to=data["reply_to"])
        content = clean(data["assessment"])
    elif action == "answer":
        kind = "answer"
        extra["reply_to"] = data["reply_to"]
        content = clean(data["text"], 4000)
    else:
        kind = "change"
        content = (
            "Additional instruction: " + clean(data["text"], 3900) if action == "change" else action
        )
    return publish(job, kind, content, operation="operator-" + operation, **extra)


def dispatch(action, identity, data, args=None):
    if action == "capacity":
        return direct_access.capacity()
    if action == "inventory":
        config = settings()
        result = asyncio.run(
            direct_access.inventory(
                config.get("principal", "local"), budget_ids=data.get("budget_ids")
            )
        )
        result["templates"] = [
            {
                **{
                    k: v[k]
                    for k in (
                        "name",
                        "device",
                        "owner",
                        "thread",
                        "cli",
                        "role",
                        "model",
                        "api",
                        "cwd",
                        "branch",
                        "max_microusd",
                        "max_tokens",
                    )
                    if k in v
                },
                "grant": key,
                "skills": list(v.get("skills", {})),
            }
            for key, v in config["grants"].items()
        ]
        return result
    if action == "context":
        return context(identity)
    if action == "configure":
        identity = data["work_id"]
    require(isinstance(identity, str) and worker.ORDER_ID.fullmatch(identity))
    store = Journal(identity)
    if action == "configure":
        return public(configure(store, data))
    if action == "serve":
        return direct_runner.serve(store, args)
    if action in ("start", "recover", "switch", "reconcile"):
        with store.writer():
            job = store.read()
            if action == "start":
                return launch(store, job)
            if action == "reconcile":
                from kiros.direct_recovery import reconcile

                inactive(job)
                reconcile(store, job)
                return public(job)
            return replace(store, job, action, data)
    job = store.read()
    spec = job["direct"]
    if action == "trace":
        return trace(job)
    if action == "check":
        return check(job)
    if action == "status":
        report = public(job)
        board = history(job)
        report["last"] = board["last"]
        report["remaining"] = None
        try:
            limits = direct_runner.remaining(job)
            report["remaining"] = {k: limits[k] for k in ("max_tokens", "max_microusd")}
        except KirosError:
            pass
        report["capacity"] = direct_access.capacity()
        if (
            board["assignment"]
            and board["assignment"]["session_id"] != job["session_id"]
            and board["assignment"]["generation"] >= job["generation"]
        ):
            report["state"] = "superseded"
        report["recent"] = board["events"][-10:]
        if (
            board["last"]
            and board["last"]["session_id"] == job["session_id"]
            and board["last"]["event"] == "verified"
        ):
            report["state"] = "verified"
        try:
            report["live"] = direct_pty.status(
                spec["team_id"], spec["member_id"], identity, job["generation"]
            )
        except KirosError:
            report["live"] = None
        if not report["live"] and report["state"] in (
            "running",
            "starting",
            "checkpoint",
            "approval",
            "resumed",
            "queued",
            "created",
            "dispatching",
            "ready",
            "waiting",
            "paused",
            "accepted",
        ):
            report["state"] = "unknown"
        return report
    require(action in INPUT and action != "rpc")
    return control(job, action, data)


def rpc(data):
    require(data["version"] == 1 and not settings().get("owner_ssh"))
    if "command" in data:
        return local(data["command"], data["args"], **data["extra"])
    require(data["action"] in ACTIONS and data["action"] not in ("rpc", "serve", "placement"))
    return dispatch(data["action"], data.get("identity"), data["data"])


def invoke(args, data):
    if args.action == "rpc":
        return rpc(data)
    if args.action == "placement":
        require(not args.server and args.identity)
        config = settings()
        bound = context(args.identity)
        reports = {}
        templates = {}
        for location in config.get("locations", ["local"]):
            if location == "local":
                report = dispatch("inventory", None, {})
            elif location == "server" and config.get("owner_ssh"):
                report = remote(config["owner_ssh"], dict(action="inventory", data={}))
            else:
                continue
            available = {
                p["id"]
                for p in report["profiles"]
                if p["availability"] == "available"
                and p.get("permission", {}).get("authorized") is True
            }
            templates[location] = [
                v["grant"]
                for v in report["templates"]
                if v["thread"] == bound["owner"]["id"]
                and v["owner"] == bound["owner"]["workspace_id"]
                and v["device"] == report["capacity"]["host"]
                and v["api"] in available
                and v["role"] == "worker"
                and v["cli"] == "kiros"
            ]
            reports[location] = report["capacity"]
        choice = direct_access.select_location(reports, [k for k, v in templates.items() if v])
        return dict(context=bound, templates=templates, reports=reports, recommendation=choice)
    if args.server:
        peer = settings().get("owner_ssh")
        require(peer and args.action != "serve")
        identity = args.identity
        if args.action == "switch" and "context" in data:
            bound = context(data["context"]["source"]["id"])
            require(data["context"] == bound, "worker.context_changed")
            data = {**data, "context": dict.fromkeys(("owner", "source"), bound["owner"])}
        if args.action in ("configure", "context"):
            bound = context(data["thread"] if args.action == "configure" else identity)
            identity = bound["owner"]["id"]
            if args.action == "configure":
                require(data["context"] == bound, "worker.context_changed")
                data = {
                    **data,
                    "thread": identity,
                    "context": dict.fromkeys(("owner", "source"), bound["owner"]),
                }
        return remote(peer, dict(action=args.action, identity=identity, data=data))
    if args.action == "capacity" and settings().get("owner_ssh"):
        reports = {
            "local": direct_access.capacity(),
            "server": remote(settings()["owner_ssh"], dict(action="capacity", data={})),
        }
        return {
            "reports": reports,
            "recommendation": direct_access.select_location(
                reports, settings().get("locations", [])
            ),
        }
    return dispatch(args.action, args.identity, data, args)


def run(argv):
    parser = argparse.ArgumentParser(
        prog="kiros worker",
        allow_abbrev=False,
        description="inventory → context THREAD → configure < JSON → check WORK → start WORK",
    )
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("identity", nargs="?")
    parser.add_argument("--server", action="store_true")
    parser.add_argument("--generation", type=int)
    parser.add_argument("--api")
    parser.add_argument("--model")
    parser.add_argument("--budget", nargs=2)
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read(65537) if args.action in INPUT else b"{}"
        require(len(raw) <= 65536)
        data = json.loads(raw)
        require(isinstance(data, dict))
        if args.budget:
            data["budget_ids"] = args.budget
        result = invoke(args, data)
        print(json.dumps({"version": 1, "result": result}, allow_nan=False), flush=True)
        return 0
    except Exception as exc:
        error = exc.key if isinstance(exc, KirosError) else "worker.unconfirmed"
        print(json.dumps({"version": 1, "error": error}), flush=True)
        return 2
