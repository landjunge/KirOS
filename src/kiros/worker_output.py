"""Worker CLI grammar and rendering. JSON keeps prompts out of status and log."""

import argparse
import json
import sys
from decimal import Decimal

from kiros import commands
from kiros.i18n import get_language, t
from kiros.text import visible


def label(de, en):
    return de if get_language() == "de" else en


def parser(doctor):
    p = argparse.ArgumentParser(
        prog="kiros doctor" if doctor else "kiros task",
        allow_abbrev=False,
        description=label(
            "Zugang, Sitzung, Modelle und Rechte prüfen."
            if doctor
            else "kiros task run review --step 'Prüfe' --step 'Fasse zusammen'",
            "Check access, session, models and grants."
            if doctor
            else "Example: kiros task run review --step 'Review' --step 'Summarize'",
        ),
    )
    commands._bridge_options(p)
    output = p.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help=label("Ein Ergebnis", "One result"))
    output.add_argument(
        "--jsonl", action="store_true", help=label("Fortlaufende Ereignisse", "Live events")
    )
    p.add_argument("--api", help=t("help.api"))
    p.add_argument("--model", help=t("help.model"))
    p.add_argument("--allow-tool", action="append", default=[], metavar="OP")
    p.add_argument(
        "--worker-budget",
        nargs=2,
        metavar=("WORKSPACE_UUID", "MEMBER_UUID"),
        help=label(
            "TollGate-Budget lesen (keine Änderung)", "Read TollGate budget without changing it"
        ),
    )
    if not doctor:
        p.add_argument(
            "action",
            choices=(
                "preview",
                "run",
                "status",
                "resume",
                "extend",
                "log",
                "list",
                "handoff",
                "receipt",
            ),
        )
        p.add_argument("job", nargs="?")
        p.add_argument(
            "--step",
            action="append",
            default=[],
            metavar="TEXT",
            help=label("Je Arbeitsschritt einmal", "Repeat for each step"),
        )
        p.add_argument("--instructions-file", metavar="FILE", help=t("help.instructions_file"))
        p.add_argument(
            "--stop-usd",
            help=label(
                "Prüfschwelle vor dem nächsten Schritt, kein Kostenlimit",
                "Threshold before next step, not a spending cap",
            ),
        )
        p.add_argument(
            "--watch",
            action="store_true",
            help=label("Laufenden Schritt verfolgen", "Follow current step"),
        )
        p.add_argument(
            "--refresh",
            action="store_true",
            help=label("Originalzustand abrufen", "Read original task"),
        )
        p.add_argument(
            "--continue-budget",
            action="store_true",
            help=label(
                "Aktuelle Budgetpause einmal fortsetzen", "Resume current budget pause once"
            ),
        )
        p.add_argument("--team")
        p.add_argument("--to", metavar="MEMBER")
        p.add_argument("--to-session", help=t("team.help.to_session"))
        p.add_argument("--note", help=label("Expliziter Übergabetext", "Explicit handoff text"))
        p.add_argument(
            "--send", action="store_true", help=label("Geprüfte Übergabe senden", "Send handoff")
        )
    return p


def usage(job):
    steps = [s for s in job["steps"] if s["state"] != "pending"]
    fields = {}
    for key in ("prompt_tokens", "completion_tokens", "tool_call_count", "reported_cost_usd"):
        values = [s.get("usage", {}).get(key) for s in steps]
        if None in values:
            fields[key] = None
        elif key == "reported_cost_usd":
            fields[key] = format(sum(map(Decimal, values), Decimal(0)), "f")
        else:
            fields[key] = sum(values)
    return fields


def summary(job):
    return {
        k: job[k]
        for k in ("id", "state", "api", "model", "updated", "stop_usd", "budget", "handoff")
    } | {
        "done": sum(s["state"] == "completed" for s in job["steps"]),
        "total": len(job["steps"]),
        "usage": usage(job),
    }


