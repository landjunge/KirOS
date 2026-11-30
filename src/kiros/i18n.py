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
        "help.no_history": "Sitzungsverlauf nicht speichern",
        "help.lang": "Sprache der Ausgaben (de oder en)",
        "help.prompt": "Prompt; ohne Angabe startet eine interaktive Sitzung",
        "help.tools": "Agenten-Werkzeuge (Dateien, Befehle) im aktuellen Verzeichnis einschalten",
        "help.auto_approve": (
            "Jede Dateiänderung und jeden Befehl ohne Rückfrage freigeben "
            "(nötig bei umgeleiteter Eingabe)"
        ),
        "tool.call": "» {name} {target}",
        "tool.ok": "ausgeführt",
        "tool.denied": "abgelehnt",
        "tool.error": "Fehler",
        "tool.confirm": "Ausführen? [j/N] ",
        "tool.auto_approved": "(automatisch freigegeben: --auto-approve)",
        "tool.ask_create": "Neue Datei {path} anlegen ({size} Bytes, +{added} Zeilen):",
        "tool.ask_write": "Datei {path} ändern (+{added} −{removed} Zeilen, danach {size} Bytes):",
        "tool.ask_command": "Befehl in {cwd} ausführen:\n{command}",
        "repl.tools_on": (
            "Werkzeuge an (Wurzel: {root}). Lesen läuft direkt; Schreiben und Befehle "
            "brauchen je eine Freigabe."
        ),
        "repl.tools_off": "Werkzeuge aus.",
        "tools.switched": "Werkzeuge brauchen ein werkzeugfähiges Modell: verwende {model}.",
        "repl.tools_usage": "Verwendung: /tools on|off",
        "models.tools": " (Werkzeuge)",
        "err.tools_model": (
            "Das Modell darf keine Werkzeuge nutzen. Werkzeugfähig: {models}. "
            "Mit --model bzw. /model wechseln oder Werkzeuge ausschalten."
        ),
        "err.tools_noninteractive": (
            "Hinweis: Eingabe ist umgeleitet; Schreiben und Befehle werden ohne "
            "--auto-approve abgelehnt."
        ),
        "cost.arg": "--max-cost muss ein Dezimalbetrag in USD sein",
        "cost.range": "--max-cost muss zwischen 0 und 1000000 USD liegen",
        "models.free": "Kostenlos:",
        "models.paid": "Bezahlt (nur mit --allow-paid und --max-cost):",
        "sync.source": "Abgleich mit dem öffentlichen OpenRouter-Katalog ({url}), ohne Schlüssel:",
        "sync.ok": "ok: {model}",
        "sync.missing": "FEHLT: {model} steht nicht mehr im Katalog",
        "sync.no_price": "PREIS UNKLAR: {model} hat keinen lesbaren Preis",
        "sync.not_free": (
            "NICHT MEHR KOSTENLOS: {model} kostet {prompt} / {completion} USD je 1 Mio. "
            "Token (Eingabe/Ausgabe)"
        ),
        "sync.over_ceiling": (
            "ÜBER DER PREISGRENZE: {model} kostet {prompt} / {completion} USD je 1 Mio. "
            "Token, freigegeben sind {max_prompt} / {max_completion}; bezahlte Anfragen "
            "scheitern, bis die Grenze mit deiner Freigabe angepasst ist"
        ),
        "sync.tools_lost": "WERKZEUGE WEG: {model} bietet keine Werkzeuge mehr an",
        "sync.tools_new": "Hinweis: {model} bietet jetzt Werkzeuge an, ist aber ohne gepinnt",
        "sync.candidates": "Kostenlose werkzeugfähige Modelle, die nicht gepinnt sind:",
        "sync.context": " (Kontext {tokens} Token)",
        "sync.adopt": (
            "Übernommen wird nichts. Die Liste ist in KiraBridge gepinnt "
            "(openrouter_models.py); eine Änderung braucht deine ausdrückliche Freigabe."
        ),
        "sync.unreachable": "Der OpenRouter-Katalog ist nicht erreichbar.",
        "sync.invalid": "Der OpenRouter-Katalog hat ein unerwartetes Format.",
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
            "  /tools on|off  Werkzeuge ein- oder ausschalten\n"
            "  /send TEAM EMPFÄNGER TEXT  Nachricht im KiraBridge-Teamkanal\n"
            "  /inbox [TEAM]  Posteingang oder Teamprotokoll lesen\n"
            "  /acp AGENT PROMPT  einen Zug an einen ACP-Agenten (qwen, claude, codex)\n"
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
        "hist.failed": "Warnung: Sitzungsverlauf konnte nicht geschrieben werden.",
        "help.subcommands": (
            "Weitere Befehle: models, models sync, key status, worker, team, mcp, acp "
            "(jeweils --help)."
        ),
        "worker.description": (
            "Einen KiraBridge-Auftrag nicht interaktiv ausführen (Prompt über stdin, JSON-"
            "Zeilen auf stdout)"
        ),
        "worker.help.json": "JSON-Zeilenprotokoll ausgeben (immer aktiv; für KiraBridge)",
        "worker.help.board": "ThreadDesk-Brett für den Abschlusseintrag",
        "worker.help.order_entry": "Exakte Auftrags-Eintrags-ID auf dem Brett",
        "worker.help.task_id": "Auftrags-ID im Abschlusseintrag",
        "worker.help.workspace": (
            "ThreadDesk-Arbeitsbereich (Standard: aus der KiraBridge-Konfiguration)"
        ),
        "worker.help.actor": "Name im Abschlusseintrag",
        "worker.board_pair": "--board und --order-entry nur zusammen angeben.",
        "worker.prompt_encoding": "Der Prompt auf stdin ist kein UTF-8.",
        "worker.no_workspace": "Kein ThreadDesk-Arbeitsbereich konfiguriert (--workspace).",
        "worker.unconfirmed": "Der Abschlusseintrag konnte nicht zurückgelesen werden.",
        "worker.completion_rejected": (
            "KiraBridge hat den Abschlusseintrag abgewiesen (IDs, Steuerzeichen oder ein "
            "mögliches Geheimnis im Ergebnis)."
        ),
        "worker.completion_failed": "Der Abschlusseintrag ist fehlgeschlagen.",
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
        "acp.description": "Einen externen ACP-Agenten (qwen, claude, codex) steuern",
        "acp.help.agent": "qwen, claude, codex oder der absolute Pfad eines ACP-Servers",
        "acp.help.prompt": "Prompt für einen Zug; ohne Angabe eine Zeile je Zug, /quit beendet",
        "acp.help.auto_approve": (
            "Jede Werkzeug-Anfrage des Agenten einmalig ohne Rückfrage freigeben "
            "(nötig bei umgeleiteter Eingabe)"
        ),
        "acp.ask": "ACP-Agent {agent} möchte ein Werkzeug nutzen: {title}",
        "acp.ask_kind": "Art: {kind}",
        "acp.ask_path": "Pfad: {path}",
        "acp.ask_more": "… und {count} weitere Pfade",
        "acp.ask_input": "Eingabe:",
        "acp.ask_clipped": "… {count} weitere Zeichen nicht angezeigt",
        "acp.allowed": "freigegeben",
        "acp.unknown": "Unbekannter ACP-Agent. Bekannt: {agents} (oder ein absoluter Pfad).",
        "acp.not_found": "ACP-Agent {agent} ist nicht installiert oder nicht ausführbar.",
        "acp.start_failed": "Der ACP-Agent konnte nicht gestartet werden.",
        "acp.protocol": "Der Agent spricht nicht ACP Version 1.",
        "acp.mode_missing": (
            "{agent} bietet den fragenden Modus {mode} nicht an; KirOS startet ihn nicht "
            "ohne Nachfrage vor Änderungen."
        ),
        "acp.closed": "Die ACP-Sitzung ist beendet.",
        "acp.max_turns": "Höchstens {limit} Züge je ACP-Sitzung.",
        "acp.unconfirmed": "Der Agent hat den Zug nicht bestätigt; Ausgang unbekannt.",
        "acp.stopped": "Zug beendet mit {reason}.",
        "acp.failed_code": (
            "ACP-Sitzung abgebrochen ({code}); Ausgang unbekannt, nichts wird wiederholt."
        ),
        "acp.failed": "ACP-Sitzung abgebrochen; Ausgang unbekannt, nichts wird wiederholt.",
        "repl.send_usage": "Verwendung: /send TEAM EMPFÄNGER TEXT",
        "repl.acp_usage": "Verwendung: /acp AGENT PROMPT",
    },
    "en": {
        "help.description": "KiraBridge OpenRouter CLI",
        "help.model": "Pinned model ID",
        "help.max_cost": "Per-process cost ceiling in USD (default: 0)",
        "help.allow_paid": "Allow the listed paid model",
        "help.no_history": "Do not save the session history",
        "help.lang": "Output language (de or en)",
        "help.prompt": "Prompt; omit for an interactive session",
        "help.tools": "Enable agent tools (files, commands) in the current directory",
        "help.auto_approve": (
            "Approve every file change and command without asking (needed with piped input)"
        ),
        "tool.call": "» {name} {target}",
        "tool.ok": "done",
        "tool.denied": "denied",
        "tool.error": "error",
        "tool.confirm": "Run it? [y/N] ",
        "tool.auto_approved": "(approved automatically: --auto-approve)",
        "tool.ask_create": "Create new file {path} ({size} bytes, +{added} lines):",
        "tool.ask_write": "Change file {path} (+{added} −{removed} lines, then {size} bytes):",
        "tool.ask_command": "Run command in {cwd}:\n{command}",
        "repl.tools_on": (
            "Tools on (root: {root}). Reads run directly; each write and command needs approval."
        ),
        "repl.tools_off": "Tools off.",
        "tools.switched": "Tools need a tool-capable model: using {model}.",
        "repl.tools_usage": "Usage: /tools on|off",
        "models.tools": " (tools)",
        "err.tools_model": (
            "This model may not use tools. Tool-capable: {models}. "
            "Switch with --model or /model, or turn tools off."
        ),
        "err.tools_noninteractive": (
            "Note: input is piped; writes and commands are denied without --auto-approve."
        ),
        "cost.arg": "--max-cost must be a decimal USD amount",
        "cost.range": "--max-cost must be between 0 and 1000000 USD",
        "models.free": "Free:",
        "models.paid": "Paid (only with --allow-paid and --max-cost):",
        "sync.source": "Checked against the public OpenRouter catalog ({url}), without a key:",
        "sync.ok": "ok: {model}",
        "sync.missing": "MISSING: {model} is no longer in the catalog",
        "sync.no_price": "PRICE UNCLEAR: {model} has no readable price",
        "sync.not_free": (
            "NO LONGER FREE: {model} costs {prompt} / {completion} USD per 1M tokens (input/output)"
        ),
        "sync.over_ceiling": (
            "OVER THE PRICE CEILING: {model} costs {prompt} / {completion} USD per 1M "
            "tokens, approved are {max_prompt} / {max_completion}; paid requests fail until "
            "the ceiling is changed with your approval"
        ),
        "sync.tools_lost": "TOOLS GONE: {model} no longer offers tools",
        "sync.tools_new": "Note: {model} now offers tools but is pinned without them",
        "sync.candidates": "Free tool-capable models that are not pinned:",
        "sync.context": " (context {tokens} tokens)",
        "sync.adopt": (
            "Nothing is adopted. The list is pinned in KiraBridge (openrouter_models.py); "
            "a change needs your explicit approval."
        ),
        "sync.unreachable": "The OpenRouter catalog is unreachable.",
        "sync.invalid": "The OpenRouter catalog has an unexpected format.",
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
            "  /tools on|off  turn agent tools on or off\n"
            "  /send TEAM RECIPIENT TEXT  message on the KiraBridge team channel\n"
            "  /inbox [TEAM]  read your inbox or a team log\n"
            "  /acp AGENT PROMPT  one turn to an ACP agent (qwen, claude, codex)\n"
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
        "hist.failed": "Warning: the session history could not be written.",
        "help.subcommands": (
            "More commands: models, models sync, key status, worker, team, mcp, acp "
            "(each with --help)."
        ),
        "worker.description": (
            "Run one KiraBridge task non-interactively (prompt on stdin, JSON lines on stdout)"
        ),
        "worker.help.json": "Print the JSON line protocol (always on; for KiraBridge)",
        "worker.help.board": "ThreadDesk board for the completion entry",
        "worker.help.order_entry": "Exact order entry ID on the board",
        "worker.help.task_id": "Task ID in the completion entry",
        "worker.help.workspace": "ThreadDesk workspace (default: from the KiraBridge config)",
        "worker.help.actor": "Name in the completion entry",
        "worker.board_pair": "Give --board and --order-entry together.",
        "worker.prompt_encoding": "The prompt on stdin is not UTF-8.",
        "worker.no_workspace": "No ThreadDesk workspace is configured (--workspace).",
        "worker.unconfirmed": "The completion entry could not be read back.",
        "worker.completion_rejected": (
            "KiraBridge rejected the completion entry (IDs, control characters or a possible "
            "secret in the result)."
        ),
        "worker.completion_failed": "The completion entry failed.",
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
        "acp.description": "Drive an external ACP agent (qwen, claude, codex)",
        "acp.help.agent": "qwen, claude, codex or the absolute path of an ACP server",
        "acp.help.prompt": "Prompt for one turn; without it one line per turn, /quit ends",
        "acp.help.auto_approve": (
            "Approve each tool request of the agent once without asking (needed with piped input)"
        ),
        "acp.ask": "ACP agent {agent} wants to use a tool: {title}",
        "acp.ask_kind": "Kind: {kind}",
        "acp.ask_path": "Path: {path}",
        "acp.ask_more": "… and {count} more paths",
        "acp.ask_input": "Input:",
        "acp.ask_clipped": "… {count} more characters not shown",
        "acp.allowed": "allowed",
        "acp.unknown": "Unknown ACP agent. Known: {agents} (or an absolute path).",
        "acp.not_found": "ACP agent {agent} is not installed or not executable.",
        "acp.start_failed": "The ACP agent could not be started.",
        "acp.protocol": "The agent does not speak ACP version 1.",
        "acp.mode_missing": (
            "{agent} does not offer the asking mode {mode}; KirOS does not run it "
            "without asking before changes."
        ),
        "acp.closed": "The ACP session has ended.",
        "acp.max_turns": "At most {limit} turns per ACP session.",
        "acp.unconfirmed": "The agent did not confirm the turn; outcome unknown.",
        "acp.stopped": "Turn ended with {reason}.",
        "acp.failed_code": "ACP session aborted ({code}); outcome unknown, nothing is retried.",
        "acp.failed": "ACP session aborted; outcome unknown, nothing is retried.",
        "repl.send_usage": "Usage: /send TEAM RECIPIENT TEXT",
        "repl.acp_usage": "Usage: /acp AGENT PROMPT",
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
