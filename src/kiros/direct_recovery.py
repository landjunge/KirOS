"""Reconcile a lost host by observing the original task. Never submit from this path."""

import asyncio

from kiros import coordinator, team_work, worker
from kiros.direct_board import clean, history, publish, require, settings
from kiros.direct_runner import evidence, save


async def observe_original(step):
    principal = settings().get("principal", "local")
    async with coordinator.connection(principal=principal) as invoke:
        await team_work.verify_account(invoke, principal)
        task = await invoke("task_get", {"task_id": step["task_id"]})
        require(
            task.get("id") == step["task_id"] and task.get("operation") == "agent.execute",
            "worker.unknown",
        )
        worker.observe(step, task)


def reconcile(store, job):
    board = history(job)
    last = board["last"]
    require(
        last
        and last["session_id"] == job["session_id"]
        and last["generation"] == job["generation"]
        and last["worker_id"] == job["worker_id"],
        "worker.unknown",
    )
    if last["event"] in ("result", "verified", "failed", "stopped"):
        save(store, job, "result" if last["event"] == "verified" else last["event"])
        return
    require(job["state"] not in ("configured", "blocked"), "worker.plan")
    pending = [s for s in job["steps"] if s["state"] not in ("completed", "pending")]
    require(len(pending) <= 1, "worker.unknown")
    if pending:
        step = pending[0]
        asyncio.run(observe_original(step))
        require(step["state"] in ("completed", "failed", "blocked", "cancelled"), "worker.unknown")
        if step["state"] == "completed":
            require(step.get("selected_model") == job["model"], "worker.profile")
            step["answer"] = clean(step["answer"])
        store.save(job)
    final = job["steps"][-1]
    require(
        not any(
            r["generation"] == job["generation"]
            and r["event"] in ("answer", "change")
            and not any(
                e["event"] == "applied" and e.get("reply_to") == r["event_id"]
                for e in board["events"]
            )
            for r in board["events"]
        ),
        "worker.change_pending",
    )
    if final["state"] == "completed" and not final["answer"].startswith("QUESTION:"):
        require(final.get("selected_model") == job["model"], "worker.profile")
        publish(job, "result", final["answer"], snapshot=board, **evidence(final))
        save(store, job, "result")
    else:
        publish(job, "failed", "Confirmed host exit", snapshot=board, **evidence(final))
        save(store, job, "failed")
