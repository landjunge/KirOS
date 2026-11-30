from __future__ import annotations

import http.client
import json
import os
import pickle
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from kirabridge.kiros_api import OpenRouterAdapter

from kiros import cli, keys
from kiros.keys import Credential, KeyDenied, KeyUnavailable

SENTINEL = "sk-or-v1-SENTINEL0123456789abcdef"
TOKEN = "synthetic-pairing-token"


class Broker:
    """Local mock of the 4AllPass loopback broker on 127.0.0.1."""

    def __init__(self):
        self.reply = (200, {"status": "denied", "reason": "handoff_unavailable"})
        self.requests: list[dict] = []
        self.release = threading.Event()
        broker = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return None

            def _send(self, status, payload):
                body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                broker.requests.append({"method": "GET", "path": self.path})
                self._send(200, {"status": "ok"})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                broker.requests.append(
                    {
                        "method": "POST",
                        "path": self.path,
                        "headers": dict(self.headers),
                        "body": json.loads(self.rfile.read(length)),
                    }
                )
                if broker.reply == "hang":
                    broker.release.wait(5)
                    return
                self._send(*broker.reply)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def broker(monkeypatch):
    mock = Broker()
    monkeypatch.setenv("FOURALLPASS_BROKER_TOKEN", TOKEN)
    monkeypatch.setenv("FOURALLPASS_BROKER_URL", mock.url)
    yield mock
    mock.close()


@pytest.fixture
def keychain_key(monkeypatch):
    calls = []

    def read():
        calls.append(True)
        return "synthetic-keychain-key"

    monkeypatch.setattr("kiros.keys.keychain_credential", read)
    return calls


def _no_connection(*_args, **_kwargs):
    raise AssertionError("broker must not be contacted")


