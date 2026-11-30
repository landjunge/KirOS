"""K1 worker role: stdin prompt, JSON line protocol, task-granted tools, completion hook."""

from __future__ import annotations

import io
import json
import sys
from datetime import datetime, timezone
from functools import partial

import httpx
import pytest
from kirabridge.kiros_api import OpenRouterAdapter

from kiros import worker
from kiros.keys import Credential
from kiros.provider import execute_prompt

TOOL_MODEL = "particle-ai/particle-1:free"
BOARD = "kirosboard1"


def reply(text="WORKER_OK", calls=()):
    message = {"role": "assistant", "content": None if calls else text}
    if calls:
        message["tool_calls"] = [
            {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
            for i, (n, a) in enumerate(calls)
        ]
    return {
        "id": "req",
        "model": TOOL_MODEL,
        "choices": [{"message": message, "finish_reason": "tool_calls" if calls else "stop"}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "cost": 0},
    }


class Provider:
    """Mock OpenRouter behind the real KiraBridge adapter."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.bodies = []

    def __call__(self, request):
        self.bodies.append(json.loads(request.content))
        return httpx.Response(200, json=self.replies.pop(0))

    def adapter(self, **kwargs):
        def client_factory(**kw):
            return httpx.AsyncClient(transport=httpx.MockTransport(self), **kw)

        return OpenRouterAdapter(client_factory=client_factory, **kwargs)


@pytest.fixture
def provider(monkeypatch):
    def install(*replies):
        mock = Provider(*replies)
        monkeypatch.setattr(
            worker, "execute_prompt", partial(execute_prompt, adapter_factory=mock.adapter)
        )
        return mock

    monkeypatch.setattr(worker, "resolve_credential", lambda: Credential("synthetic-key", "test"))
    return install


def run_worker(monkeypatch, capsys, argv, prompt="Do the task"):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(prompt.encode())))
    code = worker.run(argv)
    captured = capsys.readouterr()
    lines = [json.loads(line) for line in captured.out.splitlines()]
    return code, lines, captured.err


def workspace(tmp_path):
    from kirabridge.whiteboard_read import append_whiteboard

    root = tmp_path / "threaddesk"
    (root / "threads").mkdir(parents=True)
    (root / "whiteboard").mkdir()
    now = datetime.now(timezone.utc).isoformat()
    thread = {"id": BOARD, "title": "KirOS test", "status": "active", "created_at": now}
    (root / "threads" / f"{BOARD}.json").write_text(json.dumps({**thread, "updated_at": now}))
    order = append_whiteboard(
        str(root),
        BOARD,
        actor="test",
        actor_type="human",
        entry_type="task",
        content="[TASK] summarize",
        external_key="order-1",
    )["id"]
    return root, order


def test_worker_prints_one_started_and_one_result_line(provider, monkeypatch, capsys, tmp_path):
    mock = provider(reply())
    monkeypatch.chdir(tmp_path)
    code, lines, _ = run_worker(monkeypatch, capsys, ["--json"])
    assert code == 0
    assert [line["type"] for line in lines] == ["started", "result"]
    assert all(line["kiros_worker"] == "1" for line in lines)
    result = lines[1]
    assert result["success"] is True and result["text"] == "WORKER_OK"
    assert result["reported_cost_usd"] == "0" and result["prompt_tokens"] == 5
    assert mock.bodies[0]["messages"][-1]["content"] == "Do the task"
    assert "tools" not in mock.bodies[0]
    assert not (tmp_path / "state").exists()  # no worker history


def test_worker_without_key_reports_failure_before_any_request(monkeypatch, capsys):
    from kiros.provider import KirosError

    def missing():
        raise KirosError("key.unavailable")

    monkeypatch.setattr(worker, "resolve_credential", missing)
    code, lines, err = run_worker(monkeypatch, capsys, [])
    assert code == 2 and lines[-1]["success"] is False and lines[-1]["error"] == "key.unavailable"
    assert err


def test_tools_without_grant_read_but_never_write(provider, monkeypatch, capsys, tmp_path):
    (tmp_path / "notes.txt").write_text("hello")
    mock = provider(
        reply(
            calls=[
                ("read_file", {"path": "notes.txt"}),
                ("write_file", {"path": "x", "content": "y"}),
            ]
        ),
        reply("read only"),
    )
    monkeypatch.chdir(tmp_path)
    code, lines, _ = run_worker(monkeypatch, capsys, ["--tools", "--model", TOOL_MODEL])
    assert code == 0 and lines[-1]["text"] == "read only"
    results = [json.loads(m["content"]) for m in mock.bodies[1]["messages"] if m["role"] == "tool"]
    assert results[0]["ok"] is True and results[1].get("denied") is True
    assert not (tmp_path / "x").exists()


def test_granted_tools_may_write_inside_the_cwd(provider, monkeypatch, capsys, tmp_path):
    provider(reply(calls=[("write_file", {"path": "out.txt", "content": "done"})]), reply("wrote"))
    monkeypatch.chdir(tmp_path)
    argv = ["--tools", "--auto-approve", "--model", TOOL_MODEL]
    code, lines, _ = run_worker(monkeypatch, capsys, argv)
    assert code == 0 and (tmp_path / "out.txt").read_text() == "done"


def test_tools_run_a_free_model_without_tools_on_the_default(provider, monkeypatch, capsys):
    mock = provider(reply("switched"))
    argv = ["--tools", "--model", "nvidia/nemotron-3-ultra-550b-a55b:free"]
    code, lines, _ = run_worker(monkeypatch, capsys, argv)
    assert code == 0 and lines[-1]["text"] == "switched"
    assert mock.bodies[0]["models"][0] == TOOL_MODEL and lines[-1]["model"] == TOOL_MODEL


def test_result_is_recorded_and_read_back_on_the_board(provider, monkeypatch, capsys, tmp_path):
    from kirabridge.whiteboard_read import read_whiteboard

    provider(reply("Line one\nline two"))
    root, order = workspace(tmp_path)
    argv = [
        "--board",
        BOARD,
        "--order-entry",
        order,
        "--task-id",
        "k1-task",
        "--workspace",
        str(root),
    ]
    code, lines, _ = run_worker(monkeypatch, capsys, argv)
    assert code == 0
    completion = lines[-1]["completion"]
    assert completion["storage_confirmed"] is True
    stored = read_whiteboard(str(root), BOARD, completion["entry_id"])["entry"]
    assert stored["entry_type"] == "result" and stored["actor"] == "KirOS worker"
    assert "task_id: k1-task" in stored["content"] and "status: completed" in stored["content"]
    assert "summary: Line one line two" in stored["content"]


def test_a_secret_in_the_result_is_refused_by_the_kirabridge_hook(
    provider, monkeypatch, capsys, tmp_path
):
    provider(reply("done, api_key=sk-or-v1-0123456789abcdef"))
    root, order = workspace(tmp_path)
    before = sorted((root / "whiteboard" / BOARD).glob("*.json"))
    argv = ["--board", BOARD, "--order-entry", order, "--workspace", str(root)]
    code, lines, _ = run_worker(monkeypatch, capsys, argv)
    assert code == 2 and lines[-1]["completion_error"] == "worker.completion_rejected"
    assert sorted((root / "whiteboard" / BOARD).glob("*.json")) == before


def test_board_and_order_entry_go_together(monkeypatch, capsys):
    code, lines, err = run_worker(monkeypatch, capsys, ["--board", BOARD])
    assert code == 2 and lines == [] and "--order-entry" in err
