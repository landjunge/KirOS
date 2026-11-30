"""S6 agent tools: scope, approval, env scrubbing and KiraBridge loop limits (mocked)."""

from __future__ import annotations

import io
import json
from decimal import Decimal

import httpx
import pytest
from kirabridge.kiros_api import OpenRouterAdapter

from kiros import cli, tools
from kiros.cli import main
from kiros.keys import Credential
from kiros.provider import KirosError, execute_prompt
from kiros.session import Session
from kiros.tools import Approver, ToolHost, scrubbed_env, visible

TOOL_MODEL = "particle-ai/particle-1:free"
PAID = "deepseek/deepseek-v4.1-flash"


KEY = Credential("synthetic-test-key", "test")


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setattr(cli, "resolve_credential", lambda: KEY)


def _call(name, arguments, call_id="call_1"):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


def _reply(*calls, text="done"):
    message = {"role": "assistant", "content": None if calls else text}
    if calls:
        message["tool_calls"] = list(calls)
    return {
        "id": "req",
        "model": TOOL_MODEL,
        "choices": [{"message": message, "finish_reason": "tool_calls" if calls else "stop"}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "cost": 0},
    }


class Script:
    """Mock OpenRouter: returns scripted replies and records every chat body."""

    def __init__(self, *replies, price=None):
        self.replies = list(replies)
        self.bodies = []
        self.price = price

    def __call__(self, request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": PAID, "pricing": self.price}]})
        self.bodies.append(json.loads(request.content))
        return httpx.Response(200, json=self.replies.pop(0))

    def adapter(self, **kwargs):
        def client_factory(**kw):
            return httpx.AsyncClient(transport=httpx.MockTransport(self), **kw)

        return OpenRouterAdapter(client_factory=client_factory, **kwargs)


def _host(root, approve=lambda _s: False, shown=None):
    return ToolHost(root, approve=approve, show=(shown.append if shown is not None else None))


async def _run(script, host, model=TOOL_MODEL, **kw):
    return await execute_prompt(
        "do it",
        model=model,
        allow_paid=kw.pop("allow_paid", False),
        remaining_budget=kw.pop("remaining_budget", Decimal("0")),
        credential=KEY,
        adapter_factory=script.adapter,
        tool_host=host,
        **kw,
    )


def _tool_result(body, index=-1):
    return json.loads(body["messages"][index]["content"])


# tools off / on


async def test_tools_off_sends_no_tools(key):
    script = Script(_reply())
    await execute_prompt(
        "hi",
        model=TOOL_MODEL,
        allow_paid=False,
        remaining_budget=Decimal("0"),
        credential=KEY,
        adapter_factory=script.adapter,
    )
    assert "tools" not in script.bodies[0]


async def test_read_only_tools_run_without_approval_and_are_shown(key, tmp_path):
    (tmp_path / "a.txt").write_text("hello\nworld\n")
    shown, asked = [], []
    host = _host(tmp_path, approve=lambda s: asked.append(s) or False, shown=shown)
    script = Script(
        _reply(_call("list_directory", {})),
        _reply(_call("read_file", {"path": "a.txt"})),
        _reply(_call("search_text", {"query": "wor"})),
        _reply(text="ok"),
    )
    result = await _run(script, host)
    assert result.text == "ok"
    names = {d["function"]["name"] for d in script.bodies[0]["tools"]}
    assert names == set(tools.TOOLS) and len(names) <= 16
    assert script.bodies[0]["parallel_tool_calls"] is False
    assert _tool_result(script.bodies[1])["entries"] == [
        {"name": "a.txt", "type": "file", "size": 12}
    ]
    assert _tool_result(script.bodies[2])["text"] == "hello\nworld\n"
    assert _tool_result(script.bodies[3])["matches"] == [
        {"path": "a.txt", "line": 2, "text": "world"}
    ]
    assert asked == []
    assert shown == ["» list_directory .", "» read_file a.txt", "» search_text wor"]
    assert [c["status"] for c in host.calls] == ["ok", "ok", "ok"]


async def test_tools_need_a_tool_capable_model(key, tmp_path):
    script = Script(_reply())
    with pytest.raises(KirosError) as exc:
        await _run(script, _host(tmp_path), model="nvidia/nemotron-3-ultra-550b-a55b:free")
    assert exc.value.key == "err.tools_model"
    assert script.bodies == []


async def test_tool_fallbacks_are_tool_models_only(key, tmp_path):
    script = Script(_reply())
    await _run(script, _host(tmp_path))
    assert script.bodies[0]["models"] == [TOOL_MODEL, "baidu/ernie-5.5-flash-preview:free"]


# rejection of unapproved / overflowing tools


async def test_unapproved_tool_call_is_rejected_and_nothing_runs(key, tmp_path):
    host = _host(tmp_path, approve=lambda _s: True)
    script = Script(_reply(_call("delete_everything", {"path": "."})))
    with pytest.raises(KirosError):
        await _run(script, host)
    assert host.calls == []


async def test_overflowing_tool_catalog_is_rejected_before_any_request(key, tmp_path):
    class Big(ToolHost):
        @property
        def names(self):
            return [f"t{i}" for i in range(17)]

        async def list_tools(self):
            schema = {"type": "object", "properties": {}}
            return [
                type("T", (), {"name": n, "description": "", "inputSchema": schema})
                for n in self.names
            ]

    script = Script(_reply())
    with pytest.raises(KirosError) as exc:
        await _run(script, Big(tmp_path, approve=lambda _s: True))
    assert exc.value.kw.get("code") == "agent_tools_denied"
    assert script.bodies == []


# scope


@pytest.mark.parametrize("path", ["../outside.txt", "/etc/passwd", "link/secret.txt", "esc"])
async def test_path_escape_is_rejected(tmp_path, path):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "outside.txt").write_text("outside")
    (root / "link").symlink_to(tmp_path)
    (root / "esc").symlink_to(tmp_path / "outside.txt")
    host = _host(root, approve=lambda _s: True)
    for name, args in [
        ("read_file", {"path": path}),
        ("list_directory", {"path": path}),
        ("write_file", {"path": path, "content": "x"}),
    ]:
        result = (await host.call(name, args)).structuredContent
        assert result == {"ok": False, "error": "path is outside the working directory"}
    assert (tmp_path / "outside.txt").read_text() == "outside"