def test_approved_grant_returns_in_memory_credential(broker, keychain_key):
    broker.reply = (200, {"status": "approved", "access_token": SENTINEL, "expires_in": 3600})
    credential = keys.resolve_credential()
    assert credential() == SENTINEL and credential.source == "4allpass"
    assert keychain_key == []
    (request,) = broker.requests
    assert request["path"] == "/v1/access/request"
    assert request["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert "Origin" not in request["headers"]
    assert request["body"] == {
        "application": "kiros",
        "provider": "openrouter",
        "credential": "personal",
        "scope": ["credential.use"],
        "ttl": 3600,
        "handoff": "raw_secret",
    }


@pytest.mark.parametrize("reason", ["denied_by_user", "scope_not_permitted", "surprise"])
def test_denial_stops_before_any_other_source(broker, keychain_key, reason):
    broker.reply = (200, {"status": "denied", "reason": reason})
    with pytest.raises(KeyDenied) as exc:
        keys.resolve_credential()
    assert keychain_key == []
    expected = reason if reason != "surprise" else "denied"
    assert f"({expected})" in str(exc.value) and "surprise" not in str(exc.value)


@pytest.mark.parametrize("reason", sorted(keys.UNAVAILABLE_REASONS))
def test_unavailable_broker_falls_through_to_keychain(broker, keychain_key, reason):
    broker.reply = (200, {"status": "denied", "reason": reason})
    assert keys.resolve_credential().source == "keychain"


def test_client_timeout_counts_as_unavailable(broker):
    broker.reply = "hang"
    assert keys.request_from_broker(TOKEN, "127.0.0.1", broker.port, timeout=0.3) is None


def test_broker_not_running_falls_through(monkeypatch, keychain_key):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    monkeypatch.setenv("FOURALLPASS_BROKER_TOKEN", TOKEN)
    monkeypatch.setenv("FOURALLPASS_BROKER_URL", f"http://127.0.0.1:{port}")
    assert keys.resolve_credential().source == "keychain"


def test_relay_disabled_404_falls_through(broker, keychain_key):
    broker.reply = (404, {"status": "denied", "reason": "malformed_request"})
    assert keys.resolve_credential().source == "keychain"


@pytest.mark.parametrize(
    "reply",
    [
        (200, b"{" + b" " * (keys.MAX_RESPONSE_BYTES + 10) + b"}"),
        (200, b"not json"),
        (200, {"status": "approved", "access_token": SENTINEL + "\n", "expires_in": 60}),
        (200, {"status": "approved", "access_token": SENTINEL}),
        (200, {"status": "maybe"}),
        (401, {"status": "denied", "reason": "malformed_request"}),
    ],
)
def test_bad_or_oversized_reply_stops_without_secret_text(broker, keychain_key, reply):
    broker.reply = reply
    with pytest.raises(KeyDenied) as exc:
        keys.resolve_credential()
    assert keychain_key == []
    assert SENTINEL not in str(exc.value) and TOKEN not in str(exc.value)


@pytest.mark.parametrize(
    "url",
    [
        "http://192.0.2.10:8788",
        "http://localhost:8788",
        "http://127.0.0.1.example.com:8788",
        "https://127.0.0.1:8788",
        "http://user@127.0.0.1:8788",
        "http://127.0.0.1:8788/elsewhere",
        "http://[::1",
        "http://127.0.0.1:99999",
    ],
)
def test_non_loopback_broker_url_is_refused_without_contact(monkeypatch, keychain_key, url):
    monkeypatch.setattr(http.client, "HTTPConnection", _no_connection)
    monkeypatch.setenv("FOURALLPASS_BROKER_TOKEN", TOKEN)
    monkeypatch.setenv("FOURALLPASS_BROKER_URL", url)
    with pytest.raises(KeyDenied):
        keys.resolve_credential()
    assert keychain_key == []


def test_loopback_literals_are_accepted():
    assert keys.broker_endpoint(None) == ("127.0.0.1", 8788)
    assert keys.broker_endpoint("http://[::1]:8787/") == ("::1", 8787)


def test_invalid_token_is_refused_without_echo(monkeypatch):
    monkeypatch.setattr(http.client, "HTTPConnection", _no_connection)
    monkeypatch.setenv("FOURALLPASS_BROKER_TOKEN", "bad\r\ninjected-token-value")
    with pytest.raises(KeyDenied) as exc:
        keys.resolve_credential()
    assert "injected-token-value" not in str(exc.value)


def test_chain_order_without_broker_token(monkeypatch):
    monkeypatch.setattr(http.client, "HTTPConnection", _no_connection)
    monkeypatch.setattr("kiros.keys.opencode_credential", lambda: "synthetic-opencode-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-env-key")
    monkeypatch.setenv("KIROS_ALLOW_ENV_KEY", "1")
    assert keys.resolve_credential().source == "opencode"
    monkeypatch.setattr("kiros.keys.keychain_credential", lambda: "synthetic-keychain-key")
    assert keys.resolve_credential().source == "keychain"


def test_environment_key_only_when_enabled(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-env-key")
    with pytest.raises(KeyUnavailable, match="agent_auth"):
        keys.resolve_credential()
    monkeypatch.setenv("KIROS_ALLOW_ENV_KEY", "1")
    credential = keys.resolve_credential()
    assert credential.source == "environment" and credential() == "synthetic-env-key"


def test_credential_never_renders_or_pickles_its_value():
    credential = Credential(SENTINEL, "4allpass")
    assert SENTINEL not in repr(credential) + str(credential) + f"{credential}"
    with pytest.raises(TypeError):
        pickle.dumps(credential)


def test_status_reports_availability_only_and_never_requests_access(broker, monkeypatch):
    monkeypatch.setattr("kiros.keys.keychain_status", lambda: True)
    monkeypatch.setattr("kiros.keys.opencode_credential", lambda: SENTINEL)
    lines = keys.key_status()
    assert lines == [
        "4AllPass: bereit (Freigabe wird beim Start angefragt)",
        "Keychain: vorhanden",
        "OpenCode auth.json: vorhanden",
        "OPENROUTER_API_KEY: deaktiviert (KIROS_ALLOW_ENV_KEY=1 für CI)",
        "Verwendet: 4AllPass nach Freigabe, sonst Keychain",
    ]
    assert broker.requests == [{"method": "GET", "path": "/health"}]
    assert SENTINEL not in "\n".join(lines) and TOKEN not in "\n".join(lines)


def test_status_without_any_source(monkeypatch):
    monkeypatch.setattr(http.client, "HTTPConnection", _no_connection)
    lines = keys.key_status()
    assert lines[0] == "4AllPass: kein Token (FOURALLPASS_BROKER_TOKEN fehlt)"
    assert lines[-1] == "Verwendet: keine Quelle; Prompts enden mit agent_auth"


def test_missing_key_everywhere_exits_2_with_agent_auth(capsys):
    assert cli.main(["hello"]) == 2
    err = capsys.readouterr().err
    assert "agent_auth" in err and "kiros key status" in err


def test_cli_denial_stops_before_adapter_call(broker, keychain_key, monkeypatch, capsys):
    broker.reply = (200, {"status": "denied", "reason": "denied_by_user"})
    calls = []

    async def fake_execute(*args, **kwargs):
        calls.append(True)

    monkeypatch.setattr(cli, "execute_prompt", fake_execute)
    assert cli.main(["hello"]) == 2
    assert calls == [] and keychain_key == []
    assert "verweigert (denied_by_user)" in capsys.readouterr().err


def test_sentinel_key_reaches_only_the_authorization_header(broker, monkeypatch, capsys):
    broker.reply = (200, {"status": "approved", "access_token": SENTINEL, "expires_in": 60})
    seen = {}

    def handler(request):
        seen["authorization"] = request.headers["authorization"]
        return httpx.Response(
            200,
            json={
                "id": "synthetic",
                "model": cli.DEFAULT_MODEL,
                "choices": [
                    {"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0},
            },
        )

    def client_factory(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs)

    real_execute = cli.execute_prompt
    sessions = []
    real_send = cli._send

    async def send(session, text, _host=None):
        sessions.append(session)
        return await real_send(session, text)

    async def execute(*args, **kwargs):
        kwargs["adapter_factory"] = lambda: OpenRouterAdapter(client_factory=client_factory)
        return await real_execute(*args, **kwargs)

    monkeypatch.setattr(cli, "execute_prompt", execute)
    monkeypatch.setattr(cli, "_send", send)
    assert cli.main(["hello"]) == 0
    captured = capsys.readouterr()
    assert seen["authorization"] == f"Bearer {SENTINEL}"
    assert SENTINEL not in captured.out + captured.err
    (session,) = sessions
    assert SENTINEL not in repr(session) and SENTINEL not in repr(session.history)
    assert all(SENTINEL not in value for value in os.environ.values())
    journals = list(Path(os.environ["XDG_STATE_HOME"]).rglob("*.jsonl"))
    assert journals and all(SENTINEL not in path.read_text() for path in journals)


def test_status_and_messages_follow_the_language(monkeypatch):
    from kiros.i18n import set_language

    set_language("en")
    monkeypatch.setattr(http.client, "HTTPConnection", _no_connection)
    assert keys.key_status()[-1] == "Uses: no source; prompts end with agent_auth"
    with pytest.raises(KeyUnavailable) as exc:
        keys.resolve_credential()
    assert str(exc.value).startswith("No OpenRouter key available (agent_auth)")
