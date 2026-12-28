"""Resumable foreground work on the existing authenticated KiraBridge task channel."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
import uuid
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

from kiros import commands, coordinator, team_work
from kiros.cli import ORDER_ID, TURN_TIMEOUT, Runtime, _check_choice, _check_workdir, _order_prompt
from kiros.config import MODEL_ID
from kiros.errors import KirosError
from kiros.i18n import t
from kiros.session import MAX_PROMPT_BYTES, Session, decimal_or_none
from kiros.text import visible
from kiros.worker_output import label, output, parser, report, summary, usage
from kiros.worker_store import Journal, now


def checkpoint(args, store, job, step=None, event=None):
    job["updated"] = now()
    row = summary(job) | {
        "at": job["updated"],
        "event": event,
        "selected_model": step.get("selected_model") if step else None,
        "tollgate": step.get("tollgate") if step else None,
        "task_id": step["task_id"] if step else None,
    }
    job["events"].append(deepcopy(row))
    store.save(job)
    output(args, row, event=True)


def prompts(args):
    items = args.step.copy()
    if args.instructions_file:
        items.insert(0, _order_prompt("", args.instructions_file))
    if (
        not items
        or len(items) > 64
        or any(not x.strip() or "\0" in x or len(x.encode()) > MAX_PROMPT_BYTES for x in items)
    ):
        raise KirosError("worker.plan")
    return items


def make_steps(items):
    return [
        {"state": "pending", "prompt": x, "task_id": "kiros-step-" + uuid.uuid4().hex}
        for x in items
    ]


def binding(args, principal):
    config = coordinator.load_bridge_config(args.bridge_config)
    return {
        "principal": principal,
        "endpoint": [config.host, config.port, bool(config.tls_cert)],
        "config": str(getattr(config, "_source_path", None)),
        "cwd": os.getcwd(),
    }


async def profile(invoke, runtime, model, operations, *, inventory=None):
    session = Session(model=model)
    runtime.refresh_worker_model(session)
    engines = coordinator.inventory_engines(
        inventory if inventory is not None else await invoke("agent_inventory", {})
    )
    selected = (
        next((x for x in engines if x.agent == runtime._agent), None)
        if runtime._agent
        else coordinator.default_engine(engines)
    )
    if not selected:
        raise KirosError("engine.missing")
    model = session.model or selected.configured_model
    if selected.kind == "openrouter_api" and not selected.models:
        raise KirosError("worker.catalog")
    if not model or not MODEL_ID.fullmatch(model):
        raise KirosError("worker.model")
    if selected.kind == "groq_api" and selected.configured_model == model:
        _check_choice(selected, None, bool(operations))
    else:
        _check_choice(selected, model, bool(operations))
    if not set(operations) <= set(selected.tool_operations):
        raise KirosError("order.tool_unavailable")
    if operations:
        _check_workdir(Path.cwd())
    if inventory is None and coordinator.legacy_route(runtime.options.get("config_path"), selected):
        raise KirosError("worker.vault")
    return selected, model


async def budget(invoke, ids):
    """Use RC101's read-only worker budget operation. Never set or raise a limit."""
    workspace, member = map(lambda x: str(uuid.UUID(x)), ids)
    key = "kiros-budget-" + uuid.uuid4().hex
    target = {"workspace_id": workspace, "member_id": member}
    task = await invoke(
        "task_request",
        {
            "request": {
                "operation": "tollgate.worker_budget.status",
                "task_id": key,
                "idempotency_key": key,
                "arguments": target,
            }
        },
    )
    for _ in range(10):
        if task.get("state") not in {"queued", "accepted", "running"} or task.get("id") != key:
            break
        await asyncio.sleep(0.3)
        task = await invoke("task_get", {"task_id": key})
    data = task.get("result") or {}
    amounts = data.get("budget") or {}
    fields = ("limit", "spent", "reserved", "available")
    if (
        task.get("id") != key
        or task.get("state") != "completed"
        or task.get("error")
        or any(data.get(k) != v for k, v in target.items())
        or amounts.get("actor_id") != member
        or not data.get("consumer_id")
        or type(data.get("stopped")) is not bool
        or amounts.get("consumer_id") != data.get("consumer_id")
        or any(type(amounts.get(k)) is not int or amounts[k] < 0 for k in fields)
    ):
        raise KirosError("worker.budget", task=key)
    return {
        **target,
        "unit": "microusd",
        "stopped": data.get("stopped"),
        **{k: amounts[k] for k in fields},
    }