async def test_search_does_not_follow_symlinks_out_of_root(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "secret.txt").write_text("needle outside")
    (root / "link.txt").symlink_to(tmp_path / "secret.txt")
    (root / "dir").symlink_to(tmp_path)
    (root / "in.txt").write_text("needle inside")
    result = (await _host(root).call("search_text", {"query": "needle"})).structuredContent
    assert result["matches"] == [{"path": "in.txt", "line": 1, "text": "needle inside"}]


# approval


async def test_denied_write_edit_and_command_execute_nothing(tmp_path):
    (tmp_path / "keep.txt").write_text("original\n")
    asked = []
    host = _host(tmp_path, approve=lambda s: asked.append(s) or False)
    calls = [
        ("write_file", {"path": "new.txt", "content": "x"}),
        ("write_file", {"path": "keep.txt", "content": "changed"}),
        ("edit_file", {"path": "keep.txt", "old_text": "original", "new_text": "edited"}),
        ("run_command", {"command": "touch ran.txt"}),
    ]
    for name, args in calls:
        result = (await host.call(name, args)).structuredContent
        assert result == {"ok": False, "denied": True, "error": "denied by user"}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["keep.txt"]
    assert (tmp_path / "keep.txt").read_text() == "original\n"
    assert len(asked) == 4
    assert [c["status"] for c in host.calls] == ["denied"] * 4


async def test_denied_write_through_the_loop_gives_model_a_denial(key, tmp_path):
    host = _host(tmp_path)
    script = Script(_reply(_call("write_file", {"path": "a.txt", "content": "x"})), _reply())
    result = await _run(script, host)
    assert result.success
    assert _tool_result(script.bodies[1])["denied"] is True
    assert not (tmp_path / "a.txt").exists()


async def test_approval_shows_path_diff_and_full_command(tmp_path):
    (tmp_path / "f.txt").write_text("one\ntwo\n")
    asked = []
    host = _host(tmp_path, approve=lambda s: asked.append(s) or True)
    await host.call("edit_file", {"path": "f.txt", "old_text": "two", "new_text": "2\nthree"})
    await host.call("write_file", {"path": "sub/n.txt", "content": "fresh\n"})
    await host.call("run_command", {"command": "echo hi && echo there"})
    assert (tmp_path / "f.txt").read_text() == "one\n2\nthree\n"
    assert (tmp_path / "sub" / "n.txt").read_text() == "fresh\n"
    assert asked[0].startswith("Datei f.txt ändern (+2 −1 Zeilen")
    assert "-two" in asked[0] and "+2" in asked[0] and "+three" in asked[0]
    assert asked[1].startswith("Neue Datei sub/n.txt anlegen") and "+fresh" in asked[1]
    assert asked[2].endswith("\necho hi && echo there")


def test_terminal_display_escapes_control_and_bidi_characters():
    assert visible("rm -rf /\x1b[2K\rls") == "rm -rf /\\u001b[2K\\u000dls"
    assert visible("a‮b​c") == "a\\u202eb\\u200bc"
    assert visible("x\n\ty") == "x\n\ty"


