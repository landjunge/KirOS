"""One team-scoped work observation. Never retain or render the full MCP row."""

from __future__ import annotations

import math
import re

from kiros import coordinator
from kiros.errors import KirosError
from kiros.i18n import t
from kiros.team_work import LOCAL_SESSION, MAX_GENERATION, NAME

TEAM = re.compile(r"[a-zA-Z0-9_-]{1,128}")
WORK = re.compile(r"tw-[0-9a-f]{32}")
TERMINAL = {"blocked", "cancelled", "completed", "failed", "unknown"}
STATES = TERMINAL | {
    "queued_manual",
    "accepted_manual",
    "queued",
    "dispatching",
    "created",
    "accepted",
    "running",
    "processing_result",
}


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _timestamp(value):
    return type(value) in (float, int) and 0 < value < 2**63 and math.isfinite(value)


async def read(team_id: str, work_id: str, **options) -> dict:
    for field, pattern, value in (("team_id", TEAM, team_id), ("work_id", WORK, work_id)):
        if not _matches(pattern, value):
            raise KirosError("work.field", field=field)
    row = await coordinator.call(
        "team_work_get", {"team_id": team_id, "work_id": work_id}, **options
    )
    # A successful row also has an error column (null or a work failure code).
    # Never echo tool errors, titles, evidence contents or other untrusted text.
    if (
        not isinstance(row, dict)
        or isinstance(row.get("error"), dict)
        or row.get("team_id") != team_id
        or row.get("id") != work_id
        or not _matches(NAME, row.get("assignee"))
        or not isinstance(row.get("state"), str)
        or row["state"] not in STATES
    ):
        raise KirosError("overview.invalid")
    return _project(row)


def _reported_activity(proof, principal, target, generation) -> str:
    # The host validates freshness. A report can only refine a targeted receipt.
    if (
        target is None
        or not isinstance(proof, dict)
        or proof.get("stale")
        or type(proof.get("seq")) is not int
        or proof["seq"] <= 0
        or proof.get("principal") != principal
        or proof.get("worker_session") != target
        or type(proof.get("session_generation")) is not int
        or proof["session_generation"] != generation
    ):
        return "unknown"
    if proof.get("status") == "progress":
        return "reported_progress"
    if proof.get("status") == "blocked":
        return "reported_blocker"
    return "unknown"


def _project(row: dict) -> dict:
    state = row["state"]
    target = row.get("assignee_session")
    result = {
        "team_id": row["team_id"],
        "work_id": row["id"],
        "state": state,
        "assignee_session": None,
        "worker_session": None,
        "session_generation": None,
        "acceptance": "unknown",
        "activity": "unknown",
        "live": "unknown",
        "evidence_status": "missing",
    }
    evidence = row.get("evidence")
    if target is not None:
        if not _matches(LOCAL_SESSION, target):
            result["evidence_status"] = "inconsistent"
            return result
        result["assignee_session"] = target
    if not isinstance(evidence, dict) or not evidence:
        return result
    kind = evidence.get("kind")
    if kind not in ("assignee_receipt", "assignee_report", "core_task_observation"):
        return result
    result["evidence_status"] = "inconsistent"
    if row.get("stale") or evidence.get("stale"):
        result["evidence_status"] = "stale"
        return result
    if kind == "core_task_observation":
        # Dispatch itself sets started. Only an observed matching Core task
        # can attest execution, never a particular CLI window.
        core = "team-" + row["id"]
        if (
            target is None
            and row.get("core_task_id") == evidence.get("core_task_id") == core
            and evidence.get("core_state")
            == ("completed" if state == "processing_result" else state)
        ):
            if state not in ("running", "processing_result", "completed"):
                result["evidence_status"] = "missing"
                return result
            result["activity"] = "core_running" if state == "running" else "core_completed"
            result["evidence_status"] = "recorded" if state == "running" else "historical"
        return result
    worker = evidence.get("worker_session")
    generation = evidence.get("session_generation")
    if worker is None or generation is None or row.get("session_generation") is None:
        result["evidence_status"] = "missing"
        return result
    if (
        evidence.get("principal") != row["assignee"]
        or not _matches(LOCAL_SESSION, worker)
        or target is not None
        and target != worker
        or type(generation) is not int
        or not 0 <= generation <= MAX_GENERATION
        or type(row["session_generation"]) is not int
        or row.get("core_task_id") is not None
    ):
        return result
    if generation != row["session_generation"]:
        result["evidence_status"] = "stale"
        return result
    claimed = row.get("claimed")
    if kind == "assignee_receipt":
        if state != "accepted_manual" or not _timestamp(claimed) or row.get("finished") is not None:
            return result
        result["evidence_status"] = "recorded"
        result["activity"] = _reported_activity(
            row.get("progress_evidence"), row["assignee"], target, generation
        )
    else:
        finished = row.get("finished")
        if (
            state not in ("completed", "failed")
            or not _timestamp(finished)
            or (target is not None and claimed is None)
            or claimed is not None
            and (not _timestamp(claimed) or claimed > finished)
        ):
            return result
        result["activity"] = "worker_report"
        result["evidence_status"] = "historical"
    result.update(worker_session=worker, session_generation=generation)
    if claimed is not None:
        result["acceptance"] = "recorded"
    return result


def render(data: dict) -> str:
    unknown = t("overview.unknown")
    generation = data["session_generation"]
    return "\n".join(
        (
            f"{data['team_id']} · {data['work_id']} · {data['state']}",
            f"{t('detail.target')}  {data['assignee_session'] or unknown}",
            f"{t('detail.acceptance')}  {t('detail.' + data['acceptance'])}",
            f"{t('detail.worker')}  {data['worker_session'] or unknown} · "
            f"Generation {generation if generation is not None else unknown}",
            f"{t('detail.activity')}  {t('detail.' + data['activity'])}",
            f"{t('overview.evidence')}  {t('detail.' + data['evidence_status'])} · Live {unknown}",
        )
    )