def observe(step, task):
    """Only the bound task can release a successor. Redact raw request and provider errors."""
    rejection = task.get("diagnostic") or {}
    code = (task.get("error") or {}).get("code")
    if (
        task.get("id") is None
        and rejection.get("task_id") == step["task_id"]
        and rejection.get("operation") == "agent.execute"
        and rejection.get("state") == "not_submitted"
        and isinstance(code, str)
        and re.fullmatch("[a-zA-Z0-9_]{1,80}", code)
        and rejection.get("error_code") == code
        and all(rejection.get(k) is False for k in ("accepted", "started", "completed"))
    ):
        step.update(state="blocked", error=code, event="not_submitted")
        return
    if (
        task.get("id") != step["task_id"]
        or task.get("operation", "agent.execute") != "agent.execute"
    ):
        raise KirosError("worker.unknown")
    state = task.get("state")
    if state not in coordinator.TERMINAL_STATES | {
        "created",
        "queued",
        "accepted",
        "running",
    } or task.get("observation_failed"):
        raise KirosError("worker.unknown")
    result = task.get("result") or {}
    evidence = {**(task.get("evidence") or {}), **(result.get("evidence") or {})}
    stats = {}
    for k in ("prompt_tokens", "completion_tokens", "tool_call_count", "provider_request_count"):
        v = evidence.get(k)
        stats[k] = v if type(v) is int and v >= 0 else None
    for k in ("reported_cost_usd", "paid_cost_upper_bound_usd"):
        d = decimal_or_none(evidence.get(k))
        stats[k] = (
            str(d)
            if d is not None and abs(d.as_tuple().exponent) <= 32 and len(d.as_tuple().digits) <= 32
            else None
        )

    def safe(x):
        return x if isinstance(x, str) and re.fullmatch(r"[a-zA-Z0-9._:/-]{1,256}", x) else None

    step.update(
        usage=stats,
        selected_model=safe(evidence.get("selected_model")),
        event=safe(evidence.get("event")),
        tollgate=safe((evidence.get("tollgate") or {}).get("decision")),
    )
    step.pop("error", None)
    if state == "completed":
        answer = result.get("text")
        if (
            task.get("error")
            or result.get("success", True) is not True
            or not isinstance(answer, str)
            or not answer.strip()
        ):
            state = "failed"
        else:
            step["answer"] = answer
    if state in ("failed", "blocked", "cancelled", "unknown"):
        step["error"] = safe((task.get("error") or {}).get("code")) or state
    elif state == "created" or task.get("approval_required"):
        state = "approval"
    elif state == "running" and step["event"] == "tollgate_budget_paused":
        pause = evidence.get("pause_id")
        if not isinstance(pause, str) or not re.fullmatch("[0-9a-f]{32}", pause):
            raise KirosError("worker.unknown")
        step["pause"] = pause
        state = "paused"
    if state == "approval":
        if task.get("local_approval_url") == "http://127.0.0.1:8766/":
            step["approval_url"] = task["local_approval_url"]
    else:
        step.pop("approval_url", None)
    step["state"] = state


