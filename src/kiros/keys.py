"""OpenRouter key sourcing (SPEC section 4, S5); protocol in docs/BROKER.md.

Order: 4AllPass loopback broker -> Keychain ``KiraBridge.OpenRouter`` -> OpenCode
``auth.json`` -> ``OPENROUTER_API_KEY`` (only with ``KIROS_ALLOW_ENV_KEY=1``, for CI).
Key values stay in this process's memory: never printed, logged, persisted, passed
as argv or written to ``os.environ``.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import os
import time
from collections.abc import Mapping
from urllib.parse import urlsplit

from kirabridge.kiros_api import keychain_credential, keychain_status, opencode_credential

from kiros.provider import KirosError

BROKER_TOKEN_ENV = "FOURALLPASS_BROKER_TOKEN"
BROKER_URL_ENV = "FOURALLPASS_BROKER_URL"
ALLOW_ENV_KEY_ENV = "KIROS_ALLOW_ENV_KEY"
ENV_KEY = "OPENROUTER_API_KEY"
DEFAULT_BROKER_URL = "http://127.0.0.1:8788"
ACCESS_PATH = "/v1/access/request"
CONNECT_TIMEOUT_S = 2.0
# The broker waits 60 s for the human decision (4AllPass backend/app/broker.py).
APPROVAL_TIMEOUT_S = 70.0
STATUS_TIMEOUT_S = 1.0
MAX_RESPONSE_BYTES = 65_536
MAX_KEY_CHARS = 4096
GRANT_TTL_S = 3600
# Denial reasons that mean "no handoff possible now", not a human or policy "no".
UNAVAILABLE_REASONS = frozenset({"handoff_unavailable", "vault_locked", "broker_timeout"})
KNOWN_DENIAL_REASONS = frozenset(
    {
        "malformed_request",
        "application_not_allowed",
        "scope_not_permitted",
        "denied_by_user",
        "expired",
    }
)


class KeyDenied(KirosError):
    """The broker refused; the session stops before any provider request."""


class KeyUnavailable(KirosError):
    """No source produced a key."""


class Credential:
    """In-memory key holder handed to the adapter as a zero-argument callable."""

    __slots__ = ("_value", "source")

    def __init__(self, value: str, source: str) -> None:
        self._value = value
        self.source = source

    def __call__(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return f"Credential(source={self.source!r})"

    __str__ = __repr__

    def __reduce__(self):
        raise TypeError("Credential is not serializable")


def _valid_key(value: object) -> str | None:
    if (
        isinstance(value, str)
        and 0 < len(value) <= MAX_KEY_CHARS
        and value.isprintable()
        and not any(char.isspace() for char in value)
    ):
        return value
    return None


def broker_endpoint(url: str | None) -> tuple[str, int]:
    """Parse the broker URL; only plain http on 127.0.0.1 or ::1 is accepted."""
    parts = address = None
    try:
        parts = urlsplit(url or DEFAULT_BROKER_URL)
        port = parts.port or 80
        address = ipaddress.ip_address(parts.hostname or "")
    except ValueError:
        pass
    if (
        parts is None
        or address not in (ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("::1"))
        or parts.scheme != "http"
        or parts.username is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        raise KeyDenied(
            "FOURALLPASS_BROKER_URL ist abgelehnt: nur http://127.0.0.1 oder http://[::1] "
            "mit Port. Sitzung beendet, keine Anfrage gesendet."
        )
    return str(address), port


def _protocol_error() -> KeyDenied:
    return KeyDenied(
        "4AllPass-Broker hat ungültig geantwortet. Sitzung beendet, keine Anfrage gesendet."
    )


def request_from_broker(
    token: str, host: str, port: int, *, timeout: float = APPROVAL_TIMEOUT_S
) -> Credential | None:
    """Ask the broker once. ``None`` means unavailable; refusal raises ``KeyDenied``."""
    body = json.dumps(
        {
            "application": "kiros",
            "provider": "openrouter",
            "credential": "personal",
            "scope": ["credential.use"],
            "ttl": GRANT_TTL_S,
            "handoff": "raw_secret",
        }
    ).encode()
    deadline = time.monotonic() + timeout
    conn = http.client.HTTPConnection(host, port, timeout=CONNECT_TIMEOUT_S)
    try:
        try:
            conn.connect()
        except OSError:
            return None  # not running
        sock = conn.sock  # keep a handle: http.client drops conn.sock after headers
        try:
            sock.settimeout(max(0.01, deadline - time.monotonic()))
            conn.request(
                "POST",
                ACCESS_PATH,
                body=body,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
            )
            response = conn.getresponse()
            raw = bytearray()
            while not response.isclosed() and len(raw) <= MAX_RESPONSE_BYTES:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                sock.settimeout(remaining)
                chunk = response.read1(MAX_RESPONSE_BYTES + 1 - len(raw))
                if not chunk:
                    break
                raw.extend(chunk)
        except TimeoutError:
            return None  # no decision in time: same as broker_timeout
        except (OSError, ValueError, http.client.HTTPException):
            raise _protocol_error() from None
    finally:
        conn.close()
    if response.status == 404:
        return None  # broker relay disabled in this 4AllPass profile
    if len(raw) > MAX_RESPONSE_BYTES:
        raise _protocol_error()
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if response.status in (401, 403):
        raise KeyDenied(
            "4AllPass hat das Pairing-Token oder die Anfrage abgelehnt. "
            "Sitzung beendet, keine Anfrage gesendet."
        )
    if not isinstance(data, dict):
        raise _protocol_error()
    if data.get("status") == "approved" and response.status == 200:
        key = _valid_key(data.get("access_token"))
        if key is None or type(data.get("expires_in")) not in (int, float):
            raise _protocol_error()
        return Credential(key, "4allpass")
    if data.get("status") == "denied":
        reason = data.get("reason")
        if reason in UNAVAILABLE_REASONS:
            return None
        label = reason if reason in KNOWN_DENIAL_REASONS else "denied"
        raise KeyDenied(
            f"4AllPass hat den Schlüsselzugriff verweigert ({label}). "
            "Sitzung beendet, keine Anfrage gesendet."
        )
    raise _protocol_error()


def _keychain() -> str | None:
    try:
        return _valid_key(keychain_credential())
    except Exception:
        return None


def _opencode() -> str | None:
    try:
        return _valid_key(opencode_credential())
    except Exception:
        return None


def _environment(environ: Mapping[str, str]) -> str | None:
    if environ.get(ALLOW_ENV_KEY_ENV) != "1":
        return None
    return _valid_key(environ.get(ENV_KEY))


def resolve_credential(environ: Mapping[str, str] | None = None) -> Credential:
    """Walk the source chain once; broker refusal stops before any other source."""
    env = os.environ if environ is None else environ
    token = env.get(BROKER_TOKEN_ENV, "").strip()
    if token:
        if _valid_key(token) is None:
            raise KeyDenied(
                f"{BROKER_TOKEN_ENV} ist ungültig. Sitzung beendet, keine Anfrage gesendet."
            )
        host, port = broker_endpoint(env.get(BROKER_URL_ENV))
        credential = request_from_broker(token, host, port)
        if credential is not None:
            return credential
    for source, read in (("keychain", _keychain), ("opencode", _opencode)):
        value = read()
        if value:
            return Credential(value, source)
    value = _environment(env)
    if value:
        return Credential(value, "environment")
    raise KeyUnavailable(
        "Kein OpenRouter-Schlüssel verfügbar (agent_auth). Quellen: 4AllPass-Broker, "
        "Keychain KiraBridge.OpenRouter, OpenCode auth.json; Stand: kiros key status."
    )


def _broker_reachable(host: str, port: int) -> bool:
    """Side-effect-free probe: GET /health, no token, no access request."""
    conn = http.client.HTTPConnection(host, port, timeout=STATUS_TIMEOUT_S)
    try:
        conn.request("GET", "/health")
        response = conn.getresponse()
        response.read(1024)
        return response.status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def _present(check) -> bool:
    try:
        return bool(check())
    except Exception:
        return False


def key_status(environ: Mapping[str, str] | None = None) -> list[str]:
    """Availability per source plus the source a session would use; never values."""
    env = os.environ if environ is None else environ
    rows: list[tuple[str, str, bool]] = []
    if not env.get(BROKER_TOKEN_ENV, "").strip():
        rows.append(("4AllPass", f"kein Token ({BROKER_TOKEN_ENV} fehlt)", False))
    else:
        try:
            host, port = broker_endpoint(env.get(BROKER_URL_ENV))
        except KeyDenied:
            rows.append(("4AllPass", "Adresse abgelehnt (nur 127.0.0.1 oder ::1)", False))
        else:
            if _broker_reachable(host, port):
                rows.append(("4AllPass", "bereit (Freigabe wird beim Start angefragt)", True))
            else:
                rows.append(("4AllPass", "nicht erreichbar", False))
    keychain = _present(keychain_status)
    rows.append(("Keychain", "vorhanden" if keychain else "nicht vorhanden", keychain))
    opencode = _present(lambda: opencode_credential() is not None)
    rows.append(("OpenCode auth.json", "vorhanden" if opencode else "nicht vorhanden", opencode))
    if env.get(ALLOW_ENV_KEY_ENV) != "1":
        rows.append((ENV_KEY, f"deaktiviert ({ALLOW_ENV_KEY_ENV}=1 für CI)", False))
    else:
        present = _valid_key(env.get(ENV_KEY)) is not None
        rows.append((ENV_KEY, "vorhanden" if present else "nicht vorhanden", present))
    lines = [f"{name}: {state}" for name, state, _ in rows]
    usable = [name for name, _, ok in rows if ok]
    if not usable:
        lines.append("Verwendet: keine Quelle; Prompts enden mit agent_auth")
    elif usable[0] == "4AllPass" and len(usable) > 1:
        lines.append(f"Verwendet: 4AllPass nach Freigabe, sonst {usable[1]}")
    else:
        lines.append(f"Verwendet: {usable[0]}")
    return lines
