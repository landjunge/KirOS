"""Plain text catalog (German default, English) for user-facing CLI strings."""

from __future__ import annotations

LANGUAGES = ("de", "en")
_language = "de"

_CATALOG: dict[str, dict[str, str]] = {
    "de": {
        "agents.denied": " (nicht freigegeben)",
        "agents.none": "KiraBridge meldet keine Agenten.",
        "agents.unknown": "Agent {agent} ist in KiraBridge nicht freigegeben; kiros agents "
        "listet die verfügbaren.",
        "cfg.bad_value": "Konfiguration {path}: ungültiger Wert für '{key}'.",
        "cfg.parse": "Konfiguration {path} ist kein gültiges TOML.",
        "cfg.perms": "Warnung: {path} ist für Gruppe/Andere lesbar; empfohlen ist chmod 600.",
        "cfg.unknown_key": "Konfiguration {path}: unbekannter Schlüssel '{key}'.",
        "cfg.unreadable": "Konfiguration {path} ist nicht lesbar.",
        "coord.config": "KiraBridge-Konfiguration oder Zugang fehlt.",
        "coord.failed_code": "KiraBridge hat abgelehnt ({code}).",
        "coord.help.config": "Pfad zur KiraBridge-Konfiguration (Standard: installierte)",
        "coord.help.principal": "KiraBridge-Prinzipal (Standard: local)",
        "coord.kind": "Nachrichtenart muss eine von {kinds} sein.",
        "coord.unreachable": "Der KiraBridge-Dienst ist nicht erreichbar.",
        "cost.status": "Diese Sitzung: {tokens}, gemeldete Kosten {cost}",
        "err.prompt_empty": "Leerer Prompt.",
        "err.prompt_too_big": "Prompt ist zu groß (höchstens 256 KiB).",
        "footer.cost_unknown": "Kosten unbekannt",
        "footer.tokens": "Prompt {prompt} + Antwort {completion} Tokens",
        "footer.tokens_unknown": "Tokens unbekannt",
        "footer.tollgate": "TollGate: {decision}",
        "help.agent": "KiraBridge-Agent für diese Sitzung (Standard: openrouter)",
        "help.description": "Terminal-Chat mit den Agenten von KiraBridge",
        "help.lang": "Sprache der Ausgaben (de oder en)",
        "help.prompt": "Einzelner Prompt; ohne Prompt startet die Sitzung",
        "help.subcommands": "Weitere Befehle: agents, team, mcp (jeweils --help).",
        "mcp.arguments": "Die Argumente müssen ein JSON-Objekt sein.",
        "mcp.description": "MCP-Werkzeuge des lokalen KiraBridge-Dienstes nutzen",
        "mcp.help.call": "Ein Werkzeug mit JSON-Argumenten aufrufen",
        "mcp.help.tools": "Freigegebene Werkzeuge auflisten",
        "repl.agent": "Agent: {agent}",
        "repl.help": "Befehle:\n"
        "  /agent [NAME]  Agent anzeigen oder wechseln (kiros agents listet "
        "sie)\n"
        "  /cost          Tokens und gemeldete Kosten dieser Sitzung\n"
        "  /new           Gesprächskontext löschen\n"
        "  /send TEAM EMPFÄNGER TEXT  Nachricht im KiraBridge-Teamkanal\n"
        "  /inbox [TEAM]  Posteingang oder Teamprotokoll lesen\n"
        "  /help          diese Hilfe\n"
        "  /quit          beenden",
        "repl.new": "Gesprächskontext gelöscht.",
        "repl.send_usage": "Verwendung: /send TEAM EMPFÄNGER TEXT",
        "repl.unknown": "Unbekannter Befehl. /help zeigt alle Befehle.",
        "send.approval": "Der Auftrag braucht deine Freigabe: {url}",
        "send.cancelled": "Abgebrochen. Ein schon angenommener Auftrag läuft in KiraBridge "
        "weiter: {task}",
        "send.failed": "KiraBridge meldet einen Fehler ({code}).",
        "send.no_text": "Der Agent hat keinen Text geliefert.",
        "send.unconfirmed": "Ergebnis unklar: Auftrag {task} ist noch nicht fertig. Nichts "
        "wird erneut gesendet.",
        "team.description": "Nachrichten im KiraBridge-Teamkanal senden und lesen",
        "team.empty": "Keine Nachrichten.",
        "team.help.inbox": "Eigenen Posteingang (ohne Team) oder ein Teamprotokoll lesen",
        "team.help.send": "Nachricht an ein Teammitglied oder 'coordinator' senden",
    },
    "en": {
        "agents.denied": " (not permitted)",
        "agents.none": "KiraBridge reports no agents.",
        "agents.unknown": "Agent {agent} is not permitted in KiraBridge; kiros agents lists "
        "the available ones.",
        "cfg.bad_value": "Config {path}: invalid value for '{key}'.",
        "cfg.parse": "Config {path} is not valid TOML.",
        "cfg.perms": "Warning: {path} is readable by group/others; chmod 600 is recommended.",
        "cfg.unknown_key": "Config {path}: unknown key '{key}'.",
        "cfg.unreadable": "Config {path} is not readable.",
        "coord.config": "KiraBridge config or credentials are missing.",
        "coord.failed_code": "KiraBridge refused ({code}).",
        "coord.help.config": "Path to the KiraBridge config (default: the installed one)",
        "coord.help.principal": "KiraBridge principal (default: local)",
        "coord.kind": "Message kind must be one of {kinds}.",
        "coord.unreachable": "The KiraBridge service is not reachable.",
        "cost.status": "This session: {tokens}, reported cost {cost}",
        "err.prompt_empty": "Empty prompt.",
        "err.prompt_too_big": "Prompt is too large (at most 256 KiB).",
        "footer.cost_unknown": "cost unknown",
        "footer.tokens": "prompt {prompt} + answer {completion} tokens",
        "footer.tokens_unknown": "tokens unknown",
        "footer.tollgate": "TollGate: {decision}",
        "help.agent": "KiraBridge agent for this session (default: openrouter)",
        "help.description": "Terminal chat with the KiraBridge agents",
        "help.lang": "Output language (de or en)",
        "help.prompt": "Single prompt; without one the session starts",
        "help.subcommands": "More commands: agents, team, mcp (each with --help).",
        "mcp.arguments": "The arguments must be a JSON object.",
        "mcp.description": "Use the MCP tools of the local KiraBridge service",
        "mcp.help.call": "Call one tool with JSON arguments",
        "mcp.help.tools": "List the granted tools",
        "repl.agent": "Agent: {agent}",
        "repl.help": "Commands:\n"
        "  /agent [NAME]  show or switch the agent (kiros agents lists them)\n"
        "  /cost          tokens and reported cost of this session\n"
        "  /new           clear the conversation context\n"
        "  /send TEAM RECIPIENT TEXT  message in the KiraBridge team channel\n"
        "  /inbox [TEAM]  read the inbox or a team log\n"
        "  /help          this help\n"
        "  /quit          exit",
        "repl.new": "Conversation context cleared.",
        "repl.send_usage": "Usage: /send TEAM RECIPIENT TEXT",
        "repl.unknown": "Unknown command. /help lists all commands.",
        "send.approval": "The task needs your approval: {url}",
        "send.cancelled": "Cancelled. A task KiraBridge already accepted keeps running there: "
        "{task}",
        "send.failed": "KiraBridge reports an error ({code}).",
        "send.no_text": "The agent returned no text.",
        "send.unconfirmed": "Outcome unknown: task {task} has not finished. Nothing is sent again.",
        "team.description": "Send and read messages on the KiraBridge team channel",
        "team.empty": "No messages.",
        "team.help.inbox": "Read your own inbox (no team) or a team log",
        "team.help.send": "Send a message to a team member or 'coordinator'",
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