async def execute(args, store, job, invoke, runtime):
    session = Session()
    for step in job["steps"]:
        state = step["state"]
        if state == "completed":
            session.record(step["prompt"], step["answer"], step["usage"])
            continue
        if args.continue_budget and (
            state != "paused" or not step.get("pause") or step.get("resumed") == step["pause"]
        ):
            raise KirosError("worker.pause")
        if state in ("failed", "blocked", "cancelled"):
            break
        if state == "pending":
            if args.action == "status":
                break
            if job["budget"] and (job["budget"]["stopped"] or not job["budget"]["available"]):
                job["state"] = "budget_blocked"
                checkpoint(args, store, job, step, "budget_blocked")
                return
            spent = decimal_or_none(usage(job)["reported_cost_usd"])
            if job["stop_usd"] is not None and (spent is None or spent >= Decimal(job["stop_usd"])):
                job["state"] = "threshold"
                checkpoint(args, store, job, step)
                break
            engine, model = await profile(invoke, runtime, job["model"], job["tools"])
            if (engine.agent, model) != (job["api"], job["model"]):
                raise KirosError("model.workspace_unconfirmed")
            prompt = session.prompt_for(step["prompt"])
            if len(prompt.encode()) > MAX_PROMPT_BYTES:
                raise KirosError("err.prompt_too_big")
            request = coordinator.turn_request(
                engine.agent,
                prompt,
                cwd=os.getcwd(),
                timeout=TURN_TIMEOUT,
                model=model if engine.models else None,
                tools=tuple(job["tools"]),
                task_id=step["task_id"],
            )
            if invoke.expected_session and await invoke.budget_pause_supported(
                job["binding"]["principal"]
            ):
                request["request"]["arguments"]["pause_on_budget"] = True
            # This fsync precedes the only possible admission. A crash here leaves
            # an unknown outcome, even if the request never reached the daemon.
            job["state"] = step["state"] = "uncertain"
            checkpoint(args, store, job, step, "dispatch")
            task = await invoke("task_request", request)
        else:
            task = await invoke("task_get", {"task_id": step["task_id"]})
        deadline = asyncio.get_running_loop().time() + TURN_TIMEOUT + coordinator.TURN_GRACE
        while True:
            before = step.copy()
            observe(step, task)
            state = step["state"]
            job["state"] = (
                "ready" if state == "completed" and step is not job["steps"][-1] else state
            )
            if before != step:
                checkpoint(args, store, job, step, step.get("event"))
            if args.continue_budget:
                if (
                    state != "paused"
                    or not invoke.expected_session
                    or step["pause"] != before.get("pause")
                ):
                    raise KirosError("worker.pause")
                args.continue_budget = False
                step["resumed"] = step["pause"]
                checkpoint(args, store, job, step, "resume_requested")
                result = await invoke(
                    "task_resume_budget", {"task_id": step["task_id"], "pause_id": step["pause"]}
                )
                if result.get("id") != step["task_id"] or result.get("resumed") is not True:
                    raise KirosError("worker.unknown")
            elif state in coordinator.TERMINAL_STATES | {"approval", "paused"}:
                break
            if (
                args.action == "status" and not args.watch
            ) or asyncio.get_running_loop().time() >= deadline:
                return
            await asyncio.sleep(coordinator.POLL_INTERVAL)
            task = await invoke("task_get", {"task_id": step["task_id"]})
        if state != "completed":
            return
        session.record(step["prompt"], step["answer"], step["usage"])
        if job["budget_ids"] and args.action != "status":
            job["budget"] = await budget(invoke, job["budget_ids"])
            checkpoint(args, store, job, event="budget")
        if args.action == "status":
            return


def handoff_request(args, job):
    if not (args.team and args.to and args.note and args.note.strip()):
        raise KirosError("worker.target")
    if job["handoff"]:
        raise KirosError("worker.sent")
    if job["state"] not in {"ready", "completed", "threshold", "failed", "blocked", "cancelled"}:
        raise KirosError("worker.busy")
    body = (
        f"KirOS {job['id']} · {job['state']} · {summary(job)['done']}/{len(job['steps'])}\n"
        f"{args.note}"
    )
    return team_work.assign_request(
        args.team,
        args.to,
        f"KirOS {job['id']}",
        body,
        assignee_session=args.to_session,
        key=job["transfer_key"],
    )


