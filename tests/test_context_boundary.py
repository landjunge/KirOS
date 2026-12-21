from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from kiros import cli, coordinator
from kiros.errors import KirosError
from kiros.session import Session


@pytest.mark.parametrize("problem", [KirosError("coord.unreachable"), KeyboardInterrupt()])
def test_uncertain_route_never_starts_turn(monkeypatch, problem):
    send = AsyncMock()
    monkeypatch.setattr(cli, "_send", send)
    monkeypatch.setattr(coordinator, "addressed", AsyncMock(side_effect=problem))
    cli._receive_turn(Session(), "local", SimpleNamespace(options={}))
    send.assert_not_awaited()


def test_remote_turns_keep_only_usage_in_local_session(monkeypatch):
    chat = Session(history=[("user", "private")])
    runtime = SimpleNamespace(options={})
    messages = [dict(id=str(n), body="same", sender="a", team_id=str(n)) for n in range(2)]
    monkeypatch.setattr(coordinator, "addressed", AsyncMock(side_effect=messages))
    monkeypatch.setattr(coordinator, "answer", AsyncMock(return_value={}))

    async def send(session, text, runtime, outcome, **options):
        assert session.prompt_for(text) == "same"
        session.record(text, "answer", dict(prompt_tokens=5, completion_tokens=1))
        outcome["text"] = "answer"

    monkeypatch.setattr(cli, "_send", send)
    for _ in range(2):
        cli._receive_turn(chat, "same", runtime)
        assert chat.history == [("user", "private")]
    assert chat.prompt_tokens == 10
