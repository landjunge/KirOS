from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kiros import host_session


@pytest.fixture
def channel(monkeypatch, tmp_path):
    session = host_session.HostSession(
        session_id="test#1",
        cli="test",
        team_id="a",
        member_id="b",
        pid=123,
        master_fd=75,
        generation="g",
        command=[],
    )
    write = Mock()
    monkeypatch.setattr(host_session, "os", SimpleNamespace(write=write))
    monkeypatch.setattr(host_session, "_registry_lock", nullcontext)
    monkeypatch.setattr(host_session, "read_registry", lambda: [{"state": "running"}])
    monkeypatch.setattr(host_session, "_same_process", lambda row, owner: owner is session)

    def send(text):
        return host_session._serve_request(
            session, {"action": "write", "text": text}, tmp_path / "unused"
        )

    return write, send


@pytest.mark.parametrize("cut", range(1, 21))
def test_exact_utf8_suffix(channel, cut):
    write, send = channel
    text = "Ä🌍" * 4 + "\r"
    data = text.encode()
    write.side_effect = [cut, len(data) - cut]
    assert send(text) == {"id": "test#1", "written": len(text)}
    assert [bytes(c.args[1]) for c in write.call_args_list] == [data, data[cut:]]


@pytest.mark.parametrize("cut", range(1, 21))
@pytest.mark.parametrize("failure", [BlockingIOError(), 0, OSError("interrupted")])
def test_unconfirmed_stops_without_return(channel, cut, failure):
    write, send = channel
    write.side_effect = [cut, failure]
    assert send("Ä🌍" * 4) == {
        "id": "test#1",
        "error": "host.input_uncertain",
        "confirmed_bytes": cut,
    }
    assert send("\r")["error"] == "host.input_uncertain"
    assert write.call_count == 2


def test_replaced_generation_blocks_before_write(channel, monkeypatch):
    write, send = channel
    monkeypatch.setattr(host_session, "_same_process", lambda row, owner: False)
    assert send("abc")["error"] == "host.session_conflict"
    write.assert_not_called()