def test_interactive_approval_reads_one_answer(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("j\nn\n\n"))
    approver = Approver(interactive=True)
    assert approver("run\x1b[2K") is True
    assert approver("run") is False
    assert approver("run") is False
    err = capsys.readouterr().err
    assert "run\\u001b[2K" in err and "Ausführen? [j/N]" in err


def test_piped_stdin_denies_without_reading_and_auto_approve_allows(monkeypatch):
    stdin = io.StringIO("y\n")
    monkeypatch.setattr("sys.stdin", stdin)
    assert Approver(interactive=False)("write") is False
    assert stdin.tell() == 0
    assert Approver(interactive=False, auto_approve=True)("write") is True


def test_cli_piped_stdin_denies_writes_unless_auto_approve(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    seen = {}

    async def fake_send(session, _text, host=None):
        seen["host"] = host
        seen["result"] = await host.call("write_file", {"path": "w.txt", "content": "x"})
        return True

    monkeypatch.setattr(cli, "_send", fake_send)
    assert main(["--tools", "--model", TOOL_MODEL, "--no-history", "write"]) == 0
    assert seen["result"].structuredContent["denied"] is True
    assert not (tmp_path / "w.txt").exists()
    assert "--auto-approve" in capsys.readouterr().err

    assert main(["--tools", "--auto-approve", "--model", TOOL_MODEL, "--no-history", "w"]) == 0
    assert (tmp_path / "w.txt").read_text() == "x"


NO_TOOL_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"


def test_cli_tools_off_by_default_and_model_gate(monkeypatch, capsys):
    seen = {}

    async def fake_send(session, _text, host=None):
        seen["host"], seen["model"] = host, session.model
        return True

    monkeypatch.setattr(cli, "_send", fake_send)
    assert main(["--no-history", "hi"]) == 0
    assert seen["host"] is None
    # The default model can use tools: nothing to switch.
    assert main(["--tools", "--no-history", "hi"]) == 0
    assert seen["host"] is not None and seen["model"] == TOOL_MODEL
    assert "verwende" not in capsys.readouterr().err
    # A model named on this call is never swapped.
    assert main(["--tools", "--model", NO_TOOL_MODEL, "--no-history", "hi"]) == 2
    assert "Werkzeugfähig" in capsys.readouterr().err


def test_repl_tools_on_switches_a_free_model_without_tools(monkeypatch, capsys):
    hosts = []

    async def fake_send(session, _text, host=None):
        hosts.append((host, session.model))
        return True

    monkeypatch.setattr(cli, "_send", fake_send)
    lines = iter(["/tools on", "a", f"/model {NO_TOOL_MODEL}", "/tools off", "b", "/quit"])
    monkeypatch.setattr("builtins.input", lambda _p="": next(lines))
    assert main(["--no-history", "--model", NO_TOOL_MODEL]) == 0
    assert hosts[0][0] is not None and hosts[0][1] == TOOL_MODEL
    assert hosts[1][0] is None and hosts[1][1] == TOOL_MODEL
    out = capsys.readouterr()
    assert f"verwende {TOOL_MODEL}" in out.err
    # While tools are on, an explicit /model without tools is refused, not swapped.
    assert "Werkzeugfähig" in out.err
    assert "Werkzeuge an" in out.out and "Werkzeuge aus" in out.out


def test_tools_model_keeps_tool_models_and_paid_models():
    from kirabridge.kiros_api import OPENROUTER_PAID_MODELS, OPENROUTER_TOOL_MODELS

    from kiros.provider import DEFAULT_MODEL, tools_model

    assert DEFAULT_MODEL in OPENROUTER_TOOL_MODELS
    assert tools_model(NO_TOOL_MODEL) == DEFAULT_MODEL
    assert tools_model("baidu/ernie-5.5-flash-preview:free") == "baidu/ernie-5.5-flash-preview:free"
    for paid in OPENROUTER_PAID_MODELS:
        assert tools_model(paid) == paid
    with pytest.raises(KirosError) as exc:
        tools_model("vendor/unlisted")
    assert exc.value.key == "err.tools_model"


# command environment and limits


async def test_command_env_is_scrubbed(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-synthetic-value-1")
    monkeypatch.setenv("FOURALLPASS_BROKER_TOKEN", "synthetic-broker-2")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "synthetic-aws-3")
    monkeypatch.setenv("LC_SESSION_TOKEN", "synthetic-lc-4")
    host = _host(tmp_path, approve=lambda _s: True)
    result = (await host.call("run_command", {"command": "env"})).structuredContent
    assert result["ok"] and "PATH=" in result["output"]
    for value in ("synthetic-value-1", "synthetic-broker-2", "synthetic-aws-3", "synthetic-lc-4"):
        assert value not in result["output"]
    assert set(scrubbed_env({"OPENROUTER_API_KEY": "x", "HOME": "/h", "LC_ALL": "C"})) == {
        "HOME",
        "LC_ALL",
    }


async def test_command_timeout_and_output_are_bounded(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "COMMAND_TIMEOUT", 0.5)
    host = _host(tmp_path, approve=lambda _s: True)
    slow = (await host.call("run_command", {"command": "sleep 5"})).structuredContent
    assert slow["timed_out"] is True and slow["ok"] is False
    big = (await host.call("run_command", {"command": "yes | head -c 100000"})).structuredContent
    assert big["truncated"] is True and len(big["output"].encode()) <= tools.TEXT_LIMIT


async def test_large_file_result_fits_adapter_limit(key, tmp_path):
    (tmp_path / "big.txt").write_text("\x01" * 200_000)
    script = Script(_reply(_call("read_file", {"path": "big.txt"})), _reply())
    await _run(script, _host(tmp_path))
    content = script.bodies[1]["messages"][-1]["content"]
    assert len(content.encode()) <= 32768 and json.loads(content)["truncated"] is True


async def test_tool_call_budget_is_enforced(key, tmp_path):
    host = _host(tmp_path)
    many = [_call("list_directory", {}, f"c{i}") for i in range(17)]
    script = Script(_reply(*many))
    with pytest.raises(KirosError) as exc:
        await _run(script, host)
    assert exc.value.kw.get("code") == "provider_tool_call_budget"
    assert host.calls == []


async def test_turn_budget_is_enforced(key, tmp_path):
    host = _host(tmp_path)
    script = Script(*[_reply(_call("list_directory", {}, f"c{i}")) for i in range(8)])
    with pytest.raises(KirosError) as exc:
        await _run(script, host)
    assert exc.value.kw.get("code") == "provider_tool_turn_budget"
    assert len(host.calls) == 7 and len(script.bodies) == 8


async def test_paid_tool_turns_count_against_session_ceiling(key, tmp_path):
    price = {"prompt": "0.00000004", "completion": "0.00000019"}
    script = Script(_reply(_call("list_directory", {})), _reply(), price=price)
    result = await _run(
        script, _host(tmp_path), model=PAID, allow_paid=True, remaining_budget=Decimal("0.01")
    )
    assert len(script.bodies) == 2
    one_turn = Decimal(1024) * Decimal(price["completion"])
    assert result.reserved_cost_usd > 2 * one_turn
    session = Session(model=PAID, max_cost=Decimal("0.01"), allow_paid=True)
    session.record("p", result)
    assert session.remaining_budget == Decimal("0.01") - result.reserved_cost_usd

    tight = Script(_reply(_call("list_directory", {})), _reply(), price=price)
    with pytest.raises(KirosError) as exc:
        await _run(
            tight,
            _host(tmp_path),
            model=PAID,
            allow_paid=True,
            remaining_budget=one_turn * Decimal("1.5"),
        )
    assert exc.value.kw.get("code") == "provider_paid_budget"
    assert len(tight.bodies) == 1


# history


def test_tool_calls_are_recorded_redacted_in_history(key, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        cli,
        "execute_prompt",
        _scripted_execute(
            Script(_reply(_call("run_command", {"command": "echo sk-abcdefghijklmnop"})), _reply())
        ),
    )
    session = Session(model=TOOL_MODEL, tools=True, approver=lambda _s: False, credential=KEY)
    from kiros.history import History

    session.journal = History()
    assert cli._run_request(session, "go") is True
    record = json.loads(session.journal.path.read_text())
    assert record["tool_calls"] == [
        {"tool": "run_command", "target": "echo [REDACTED]", "status": "denied"}
    ]


def _scripted_execute(script):
    async def run(prompt, **kw):
        return await execute_prompt(prompt, adapter_factory=script.adapter, **kw)

    return run


async def test_read_file_start_line_and_bounded_long_line(tmp_path):
    (tmp_path / "l.txt").write_text("a\nb\nc\n")
    (tmp_path / "long.txt").write_text("x" * 50_000)
    host = _host(tmp_path)
    assert (await host.call("read_file", {"path": "l.txt", "start_line": 2})).structuredContent[
        "text"
    ] == "b\nc\n"
    long = (await host.call("read_file", {"path": "long.txt"})).structuredContent
    assert long["truncated"] is True and len(long["text"]) <= tools.TEXT_LIMIT
    bad = (await host.call("read_file", {"path": "l.txt", "start_line": 0})).structuredContent
    assert bad["ok"] is False