def output(args, row, *, event=False):
    if args.json or args.jsonl:
        if not event or args.jsonl:
            print(json.dumps(row, ensure_ascii=True), flush=True)
        return
    if "profiles" in row:
        print(visible(f"KiraBridge  {row['connection']}  ·  {row['principal']}  ·  {row['state']}"))
        for profile in row["profiles"]:
            tools = ", ".join(profile["tools"]) or "–"
            print(
                visible(
                    f"{profile['api']}  ·  {profile['configured_model'] or '?'}  ·  "
                    f"{len(profile['selectable'])} {label('wählbar', 'selectable')}  ·  {tools}"
                )
            )
            for choice in profile["model_options"]:
                print(
                    visible(
                        f"  {choice['id']}  ·  tools={choice['tools']}  ·  paid={choice['paid']}"
                    )
                )
            if profile.get("catalog_status"):
                print(
                    visible(
                        f"  TollGate {profile['catalog_status']}  ·  Rev {profile['revision']}  "
                        f"·  Sync {profile['synced']}  ·  "
                        f"{label('unbekannt', 'unknown')} {profile['unknown_models']}  ·  "
                        f"{label('fehlend', 'missing')} {profile['missing_models']}"
                    )
                )
        for key in ("model", "selection_source", "usd_per_million_in_out", "budget", "next"):
            if row.get(key) is not None:
                print(visible(f"{key}  {row[key]}"))
        return
    if "jobs" in row:
        for item in row["jobs"]:
            output(args, item)
        if not row["jobs"]:
            print(label("Keine Aufträge.", "No jobs."))
        return
    if "events" in row:
        for item in row["events"]:
            output(args, item)
        return
    if "state" in row and "usage" in row:
        u = row["usage"]

        def field(k):
            return "?" if u.get(k) is None else str(u[k])

        text = (
            f"{row.get('at', '')} {row['id']}  {row['done']}/{row['total']}  {row['state']}  "
            f"{row['api']}/{row['model']}  ↑{field('prompt_tokens')} ↓{field('completion_tokens')} "
            f"USD {field('reported_cost_usd')}  Tools {field('tool_call_count')}"
        )
        if row.get("stop_usd"):
            text += f"  {label('Schwelle', 'Threshold')} USD {row['stop_usd']}"
        if row.get("budget"):
            text += f"  TollGate µUSD {row['budget']}"
        if row.get("task_id"):
            text += f"  {row['task_id']} {row.get('event') or ''}"
        print(visible(text.strip()), file=sys.stderr if event else sys.stdout, flush=True)
        for i, step in enumerate(row.get("steps", []), 1):
            print(visible(f"{i}. {step['state']}  {step['task_id']}  {step.get('error') or ''}"))
            if step.get("selected_model") or step.get("tollgate"):
                print(
                    visible(
                        f"  {step.get('selected_model') or '?'}  "
                        f"TollGate {step.get('tollgate') or '?'}"
                    )
                )
            if step.get("approval_url"):
                print(step["approval_url"])
            if step.get("answer"):
                print(visible(step["answer"]))
        if row.get("handoff"):
            print(visible(str(row["handoff"])))
        if row.get("next"):
            print(visible(row["next"]))
        return
    for key, value in row.items():
        print(visible(f"{key}  {value if value is not None else '?'}"))


def report(args, job):
    row = summary(job)
    row["tools"] = job["tools"]
    row["steps"] = [
        {k: v for k, v in s.items() if k not in ("prompt", "pause", "resumed")}
        for s in job["steps"]
    ]
    state = job["state"]
    command = f"kiros task resume {job['id']}"
    if job["handoff"]:
        row["next"] = (
            f"kiros task receipt {job['id']}" if job["handoff"].get("work_id") else t("worker.sent")
        )
    elif state == "paused":
        row["next"] = (
            label("TollGate prüfen. Danach ", "Check TollGate first. Then ")
            + command
            + " --continue-budget"
        )
    elif state == "approval":
        row["next"] = (
            label("In KiraBridge freigeben, dann ", "Approve in KiraBridge, then ") + command
        )
    elif state == "budget_blocked":
        row["next"] = (
            label("TollGate-Budget prüfen. Danach ", "Check TollGate budget. Then ") + command
        )
    elif state == "threshold":
        if row["usage"]["reported_cost_usd"] is None:
            row["next"] = t("worker.cost_unknown")
        else:
            row["next"] = (
                label(
                    "Lokale Schwelle erreicht. Optional erhöhen mit ",
                    "Local threshold reached. To raise it use ",
                )
                + command
                + " --stop-usd <USD>"
            )
    elif state in ("failed", "blocked", "cancelled"):
        row["next"] = label(
            "Fehler und Rechte mit kiros doctor prüfen.",
            "Inspect error and permissions with kiros doctor.",
        )
    elif state != "completed":
        row["next"] = command
    output(args, row)
    if state == "completed" or args.action == "status":
        return 0
    return 2 if state in ("failed", "blocked", "cancelled") else 3
