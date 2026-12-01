"""Minimal stand-in for `codex app-server` over stdio JSON-RPC (tests only).

Usage: fake_codex_app_server.py app-server --state FILE [--mode MODE]
Modes: normal (a turn finishes at the next listing), slow (after three listings),
crash-after-start (records the turn, then exits without answering turn/start),
no-final (finishes without a final answer).
State persists in FILE so a restarted server still knows earlier turns.
"""

import json
import sys
from pathlib import Path

args = sys.argv[1:]
state_file = Path(args[args.index("--state") + 1])
mode = args[args.index("--mode") + 1] if "--mode" in args else "normal"
state = (
    json.loads(state_file.read_text())
    if state_file.exists()
    else {"threads": {}, "turn_starts": 0, "listings": {}}
)


def save():
    state_file.write_text(json.dumps(state))


def reply(identifier, result):
    sys.stdout.write(json.dumps({"id": identifier, "result": result}) + "\n")
    sys.stdout.flush()


for line in sys.stdin:
    message = json.loads(line)
    method, params, identifier = message.get("method"), message.get("params", {}), message.get("id")
    if identifier is None:
        continue
    if method == "initialize":
        reply(identifier, {"userAgent": "fake/1"})
    elif method == "thread/start":
        thread_id = f"thread-{len(state['threads']) + 1}"
        state["threads"][thread_id] = []
        save()
        reply(identifier, {"thread": {"id": thread_id, "cwd": params.get("cwd")}})
    elif method == "thread/resume":
        reply(identifier, {"thread": {"id": params["threadId"]}})
    elif method == "turn/start":
        turns = state["threads"][params["threadId"]]
        turn_id = f"turn-{state['turn_starts'] + 1}"
        state["turn_starts"] += 1
        text = params["input"][0]["text"]
        turns.append(
            {
                "id": turn_id,
                "status": "inProgress",
                "items": [
                    {
                        "type": "userMessage",
                        "clientId": params.get("clientUserMessageId"),
                        "content": [{"type": "text", "text": text}],
                    }
                ],
                "answer": "ANTWORT: " + text,
            }
        )
        state["listings"][turn_id] = 0
        save()
        if mode == "crash-after-start":
            sys.exit(3)
        reply(identifier, {"turn": {"id": turn_id, "status": "inProgress"}})
    elif method == "thread/turns/list":
        turns = state["threads"][params["threadId"]]
        for turn in turns:
            if turn["status"] != "inProgress":
                continue
            state["listings"][turn["id"]] += 1
            if state["listings"][turn["id"]] >= (3 if mode == "slow" else 1):
                turn["status"] = "completed"
                if mode != "no-final":
                    turn["items"].append(
                        {"type": "agentMessage", "phase": "final_answer", "text": turn["answer"]}
                    )
        save()
        shown = [{key: value for key, value in turn.items() if key != "answer"} for turn in turns]
        reply(identifier, {"data": list(reversed(shown))})
    else:
        sys.stdout.write(json.dumps({"id": identifier, "error": {"message": method}}) + "\n")
        sys.stdout.flush()