async def transfer(args, store, job, invoke):
    principal = job["binding"]["principal"]
    if args.action == "handoff":
        request = handoff_request(args, job)
        sender = await invoke.verified_sender(principal)
        record = job["handoff"] = {
            "team_id": args.team,
            "assignee": args.to,
            "assignee_session": args.to_session,
            "key": job["transfer_key"],
            "state": "uncertain",
        }
        checkpoint(args, store, job, event="handoff_requested")
        response = await invoke("team_work_create", {**request, "expected_sender": sender})
        work_id = response.get("id")
        if not isinstance(work_id, str) or not team_work.KEY.fullmatch(work_id):
            raise KirosError("worker.sent")
        record["work_id"] = work_id
        checkpoint(args, store, job, event="work_id")
    record = job["handoff"]
    if not record or not record.get("work_id"):
        raise KirosError("worker.sent")
    proof = await invoke(
        "team_work_get", {"team_id": record["team_id"], "work_id": record["work_id"]}
    )
    if (
        proof.get("error")
        or proof.get("id") != record["work_id"]
        or proof.get("assigned_by") != principal
        or any(proof.get(k) != record[k] for k in ("team_id", "assignee", "assignee_session"))
        or not isinstance(proof.get("state"), str)
    ):
        raise KirosError("worker.sent")
    record["state"] = proof["state"]
    checkpoint(args, store, job, event="handoff_readback")
    row = {"id": job["id"], **record}
    if args.action == "receipt" and isinstance(proof.get("result"), str):
        row["result"] = proof["result"]
    output(args, row)
    return 0


def catalog_status(row):
    """Expose the reason for an empty selection without returning the whole inventory."""
    catalog = row.get("model_catalog") or {}
    sync = catalog.get("sync") or {}

    def count(key):
        value = catalog.get(key)
        return len(value) if isinstance(value, list) else None

    return {
        "catalog_status": catalog.get("status"),
        "synced": sync.get("synced"),
        "stale_warning": sync.get("stale_warning"),
        "unknown_models": count("unknown_model_ids"),
        "missing_models": count("missing_model_ids"),
        "revision": (catalog.get("catalog_revision") or {}).get("revision"),
    }


