"""Plain text catalog (German default, English) for user-facing CLI strings."""

from __future__ import annotations

LANGUAGES = ("de", "en")
_language = "de"

_CATALOG: dict[str, dict[str, str]] = {
    "de": {
        "engine.missing": "KiraBridge stellt KirOS keinen freigegebenen OpenRouter-Agenten bereit.",
        "engine.old": "Diese KiraBridge-Version nennt noch keine wählbaren Modelle; "
        "bitte aktualisieren.",
        "footer.tool_calls": "Werkzeuge: {calls}",
        "help.model": "Modell aus der geprüften KiraBridge-Liste (/model zeigt sie)",
        "help.tools": "Dateiwerkzeuge von KiraBridge einschalten (Lesen, Schreiben nach Freigabe)",
        "model.free": "kostenlos",
        "model.paid": "kostenpflichtig",
        "model.tools": "Werkzeuge",
        "model.unknown": "Modell {model} steht nicht auf der KiraBridge-Liste; /model zeigt sie.",
        "repl.model": "Modell: {model}",
        "repl.tools_off": "Werkzeuge aus.",
        "repl.tools_on": "Werkzeuge an.",
        "repl.tools_usage": "Verwendung: /tools [on|off]",
        "tools.model": "Modell {model} kann keine Werkzeuge nutzen; wähle mit /model eines "
        "mit Werkzeugen.",
        "tools.cwd": "Werkzeuge nicht in {path}: wechsle in einen Projektordner.",
        "tools.unavailable": "Der KiraBridge-Agent {agent} hat keine Dateiwerkzeuge freigegeben.",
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
        "help.description": "KirOS, die vierte CLI der KiraBridge-Familie",
        "help.lang": "Sprache der Ausgaben (de oder en)",
        "help.workdir": "Arbeitsordner der Sitzung (vorhandener Ordner)",
        "help.session_file": "Sitzungsdatei von KiraBridge (eigene Kennung dieser Sitzung)",
        "err.session_file": "Die Sitzungsdatei von KiraBridge ist nicht lesbar.",
        "repl.session": "KirOS · Sitzung {session}",
        "err.workdir": "Arbeitsordner nicht gefunden: {path}",
        "help.prompt": "Einzelner Prompt; ohne Prompt startet die Sitzung",
        "help.subcommands": "Weitere Befehle: team, mcp (jeweils --help).",
        "mcp.arguments": "Die Argumente müssen ein JSON-Objekt sein.",
        "mcp.description": "MCP-Werkzeuge des lokalen KiraBridge-Dienstes nutzen",
        "mcp.help.call": "Ein Werkzeug mit JSON-Argumenten aufrufen",
        "mcp.help.tools": "Freigegebene Werkzeuge auflisten",
        "repl.help": "Befehle:\n"
        "  /model [ID]    Modelle anzeigen oder wechseln\n"
        "  /tools [on|off]  Dateiwerkzeuge von KiraBridge\n"
        "  /cost          Tokens und gemeldete Kosten dieser Sitzung\n"
        "  /new           Gesprächskontext löschen\n"
        "  /send TEAM EMPFÄNGER TEXT  Nachricht im KiraBridge-Teamkanal\n"
        "  /inbox [TEAM]  Posteingang oder Teamprotokoll lesen\n"
        "  /help          diese Hilfe\n"
        "  /quit          beenden",
        "repl.new": "Gesprächskontext gelöscht.",
        "repl.working": "⋯ KirOS arbeitet (Strg+C bricht ab)",
        "codex.host_ended": "Der Codex-Prozess von KirOS ist beendet.",
        "codex.rpc_rejected": "Codex hat die Anfrage {method} abgelehnt ({detail}).",
        "codex.bridge_old": "Dieses KiraBridge kann das Turn-Ende noch nicht prüfen "
        "(codex_verified_answer).",
        "codex.thread_missing": "Codex hat keinen Gesprächsfaden geliefert.",
        "team.help.codex_once": "Einen Auftrag an diese KirOS-Sitzung mit Codex bearbeiten",
        "codex.team_paths": "Gib den Codex-Pfad und einen eigenen Arbeitsordner an.",
        "codex.team_request": "Teamauftrag für diese Sitzung nicht vollständig bestätigt.",
        "codex.team_busy": "Ein anderer Codex-Auftrag belegt das Auftragsbuch.",
        "codex.team_unconfirmed": "Status unklar. Prüfe den ursprünglichen Teamauftrag.",
        "codex.session_invalid": "Ungültige KirOS-Sitzungskennung.",
        "codex.task_invalid": "Ungültige Auftragskennung oder leerer Auftrag.",
        "codex.task_conflict": "Auftrag {task} gibt es schon mit anderem Text; "
        "nichts wird gesendet.",
        "codex.task_unknown": "Auftrag {task} ist nicht bekannt.",
        "codex.busy": "Codex arbeitet noch an Auftrag {task}; nichts wurde gesendet.",
        "reply.failed": "KirOS konnte den Auftrag nicht ausführen ({code}).",
        "reply.sent": "↳ Antwort an {sender} gesendet.",
        "reply.unsent": "Antwort an {sender} nicht zugestellt ({code}).",
        "repl.send_usage": "Verwendung: /send TEAM EMPFÄNGER TEXT",
        "repl.unknown": "Unbekannter Befehl. /help zeigt alle Befehle.",
        "send.approval": "Der Auftrag braucht deine Freigabe: {url}",
        "send.cancelled": "Abgebrochen. Ein schon angenommener Auftrag läuft in KiraBridge "
        "weiter: {task}",
        "send.failed": "KiraBridge meldet einen Fehler ({code}).",
        "send.rate_limit": "OpenRouter drosselt gerade (Rate-Limit). Die kostenlosen Modelle "
        "teilen sich ein Kontingent; versuche es später erneut.",
        "send.payment": "OpenRouter verlangt Guthaben für diese Anfrage.",
        "send.authentication": "OpenRouter hat den Schlüssel abgelehnt. Prüfe ihn in KiraBridge.",
        "send.partial": "Schritte davor können schon ausgeführt sein; prüfe den Arbeitsordner, "
        "bevor du neu fragst.",
        "send.no_text": "Der Agent hat keinen Text geliefert.",
        "send.unconfirmed": "Ergebnis unklar: Auftrag {task} ist noch nicht fertig. Nichts "
        "wird erneut gesendet.",
        "team.description": "Nachrichten im KiraBridge-Teamkanal senden und lesen",
        "team.empty": "Keine Nachrichten.",
        "team.help.inbox": "Eigenen Posteingang (ohne Team) oder ein Teamprotokoll lesen",
        "team.help.send": "Nachricht an ein Teammitglied oder 'coordinator' senden",
        "team.help.to_session": "Gezielt an eine aktive Sitzung senden (z. B. kiros#2)",
    },
    "en": {
        "engine.missing": "KiraBridge provides no permitted OpenRouter agent for KirOS.",
        "engine.old": "This KiraBridge version lists no selectable models yet; please update.",
        "footer.tool_calls": "tools: {calls}",
        "help.model": "Model from KiraBridge's reviewed list (/model shows it)",
        "help.tools": "Switch on KiraBridge's file tools (read; writes after approval)",
        "model.free": "free",
        "model.paid": "paid",
        "model.tools": "tools",
        "model.unknown": "Model {model} is not on the KiraBridge list; /model shows it.",
        "repl.model": "Model: {model}",
        "repl.tools_off": "Tools off.",
        "repl.tools_on": "Tools on.",
        "repl.tools_usage": "Usage: /tools [on|off]",
        "tools.model": "Model {model} cannot use tools; pick one with tools via /model.",
        "tools.cwd": "No tools in {path}: change to a project directory.",
        "tools.unavailable": "The KiraBridge agent {agent} has no file tools enabled.",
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
        "help.description": "KirOS, the fourth CLI of the KiraBridge family",
        "help.lang": "Output language (de or en)",
        "help.workdir": "Working folder of the session (an existing folder)",
        "help.session_file": "KiraBridge session file (this session's own identity)",
        "err.session_file": "The KiraBridge session file is not readable.",
        "repl.session": "KirOS · session {session}",
        "err.workdir": "Working folder not found: {path}",
        "help.prompt": "Single prompt; without one the session starts",
        "help.subcommands": "More commands: team, mcp (each with --help).",
        "mcp.arguments": "The arguments must be a JSON object.",
        "mcp.description": "Use the MCP tools of the local KiraBridge service",
        "mcp.help.call": "Call one tool with JSON arguments",
        "mcp.help.tools": "List the granted tools",
        "repl.help": "Commands:\n"
        "  /model [ID]    list or switch the model\n"
        "  /tools [on|off]  KiraBridge's file tools\n"
        "  /cost          tokens and reported cost of this session\n"
        "  /new           clear the conversation context\n"
        "  /send TEAM RECIPIENT TEXT  message in the KiraBridge team channel\n"
        "  /inbox [TEAM]  read the inbox or a team log\n"
        "  /help          this help\n"
        "  /quit          exit",
        "repl.new": "Conversation context cleared.",
        "repl.working": "⋯ KirOS is working (Ctrl+C cancels)",
        "codex.host_ended": "KirOS's Codex process has ended.",
        "codex.rpc_rejected": "Codex rejected the {method} request ({detail}).",
        "codex.bridge_old": "This KiraBridge cannot prove a turn's end yet "
        "(codex_verified_answer).",
        "codex.thread_missing": "Codex returned no thread.",
        "team.help.codex_once": "Run one request addressed to this KirOS session with Codex",
        "codex.team_paths": "Specify a Codex executable and a dedicated working directory.",
        "codex.team_request": "This Team request could not be verified in full for this session.",
        "codex.team_busy": "Another Codex request is using the task ledger.",
        "codex.team_unconfirmed": "Unconfirmed state. Check the original Team request.",
        "codex.session_invalid": "Invalid KirOS session ID.",
        "codex.task_invalid": "Invalid task id or empty task.",
        "codex.task_conflict": "Task {task} already exists with other text; nothing is sent.",
        "codex.task_unknown": "Task {task} is unknown.",
        "codex.busy": "Codex is still working on task {task}; nothing was sent.",
        "reply.failed": "KirOS could not carry out the request ({code}).",
        "reply.sent": "↳ Answer sent to {sender}.",
        "reply.unsent": "Answer to {sender} not delivered ({code}).",
        "repl.send_usage": "Usage: /send TEAM RECIPIENT TEXT",
        "repl.unknown": "Unknown command. /help lists all commands.",
        "send.approval": "The task needs your approval: {url}",
        "send.cancelled": "Cancelled. A task KiraBridge already accepted keeps running there: "
        "{task}",
        "send.failed": "KiraBridge reports an error ({code}).",
        "send.rate_limit": "OpenRouter is throttling right now (rate limit). The free models "
        "share one quota; try again later.",
        "send.payment": "OpenRouter requires credit for this request.",
        "send.authentication": "OpenRouter rejected the key. Check it in KiraBridge.",
        "send.partial": "Earlier steps may already have run; check the work folder before "
        "asking again.",
        "send.no_text": "The agent returned no text.",
        "send.unconfirmed": "Outcome unknown: task {task} has not finished. Nothing is sent again.",
        "team.description": "Send and read messages on the KiraBridge team channel",
        "team.empty": "No messages.",
        "team.help.inbox": "Read your own inbox (no team) or a team log",
        "team.help.send": "Send a message to a team member or 'coordinator'",
        "team.help.to_session": "Address one active session (for example, kiros#2)",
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
