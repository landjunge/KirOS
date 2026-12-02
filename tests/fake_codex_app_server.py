"""Minimal stand-in for `codex app-server` over stdio JSON-RPC (tests only).

Usage: fake_codex_app_server.py app-server --state FILE [--mode MODE]
Like Codex 0.172 stdio, it reports a turn only through events (turn/started,
item/completed, turn/completed) and refuses thread/turns/list.
Modes: normal, slow (finishes 0.6 s later), lost-response (never answers turn/start
but runs the turn), crash-mid-turn (exits before the turn finishes), no-final, late-evidence
(contradicting evidence after the reported end), conflict-on-close (the same
contradiction, sent only when the process is asked to end), hold-stdout (the child ends but its
output pipe stays open, so the reader cannot finish), probe (what scripts/codex_host_probe.py
needs: turns end after 0.6 s, a task text with DREI loses its turn/start answer, a task text
with "Schreibe die Zahlen" keeps running), probe-no-final (probe without final answers).
FILE counts turn/start requests across restarts, in total and per clientUserMessageId (by_client).
"""

import json
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

args = sys.argv[1:]
state_file = Path(args[args.index("--state") + 1])
mode = args[args.index("--mode") + 1] if "--mode" in args else "normal"
lock = threading.Lock()
PROBE_MODES = {"probe", "probe-no-final"}


def write(payload):
    with lock:
        sys.stdout.write(json.dumps(payload) + "\n")
        sys.stdout.flush()


def event(method, params):
    write({"method": method, "params": params})


def count_turn_start(client_id=None):
    state = json.loads(state_file.read_text()) if state_file.exists() else {"turn_starts": 0}
    state["turn_starts"] += 1
    by_client = state.setdefault("by_client", {})
    by_client[client_id] = by_client.get(client_id, 0) + 1
    state_file.write_text(json.dumps(state))
    return state["turn_starts"]


def finish(thread_id, turn_id, text):
    if mode not in {"no-final", "probe-no-final"}:
        event(
            "item/completed",
            {
                "threadId": thread_id,
                "turnId": turn_id,
                "completedAtMs": 1,
                "item": {
                    "type": "agentMessage",
                    "phase": "final_answer",
                    "text": "A" * 262145 if mode == "oversized-final" else "ANTWORT: " + text,
                },
            },
        )
    event(
        "turn/completed",
        {"threadId": thread_id, "turn": {"id": turn_id, "status": "completed", "items": []}},
    )
    last_turn[:] = [thread_id, turn_id]
    if mode == "late-evidence":
        contradict(thread_id, turn_id)


def contradict(thread_id, turn_id):
    """Contradicting evidence for a turn whose end was already reported."""
    event(
        "item/completed",
        {
            "threadId": thread_id,
            "turnId": turn_id,
            "completedAtMs": 2,
            "item": {"type": "agentMessage", "phase": "final_answer", "text": "ANDERS"},
        },
    )
    event(
        "turn/completed",
        {"threadId": thread_id, "turn": {"id": turn_id, "status": "failed", "items": []}},
    )


last_turn = []


def on_terminate(*_):
    # conflict-on-close: the contradiction arrives while its owner closes the process.
    if mode == "conflict-on-close" and last_turn:
        contradict(*last_turn)
    if mode == "hold-stdout":
        # The child ends, but a helper keeps the pipe open: its reader cannot reach EOF.
        subprocess.Popen(["sleep", "4"], stdin=subprocess.DEVNULL)
    sys.exit(0)


signal.signal(signal.SIGTERM, on_terminate)


threads = 0
active = {}  # thread id -> running turn id (Codex appends turn/start input to it)
for line in sys.stdin:
    message = json.loads(line)
    method, params, identifier = message.get("method"), message.get("params", {}), message.get("id")
    if identifier is None:
        continue
    if method == "initialize":
        if mode == "reject-initialize":
            write({"id": identifier, "error": {"code": -32603, "message": "synthetic"}})
            continue
        write({"id": identifier, "result": {"userAgent": "fake/1"}})
    elif method == "thread/start":
        threads += 1
        write({"id": identifier, "result": {"thread": {"id": f"thread-{threads}"}}})
    elif method == "turn/start":
        number = count_turn_start(params.get("clientUserMessageId"))
        thread_id = params["threadId"]
        text = params["input"][0]["text"]
        if mode == "steer-when-busy" and active.get(thread_id):
            turn_id = active[thread_id]
            event(
                "item/completed",
                {
                    "threadId": thread_id,
                    "turnId": turn_id,
                    "completedAtMs": 1,
                    "item": {
                        "type": "userMessage",
                        "clientId": params.get("clientUserMessageId"),
                        "content": [{"type": "text", "text": text, "text_elements": []}],
                    },
                },
            )
            write({"id": identifier, "result": {"turn": {"id": turn_id, "status": "inProgress"}}})
            continue
        turn_id = f"turn-{number}"
        if mode == "missing-turn-id":
            write({"id": identifier, "result": {"turn": {}}})
            continue
        if mode == "steer-when-busy":
            active[thread_id] = turn_id
        event(
            "turn/started",
            {"threadId": thread_id, "turn": {"id": turn_id, "status": "inProgress", "items": []}},
        )
        event(
            "item/completed",
            {
                "threadId": thread_id,
                "turnId": turn_id,
                "completedAtMs": 1,
                "item": {
                    "type": "userMessage",
                    "clientId": params.get("clientUserMessageId"),
                    "content": [{"type": "text", "text": text, "text_elements": []}],
                },
            },
        )
        lost = mode == "lost-response" or (mode in PROBE_MODES and "DREI" in text)
        if not lost:
            write({"id": identifier, "result": {"turn": {"id": turn_id, "status": "inProgress"}}})
        if mode == "crash-mid-turn":
            time.sleep(0.2)
            sys.exit(3)
        if mode == "steer-when-busy":
            continue  # stays running: the busy case
        delay = 0.6 if mode in {"slow", "lost-response"} | PROBE_MODES else 0
        if mode in PROBE_MODES and "Schreibe die Zahlen" in text:
            delay = 60  # still running when the probe kills the process
        if delay:
            timer = threading.Timer(delay, finish, (thread_id, turn_id, text))
            timer.daemon = True
            timer.start()
        else:
            finish(thread_id, turn_id, text)
    elif method in {"thread/turns/list", "thread/read"}:
        unsupported = {"code": -32601, "message": "list_turns is not supported yet"}
        write({"id": identifier, "error": unsupported})
    else:
        write({"id": identifier, "error": {"code": -32601, "message": method}})