async def connected(args, config, store=None, job=None):
    principal = args.principal or coordinator.default_principal(args.bridge_config)
    options = {"principal": principal, "config_path": args.bridge_config}
    runtime = Runtime(options, job["api"] if job else args.api)
    try:
        owner = binding(args, principal)
    except Exception:
        raise KirosError("coord.config") from None
    async with coordinator.connection(**options) as invoke:
        owner["session"] = await team_work.verify_account(invoke, principal)
        if job and owner != job["binding"]:
            raise KirosError("worker.binding")
        if args.action == "doctor":
            from kiros.catalog_probe import probe

            inventory = await invoke("agent_inventory", {})
            if not owner["session"]:
                inventory = probe(inventory, args.bridge_config)
            try:
                grants = coordinator.inventory_engines(inventory)
            except KirosError as exc:
                output(
                    args,
                    {
                        "state": "blocked",
                        "connection": "verified",
                        "principal": principal,
                        "session": owner["session"],
                        "error": exc.key,
                        "next": str(exc),
                    },
                )
                return 2
            rows = {
                row["id"]: row
                for row in inventory["agents"]
                if isinstance(row, dict) and isinstance(row.get("id"), str)
            }
            profiles = [
                {
                    "api": e.agent,
                    **catalog_status(rows[e.agent]),
                    "authentication": rows[e.agent].get("authentication_status"),
                    "approval_required": rows[e.agent]["visible_handoff"]["permission"].get(
                        "approval_required"
                    ),
                    "configured_model": e.configured_model,
                    "selectable": [m.id for m in e.models],
                    "model_options": [
                        {
                            "id": m.id,
                            "tools": m.tools,
                            "paid": m.paid,
                            "usd_per_million_in_out": m.price_per_million,
                        }
                        for m in e.models
                    ],
                    "tools": list(e.tool_operations),
                }
                for e in grants
            ]
            try:
                engine, model = await profile(
                    invoke,
                    runtime,
                    args.model or config.model,
                    args.allow_tool,
                    inventory=inventory,
                )
            except KirosError as exc:
                output(
                    args,
                    {
                        "state": "blocked",
                        "connection": "verified",
                        "principal": principal,
                        "session": owner["session"],
                        "profiles": profiles,
                        "error": exc.key,
                        "next": str(exc),
                    },
                )
                return 2
            selected = engine.model(model)
            legacy = coordinator.legacy_route(runtime.options.get("config_path"), engine)
            local_probe = rows[engine.agent].get("diagnostic_only") is True
            blocked = legacy or local_probe
            reason = "worker.vault" if legacy else "worker.catalog"
            row = {
                "state": "blocked" if blocked else "ready",
                "selection_verified": True,
                "selection_source": "pinned_tollgate_readonly" if local_probe else "bridge",
                "dispatch_verified": False,
                **({"error": reason, "next": t(reason)} if blocked else {}),
                "connection": "verified",
                "profiles": profiles,
                "principal": principal,
                "session": owner["session"],
                "api": engine.agent,
                "model": model,
                "tools": list(engine.tool_operations),
                "model_tools": selected.tools if selected else None,
                "usd_per_million_in_out": selected.price_per_million if selected else None,
                "budget": await budget(invoke, args.worker_budget) if args.worker_budget else None,
            }
            output(args, row)
            return 2 if blocked else 0
        if args.action == "run":
            engine, model = await profile(
                invoke, runtime, args.model or config.model, args.allow_tool
            )
            runtime.select_api(engine)
            job = {
                "id": args.job,
                "schema": 1,
                "binding": owner,
                "api": engine.agent,
                "model": model,
                "tools": sorted(set(args.allow_tool)),
                "stop_usd": args.stop_usd,
                "budget_ids": args.worker_budget,
                "budget": await budget(invoke, args.worker_budget) if args.worker_budget else None,
                "steps": make_steps(args.items),
                "events": [],
                "state": "ready",
                "transfer_key": team_work.new_key(),
                "handoff": None,
            }
            checkpoint(args, store, job, event="plan")
        if args.action in ("handoff", "receipt"):
            return await transfer(args, store, job, invoke)
        if args.action == "resume" and args.stop_usd is not None:
            job["stop_usd"] = args.stop_usd
            checkpoint(args, store, job, event="threshold_updated")
        if args.action in ("resume", "extend") and job["budget_ids"]:
            job["budget"] = await budget(invoke, job["budget_ids"])
            checkpoint(args, store, job, event="budget")
        if args.action == "extend":
            if (
                job["state"] != "completed"
                or len(job["steps"]) + len(args.items) > 64
                or job["handoff"]
            ):
                raise KirosError("worker.plan")
            job["steps"].extend(make_steps(args.items))
            job["state"] = "ready"
            checkpoint(args, store, job, event="extended")
        await execute(args, store, job, invoke, runtime)
        return report(args, job)


