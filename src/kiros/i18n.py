"""Plain text catalog (German default, English) for user-facing CLI strings."""

from __future__ import annotations

LANGUAGES = ("de", "en")
_language = "de"

_CATALOG: dict[str, dict[str, str]] = {
    "de": {
        "help.description": "KiraBridge-OpenRouter-CLI",
        "help.model": "Gepinnte Modell-ID",
        "help.max_cost": "Kostenobergrenze pro Prozess in USD (Standard: 0)",
        "help.allow_paid": "Das gelistete bezahlte Modell erlauben",
        "help.lang": "Sprache der Ausgaben (de oder en)",
        "help.prompt": "Prompt; ohne Angabe startet eine interaktive Sitzung",
        "cost.arg": "--max-cost muss ein Dezimalbetrag in USD sein",
        "cost.range": "--max-cost muss zwischen 0 und 1000000 USD liegen",
        "models.free": "Kostenlos:",
        "models.paid": "Bezahlt (nur mit --allow-paid und --max-cost):",
        "key.denied": (
            "4AllPass hat den Schlüsselzugriff verweigert ({reason}). "
            "Sitzung beendet, keine Anfrage gesendet."
        ),
        "key.token_rejected": (
            "4AllPass hat das Pairing-Token oder die Anfrage abgelehnt. "
            "Sitzung beendet, keine Anfrage gesendet."
        ),
        "key.broker_invalid": (
            "4AllPass-Broker hat ungültig geantwortet. Sitzung beendet, keine Anfrage gesendet."
        ),
        "key.url_rejected": (
            "FOURALLPASS_BROKER_URL ist abgelehnt: nur http://127.0.0.1 oder http://[::1] "
            "mit Port. Sitzung beendet, keine Anfrage gesendet."
        ),
        "key.token_invalid": (
            "FOURALLPASS_BROKER_TOKEN ist ungültig. Sitzung beendet, keine Anfrage gesendet."
        ),
        "key.unavailable": (
            "Kein OpenRouter-Schlüssel verfügbar (agent_auth). Quellen: 4AllPass-Broker, "
            "Keychain KiraBridge.OpenRouter, OpenCode auth.json; Stand: kiros key status."
        ),
        "key.failed": "OpenRouter-Schlüssel konnte nicht bezogen werden (agent_auth).",
        "key.status_failed": "OpenRouter-Schlüssel: Status nicht verfügbar",
        "key.st.no_token": "kein Token (FOURALLPASS_BROKER_TOKEN fehlt)",
        "key.st.url_rejected": "Adresse abgelehnt (nur 127.0.0.1 oder ::1)",
        "key.st.ready": "bereit (Freigabe wird beim Start angefragt)",
        "key.st.unreachable": "nicht erreichbar",
        "key.st.present": "vorhanden",
        "key.st.absent": "nicht vorhanden",
        "key.st.env_disabled": "deaktiviert (KIROS_ALLOW_ENV_KEY=1 für CI)",
        "key.st.uses": "Verwendet: {source}",
        "key.st.uses_fallback": "Verwendet: 4AllPass nach Freigabe, sonst {source}",
        "key.st.none": "Verwendet: keine Quelle; Prompts enden mit agent_auth",
        "cost.status": (
            "Gemeldete Kosten: {actual} · Budgetobergrenze: ${ceiling} USD · "
            "verbleibend: ${remaining} USD"
        ),
        "cost.unknown": "unbekannt",
        "footer.tokens": "Prompt {prompt} + Antwort {completion} Tokens",
        "footer.tokens_unknown": "Tokens unbekannt",
        "footer.cost_unknown": "Kosten unbekannt",
        "footer.remaining": "Budget übrig ${remaining} USD",
        "send.incomplete": "Antwort ist unvollständig.",
        "send.unconfirmed": "Anfrage fehlgeschlagen; Ergebnis nicht bestätigt.",
        "send.cancelled": "Anfrage abgebrochen.",
        "repl.new": "Gesprächskontext gelöscht; Sitzungsbudget bleibt bestehen.",
        "repl.model": "Modell: {model}",
        "repl.unknown": "Unbekannter Befehl. /help zeigt alle Befehle.",
        "repl.help": (
            "Befehle:\n"
            "  /model [ID]  Modell anzeigen oder wechseln\n"
            "  /cost        Kosten und verbleibendes Budget\n"
            "  /new         Gesprächskontext löschen (Budget bleibt)\n"
            "  /send TEAM EMPFÄNGER TEXT  Nachricht im KiraBridge-Teamkanal\n"
            "  /inbox [TEAM]  Posteingang oder Teamprotokoll lesen\n"
            "  /help        diese Hilfe\n"
            "  /quit        beenden"
        ),
        "err.allow_paid_cost": "--allow-paid erfordert ein positives --max-cost.",
        "err.model_unlisted": "Modell ist nicht in der freigegebenen KirOS-Modellliste.",
        "err.paid_needs_flag": "Bezahlte Modelle erfordern --allow-paid.",
        "err.paid_needs_cost": "Bezahlte Modelle erfordern ein positives --max-cost.",
        "err.budget_exhausted": (
            "Sitzungsbudget aufgebraucht; die Anfrage wurde nicht gesendet. "
            "Neuer Prozess mit höherem --max-cost oder ein kostenloses Modell wählen."
        ),
        "err.prompt_empty": "Prompt darf nicht leer sein.",
        "err.prompt_too_big": "Prompt überschreitet das Größenlimit von 256 KiB.",
        "err.unconfirmed": "Provider-Antwort konnte nicht bestätigt werden.",
        "err.no_text": "Provider hat keine Textantwort geliefert.",
        "err.failed_code": "Anfrage fehlgeschlagen ({code}).",
        "err.failed": "Anfrage fehlgeschlagen; Ergebnis nicht bestätigt.",
        "err.rate_limit_free": (
            "Anfrage fehlgeschlagen (rate_limit, HTTP {status}): Das kostenlose Modell ist "
            "gerade ausgelastet. Hinweis: kurz warten und erneut senden oder mit --model "
            "bzw. /model ein anderes Modell wählen."
        ),
        "err.rate_limit": (
            "Anfrage fehlgeschlagen (rate_limit, HTTP {status}): Zu viele Anfragen. "
            "Hinweis: kurz warten und erneut versuchen."
        ),
        "err.authentication": (
            "Anfrage fehlgeschlagen (authentication, HTTP {status}): Der Schlüssel wurde "
            "abgelehnt. Hinweis: mit `kiros key status` prüfen, ob ein Schlüssel verfügbar ist."
        ),
        "err.payment": (
            "Anfrage fehlgeschlagen (payment, HTTP {status}): Guthaben oder Zahlung "
            "abgelehnt. Hinweis: OpenRouter-Guthaben prüfen oder ein kostenloses Modell wählen."
        ),
        "cfg.parse": "Konfiguration {path} ist kein gültiges TOML.",
        "cfg.unreadable": "Konfiguration {path} ist nicht lesbar.",
        "cfg.unknown_key": "Konfiguration {path}: unbekannter Schlüssel '{key}'.",
        "cfg.bad_value": "Konfiguration {path}: ungültiger Wert für '{key}'.",
        "cfg.perms": ("Warnung: {path} ist für Gruppe/Andere lesbar; empfohlen ist chmod 600."),
        "help.subcommands": ("Weitere Befehle: models, key status, team, mcp (jeweils --help)."),
        "coord.help.principal": "KiraBridge-Prinzipal (Standard: local)",
        "coord.help.config": "Pfad zur KiraBridge-Konfiguration (Standard: installierte)",
        "coord.kind": "Nachrichtenart muss eine von {kinds} sein.",
        "coord.config": "KiraBridge-Konfiguration oder Zugang fehlt.",
        "coord.unreachable": "Der KiraBridge-Dienst ist nicht erreichbar.",
        "coord.failed_code": "KiraBridge hat abgelehnt ({code}).",
        "team.description": "Nachrichten im KiraBridge-Teamkanal senden und lesen",
        "team.help.send": "Nachricht an ein Teammitglied oder 'coordinator' senden",
        "team.help.inbox": "Eigenen Posteingang (ohne Team) oder ein Teamprotokoll lesen",
        "team.empty": "Keine Nachrichten.",
        "mcp.description": "MCP-Werkzeuge des lokalen KiraBridge-Dienstes nutzen",
        "mcp.help.tools": "Freigegebene Werkzeuge auflisten",
        "mcp.help.call": "Ein Werkzeug mit JSON-Argumenten aufrufen",
        "mcp.arguments": "Die Argumente müssen ein JSON-Objekt sein.",
        "repl.send_usage": "Verwendung: /send TEAM EMPFÄNGER TEXT",
    },
    "en": {
        "help.description": "KiraBridge OpenRouter CLI",
        "help.model": "Pinned model ID",
        "help.max_cost": "Per-process cost ceiling in USD (default: 0)",
        "help.allow_paid": "Allow the listed paid model",
        "help.lang": "Output language (de or en)",
        "help.prompt": "Prompt; omit for an interactive session",
        "cost.arg": "--max-cost must be a decimal USD amount",
        "cost.range": "--max-cost must be between 0 and 1000000 USD",
        "models.free": "Free:",
        "models.paid": "Paid (only with --allow-paid and --max-cost):",
        "key.denied": "4AllPass refused key access ({reason}). Session ended, no request sent.",
        "key.token_rejected": (
            "4AllPass rejected the pairing token or the request. Session ended, no request sent."
        ),
        "key.broker_invalid": (
            "The 4AllPass broker sent an invalid reply. Session ended, no request sent."
        ),
        "key.url_rejected": (
            "FOURALLPASS_BROKER_URL is refused: only http://127.0.0.1 or http://[::1] "
            "with a port. Session ended, no request sent."
        ),
        "key.token_invalid": (
            "FOURALLPASS_BROKER_TOKEN is invalid. Session ended, no request sent."
        ),
        "key.unavailable": (
            "No OpenRouter key available (agent_auth). Sources: 4AllPass broker, "
            "Keychain KiraBridge.OpenRouter, OpenCode auth.json; see kiros key status."
        ),
        "key.failed": "The OpenRouter key could not be obtained (agent_auth).",
        "key.status_failed": "OpenRouter key: status not available",
        "key.st.no_token": "no token (FOURALLPASS_BROKER_TOKEN not set)",
        "key.st.url_rejected": "address refused (only 127.0.0.1 or ::1)",
        "key.st.ready": "ready (approval is requested at start)",
        "key.st.unreachable": "not reachable",
        "key.st.present": "available",
        "key.st.absent": "not available",
        "key.st.env_disabled": "disabled (KIROS_ALLOW_ENV_KEY=1 for CI)",
        "key.st.uses": "Uses: {source}",
        "key.st.uses_fallback": "Uses: 4AllPass after approval, otherwise {source}",
        "key.st.none": "Uses: no source; prompts end with agent_auth",
        "cost.status": (
            "Reported cost: {actual} · budget ceiling: ${ceiling} USD · remaining: ${remaining} USD"
        ),
        "cost.unknown": "unknown",
        "footer.tokens": "prompt {prompt} + answer {completion} tokens",
        "footer.tokens_unknown": "tokens unknown",
        "footer.cost_unknown": "cost unknown",
        "footer.remaining": "budget left ${remaining} USD",
        "send.incomplete": "The answer is incomplete.",
        "send.unconfirmed": "Request failed; result not confirmed.",
        "send.cancelled": "Request cancelled.",
        "repl.new": "Conversation context cleared; the session budget is kept.",
        "repl.model": "Model: {model}",
        "repl.unknown": "Unknown command. /help lists all commands.",
        "repl.help": (
            "Commands:\n"
            "  /model [ID]  show or switch the model\n"
            "  /cost        cost and remaining budget\n"
            "  /new         clear conversation context (budget is kept)\n"
            "  /send TEAM RECIPIENT TEXT  message on the KiraBridge team channel\n"
            "  /inbox [TEAM]  read your inbox or a team log\n"
            "  /help        this help\n"
            "  /quit        exit"
        ),
        "err.allow_paid_cost": "--allow-paid requires a positive --max-cost.",
        "err.model_unlisted": "Model is not in the approved KirOS model list.",
        "err.paid_needs_flag": "Paid models require --allow-paid.",
        "err.paid_needs_cost": "Paid models require a positive --max-cost.",
        "err.budget_exhausted": (
            "Session budget used up; the request was not sent. "
            "Start a new process with a higher --max-cost or pick a free model."
        ),
        "err.prompt_empty": "The prompt must not be empty.",
        "err.prompt_too_big": "The prompt exceeds the 256 KiB size limit.",
        "err.unconfirmed": "The provider response could not be confirmed.",
        "err.no_text": "The provider returned no text answer.",
        "err.failed_code": "Request failed ({code}).",
        "err.failed": "Request failed; result not confirmed.",
        "err.rate_limit_free": (
            "Request failed (rate_limit, HTTP {status}): the free model is busy right now. "
            "Hint: wait a moment and resend, or pick another model with --model or /model."
        ),
        "err.rate_limit": (
            "Request failed (rate_limit, HTTP {status}): too many requests. "
            "Hint: wait a moment and try again."
        ),
        "err.authentication": (
            "Request failed (authentication, HTTP {status}): the key was rejected. "
            "Hint: run `kiros key status` to check that a key is available."
        ),
        "err.payment": (
            "Request failed (payment, HTTP {status}): credit or payment rejected. "
            "Hint: check your OpenRouter credit or pick a free model."
        ),
        "cfg.parse": "Config {path} is not valid TOML.",
        "cfg.unreadable": "Config {path} is not readable.",
        "cfg.unknown_key": "Config {path}: unknown key '{key}'.",
        "cfg.bad_value": "Config {path}: invalid value for '{key}'.",
        "cfg.perms": "Warning: {path} is readable by group/others; chmod 600 is recommended.",
        "help.subcommands": ("More commands: models, key status, team, mcp (each with --help)."),
        "coord.help.principal": "KiraBridge principal (default: local)",
        "coord.help.config": "Path to the KiraBridge config (default: the installed one)",
        "coord.kind": "Message kind must be one of {kinds}.",
        "coord.config": "KiraBridge config or credentials are missing.",
        "coord.unreachable": "The KiraBridge service is not reachable.",
        "coord.failed_code": "KiraBridge refused ({code}).",
        "team.description": "Send and read messages on the KiraBridge team channel",
        "team.help.send": "Send a message to a team member or 'coordinator'",
        "team.help.inbox": "Read your own inbox (no team) or a team log",
        "team.empty": "No messages.",
        "mcp.description": "Use the MCP tools of the local KiraBridge service",
        "mcp.help.tools": "List the granted tools",
        "mcp.help.call": "Call one tool with JSON arguments",
        "mcp.arguments": "The arguments must be a JSON object.",
        "repl.send_usage": "Usage: /send TEAM RECIPIENT TEXT",
    },
}


def set_language(lang: str) -> None:
    global _language
    if lang in _CATALOG:
        _language = lang


def get_language() -> str:
    return _language


def t(key: str, /, **kw: object) -> str:
    text = _CATALOG[_language].get(key) or _CATALOG["de"].get(key) or key
    return text.format(**kw) if kw else text
