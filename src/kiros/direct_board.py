"""One ThreadDesk writer for both hosts. SSH transports JSON, never shell arguments."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from kiros.errors import KirosError


def require(condition, key="worker.plan"):
    if not condition:
        raise KirosError(key)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def clean(text, limit=8000):
    from threaddesk.core.secrets import reject_secrets

    require(isinstance(text, str) and 0 < len(text.strip()) <= limit)
    require(not re.search(r"(?i)\b(?:sk-(?:or-|proj-)?[\w-]{12,}|github_pat_\w{16,})", text))
    try:
        return reject_secrets(text.strip())
    except Exception:
        raise KirosError("worker.secret") from None


def settings():
    path = Path.home() / ".config/kiros/direct.json"
    if not path.exists():
        return {"version": 1, "grants": {}}
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "r") as stream:
        info = os.fstat(stream.fileno())
        require(info.st_uid == os.getuid() and not info.st_mode & 0o077, "worker.permissions")
        data = json.load(stream)
    require(data["version"] == 1)
    return data


def remote(alias, payload):
    require(isinstance(alias, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", alias))
    response = subprocess.run(
        [
            "ssh",
            "-T",
            "-oBatchMode=yes",
            "-oStrictHostKeyChecking=yes",
            alias,
            'exec "$HOME/.local/bin/kiros" worker rpc',
        ],
        input=json.dumps({"version": 1, **payload}),
        text=True,
        capture_output=True,
        timeout=90,
    )
    row = json.loads(response.stdout)
    require(row["version"] == 1, "worker.remote")
    if response.returncode:
        reason = row.get("error", "worker.remote")
        require(
            isinstance(reason, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,96}", reason),
            "worker.remote",
        )
        raise KirosError(reason)
    return row["result"]


def local(command, args, **extra):
    from threaddesk.api.service import ThreadService
    from threaddesk.services.commands import CommandApplication

    require(command in ("worker.context", "worker.status", "worker.event", "command.operation"))
    app = CommandApplication(ThreadService())
    envelope = dict(version=1, workspace_id=app.workspace_id, command=command, arguments=args)
    if command == "worker.event":
        require(extra.pop("owner") == app.workspace_id, "worker.owner")
    require(set(extra) <= {"operation_id", "expected_revision"})
    request = {**envelope, **extra}
    page = app.call(request, read_only=command != "worker.event")
    if "result" in page:
        return page["result"]
    parts = [page["result_page"]]
    while page["next_offset"] is not None:
        page = app.call(
            {
                **request,
                "result_digest": page["result_digest"],
                "result_offset": page["next_offset"],
            },
            read_only=command != "worker.event",
        )
        parts.append(page["result_page"])
    return json.loads("".join(parts))


def owner(command, args, **extra):
    peer = settings().get("owner_ssh")
    if peer:
        return remote(peer, dict(command=command, args=args, extra=extra))
    return local(command, args, **extra)


def context(thread):
    here = local("worker.context", {"id": thread})
    require(not here["metadata_conflict_count"], "worker.conflict")
    if settings().get("owner_ssh"):
        require(here["mirror_id"], "worker.unbound")
        there = owner("worker.context", {"id": here["mirror_id"]})
        require(
            there["id"] == here["mirror_id"]
            and not there["metadata_conflict_count"]
            and there["context_sha256"] == here["context_sha256"],
            "worker.mirror",
        )
    else:
        require(not here["mirror_id"], "worker.owner")
        there = here
    return {"source": here, "owner": there}


def history(job):
    revision = None
    rows = []
    binding = job["context"]["owner"]
    args = {"id": binding["id"], "work_id": job["id"], "limit": 100}
    while True:
        page = owner("worker.status", {**args, "offset": len(rows)})
        require(page["owner"] and page["id"] == binding["id"], "worker.owner")
        if rows:
            require(revision == page["revision"], "worker.conflict")
        revision = page["revision"]
        rows.extend(page["events"])
        if page["next_offset"] is None:
            break
    if rows:
        require(rows[0]["workspace_id"] == binding["workspace_id"], "worker.owner")
    return {**page, "events": rows}


def publish(job, kind, content, *, snapshot=None, operation=None, **extra):
    board = snapshot or history(job)
    target = job["context"]["owner"]
    args = dict(
        id=target["id"],
        work_id=job["id"],
        worker_id=job["worker_id"],
        source_revision=target["revision"],
        session_id=job["session_id"],
        generation=job["generation"],
        event=kind,
        content=clean(content),
        **extra,
    )
    if job.get("pty"):
        args["cli_session_id"] = job["pty"]["session_id"]
    op = "kw-" + digest([job["id"], job["session_id"], operation or args])
    try:
        answer = owner(
            "worker.event",
            args,
            expected_revision=board["revision"],
            operation_id=op,
            owner=target["workspace_id"],
        )
    except Exception:
        receipt = owner("command.operation", {"operation_id": op})
        if receipt.get("found") is False and history(job)["revision"] != board["revision"]:
            raise KirosError("worker.revision_conflict") from None
        require(receipt.get("state") == "complete", "worker.unconfirmed")
        answer = receipt["result"]
    entry = answer["entry"]
    require(all(entry.get(k) == v for k, v in args.items()), "worker.receipt")
    require(entry in history(job)["events"], "worker.receipt")
    return entry


def trace(job):
    """Project actual TD receipts to Authority Envelope v1. Never issue an ALLOW."""
    from threaddesk.core.authority_event import compute_event_hash, validate_trace

    events = []
    for row in history(job)["events"]:
        kind = row["event"]
        item = dict(
            schema_version="1",
            source_tool="threaddesk",
            trace_id=job["id"],
            span_id=row["session_id"],
            event_id=row["event_id"],
            timestamp=row["recorded_at"],
            action="worker." + kind,
            actor=dict(agent_id=row["worker_id"], workload_id=job["id"], role="worker"),
            resource=row["id"],
            result_ref=row.get("evidence_ref", row["event_id"]),
            event_type={
                "assigned": "delegation.created",
                "reassigned": "delegation.created",
                "active": "work.started",
                "blocked": "request.blocked",
                "failed": "incident.opened",
                "unknown": "incident.opened",
                "result": "work.finished",
                "stopped": "work.finished",
            }.get(kind, "tool.result"),
        )
        if events:
            item["previous_event_hash"] = events[-1]["event_hash"]
        item["event_hash"] = compute_event_hash(item)
        events.append(item)
    if events:
        validate_trace(events)
    return {"events": events}


def thread_content(binding):
    """Only material from the already bound thread may be attached to a model request."""
    from threaddesk.api.service import ThreadService
    from threaddesk.services.commands.model import workspace_identity
    from threaddesk.services.commands.validation import encode

    store = ThreadService().store
    require(workspace_identity(store) == binding["workspace_id"], "worker.owner")
    item = store.get_thread(binding["id"])
    fields = [item.title, item.description, item.context.notes]
    require(
        item.id == binding["id"]
        and hashlib.sha256(encode(fields).encode()).hexdigest() == binding["context_sha256"],
        "worker.context_changed",
    )
    return clean(json.dumps(fields, ensure_ascii=False), 16000)