def dispatch(args, config):
    if args.worker_budget:
        try:
            args.worker_budget = [str(uuid.UUID(x)) for x in args.worker_budget]
        except ValueError:
            raise KirosError("worker.plan") from None
    if args.action == "doctor":
        return asyncio.run(connected(args, config))
    if args.stop_usd is not None and (
        args.action not in ("run", "preview", "resume")
        or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,18})?", args.stop_usd)
    ):
        raise KirosError("worker.plan")
    if args.action == "list":
        if args.job or args.step or args.instructions_file or args.send:
            raise KirosError("worker.plan")
        root = Journal("index").root
        jobs = [
            summary(Journal(p.stem).read())
            for p in root.glob("*.json")
            if ORDER_ID.fullmatch(p.stem)
        ]
        output(args, {"jobs": sorted(jobs, key=lambda r: r["updated"], reverse=True)})
        return 0
    if not args.job or not ORDER_ID.fullmatch(args.job):
        raise KirosError("worker.plan")
    if (
        (args.step or args.instructions_file)
        and args.action not in ("run", "extend", "preview")
        or (args.api or args.model or args.allow_tool or args.worker_budget)
        and args.action not in ("run", "preview")
        or args.continue_budget
        and args.action != "resume"
        or (args.watch or args.refresh)
        and args.action != "status"
        or (args.team or args.to or args.to_session or args.note or args.send)
        and args.action != "handoff"
    ):
        raise KirosError("worker.plan")
    if args.action in ("run", "preview", "extend"):
        args.items = prompts(args)
        if args.action == "preview":
            output(
                args,
                {
                    "id": args.job,
                    "state": "preview",
                    "cwd": os.getcwd(),
                    "api": args.api,
                    "model": args.model or config.model,
                    "steps": args.items,
                    "tools": args.allow_tool,
                    "stop_usd": args.stop_usd,
                    "worker_budget": args.worker_budget,
                },
            )
            return 0
    store = Journal(args.job)
    if store.path.exists() and "direct" in store.read():
        raise KirosError("worker.plan")
    if args.action == "log":
        output(args, {"id": args.job, "events": store.read()["events"]})
        return 0
    if args.action == "status":
        snapshot = store.read()
        if (not args.refresh and not args.watch) or snapshot["state"] in {
            "completed",
            "failed",
            "cancelled",
            "blocked",
        }:
            return report(args, snapshot)
    if args.action == "handoff" and not args.send:
        output(args, handoff_request(args, store.read())["request"])
        return 0
    if args.action == "status" and args.watch:
        # A concurrent runner owns the lock. Follow its already durable events,
        # without opening another daemon connection or modifying the journal.
        index = 0
        while True:
            try:
                with store.writer():
                    break
            except KirosError as exc:
                if exc.key != "worker.busy":
                    raise
            if store.path.exists():
                snapshot = store.read()
                for item in snapshot["events"][index:]:
                    output(args, item, event=True)
                index = len(snapshot["events"])
            time.sleep(0.4)
        if index:
            snapshot = store.read()
            for item in snapshot["events"][index:]:
                output(args, item, event=True)
            return report(args, snapshot)
    with store.writer():
        if args.action == "run":
            if os.path.lexists(store.path):
                raise KirosError("worker.exists")
            job = None
        else:
            job = store.read()
            if job["handoff"] and args.action in ("resume", "extend"):
                raise KirosError("worker.sent")
            if args.action == "resume" and args.stop_usd is not None:
                if job["state"] != "threshold" or Decimal(args.stop_usd) <= Decimal(
                    job["stop_usd"]
                ):
                    raise KirosError("worker.plan")
                if usage(job)["reported_cost_usd"] is None:
                    raise KirosError("worker.cost_unknown")
            if args.continue_budget and job["state"] != "paused":
                raise KirosError("worker.pause")
            if args.action == "resume" and job["state"] == "completed":
                return report(args, job)
        return asyncio.run(connected(args, config, store, job))


def run(rest, config, parent=None):
    doctor = rest[0] == "doctor"
    try:
        args = parser(doctor).parse_args(rest[1:])
    except SystemExit as exc:
        if exc.code and ("--json" in rest or "--jsonl" in rest):
            print(
                json.dumps({"state": "error", "error": "worker.plan", "message": t("worker.plan")})
            )
            return 2
        raise
    if doctor:
        args.action = "doctor"
    try:
        if parent:
            if args.session_file or args.principal or args.bridge_config:
                raise KirosError("worker.binding")
            args.principal = parent.options.get("principal")
            args.bridge_config = parent.options.get("config_path")
            if doctor or args.action in ("preview", "run"):
                args.api = args.api or parent._agent
        with commands.session_file_override(args.session_file):
            return dispatch(args, config)
    except (KeyboardInterrupt, asyncio.CancelledError):
        code = 130
        error = KirosError("worker.interrupted")
    except KirosError as exc:
        error = exc
        code = 2
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        code = 2
        error = KirosError("worker.storage")
    hint = label(
        "Zugang und Rechte mit kiros doctor prüfen.", "Check access and grants with kiros doctor."
    )
    if doctor:
        hint = label(
            "Bridge-Konfiguration, API-Profil und Anmeldung prüfen.",
            "Check bridge configuration, API profile and sign-in.",
        )
    if not doctor and args.job and ORDER_ID.fullmatch(args.job):
        hint = (
            "kiros task list" if error.key == "worker.missing" else f"kiros task status {args.job}"
        )
    row = {"state": "error", "error": error.key, "message": str(error), "next": hint}
    if args.json or args.jsonl:
        output(args, row)
    else:
        print(visible(f"{error}  {hint}"), file=sys.stderr)
    return code
