"""Exercise the CLI, durable journal and real MCP transport without a live provider."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from mcp.server.fastmcp import FastMCP

MODEL = "fixture/worker:free"
JOB = "worker-recovery"
FIRST = "Find the marker."
SECOND = "Explain the marker."
MARKER = "result-6a91"


@pytest.fixture
def worker_bridge(tmp_path):
    bridge = FastMCP("worker-fixture", stateless_http=True, json_response=True)
    requests = []
    reads = []
    accepted = threading.Event()
    release = threading.Event()

    @bridge.tool()
    async def session_whoami() -> dict[str, Any]:
        return {"principal": "local", "session": None}

    @bridge.tool()
    async def agent_inventory() -> dict[str, Any]:
        return {
            "agents": [
                {
                    "id": "openrouter",
                    "kind": "openrouter_api",
                    "configured_model": MODEL,
                    "selectable_models": [{"id": MODEL, "paid": False, "tools": True}],
                    "tool_operations": ["file.read", "file.list"],
                    "visible_handoff": {"permission": {"authorized": True}},
                }
            ]
        }

    @bridge.tool()
    async def task_request(request: dict) -> dict[str, Any]:
        requests.append(request)
        if len(requests) == 1:
            # The daemon accepted the task, but the client never received its receipt.
            accepted.set()
            await asyncio.to_thread(release.wait, 60)
        return {"id": request["task_id"], "state": "running"}

    @bridge.tool()
    async def task_get(task_id: str) -> dict[str, Any]:
        reads.append(task_id)
        if not any(row["task_id"] == task_id for row in requests):
            return {"error": {"code": "task_not_found"}}
        first = task_id == requests[0]["task_id"]
        return {
            "id": task_id,
            "state": "completed",
            "result": {
                "success": True,
                "text": MARKER if first else "Explanation complete.",
                "evidence": {
                    "selected_model": MODEL,
                    "prompt_tokens": 12,
                    "completion_tokens": 3,
                    "tool_call_count": 0,
                    "reported_cost_usd": "0.001" if first else "0.002",
                },
            },
        }

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        config = tmp_path / "bridge.toml"
        config.write_text(
            f'host = "127.0.0.1"\nport = {port}\n'
            '[principals.local]\ntoken_env = "WORKER_FIXTURE_TOKEN"\n'
            'agents = ["openrouter"]\n'
            'capabilities = ["task.read", "agent.execute", "file.read", "file.list"]\n',
            encoding="utf-8",
        )
        server = uvicorn.Server(
            uvicorn.Config(
                bridge.streamable_http_app(), log_config=None, access_log=False, ws="none"
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert thread.is_alive() and time.monotonic() < deadline
                time.sleep(0.01)
            yield config, requests, reads, accepted, release
        finally:
            release.set()
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def test_worker_recovers_after_kill_without_replaying_request(worker_bridge, tmp_path):
    config, requests, reads, accepted, release = worker_bridge
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "KIRABRIDGE_CONFIG": str(config),
        "WORKER_FIXTURE_TOKEN": "fixture-" + "0" * 32,
        "KIROS_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
    }

    def command(*args):
        return [sys.executable, "-m", "kiros.cli", *args, "--json"]

    def cli(*args):
        result = subprocess.run(
            command(*args),
            env=env,
            cwd=workspace,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, (result.stdout, result.stderr)
        data = json.loads(result.stdout)
        assert isinstance(data, dict)
        return data

    doctor = cli("doctor")
    assert doctor["state"] == "ready"
    assert doctor["api"] == "openrouter" and doctor["model"] == MODEL
    assert "file.read" in doctor["tools"]
    assert not requests
    with subprocess.Popen(
        command("task", "run", JOB, "--step", FIRST, "--step", SECOND),
        cwd=workspace,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as worker:
        try:
            deadline = time.monotonic() + 60
            while not accepted.wait(0.05):
                if worker.poll() is not None:
                    pytest.fail(f"worker exited before dispatch: {worker.communicate()}")
                assert time.monotonic() < deadline, "worker did not dispatch"
            assert worker.poll() is None
        finally:
            if worker.poll() is None:
                worker.kill()
            worker.wait(timeout=10)
            release.set()

    assert len(requests) == 1
    first_id = requests[0]["task_id"]
    pending = cli("task", "status", JOB)
    assert pending["state"] == pending["steps"][0]["state"] == "uncertain"
    assert pending["steps"][0]["task_id"] == first_id
    assert not reads
    final = cli("task", "resume", JOB)
    assert final["state"] == "completed"
    assert len(requests) == 2
    assert reads[0] == first_id
    ids = [row["task_id"] for row in requests]
    assert ids[0] != ids[1]
    assert [step["task_id"] for step in pending["steps"]] == ids
    assert all(row["operation"] == "agent.execute" for row in requests)
    assert [row["idempotency_key"] for row in requests] == ids
    assert [step["task_id"] for step in final["steps"]] == ids
    assert [step["answer"] for step in final["steps"]] == [MARKER, "Explanation complete."]
    assert FIRST in requests[0]["arguments"]["prompt"]
    followup = requests[1]["arguments"]["prompt"]
    assert SECOND in followup and MARKER in followup
    assert Decimal(str(final["usage"]["reported_cost_usd"])) == Decimal("0.003")
    assert final["usage"]["prompt_tokens"] == 24
    assert final["usage"]["completion_tokens"] == 6
    persisted = cli("task", "status", JOB)
    assert persisted["state"] == final["state"]
    assert persisted["usage"] == final["usage"]
    log = cli("task", "log", JOB)
    assert log["id"] == JOB
    assert {event["task_id"] for event in log["events"] if event["task_id"]} == set(ids)
    assert all(event["at"] and event["state"] for event in log["events"])
    assert len(requests) == 2
