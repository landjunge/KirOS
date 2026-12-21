"""Plain text catalog (German default, English) for user-facing CLI strings."""

from __future__ import annotations

LANGUAGES = ("de", "en")
_language = "de"

_CATALOG: dict[str, dict[str, str]] = {
    "de": {
        "engine.missing": "KiraBridge stellt KirOS kein freigegebenes API-Profil bereit.",
        "engine.old": "Diese KiraBridge-Version nennt noch keine wählbaren Modelle; "
        "bitte aktualisieren.",
        "footer.tool_calls": "Werkzeuge: {calls}",
        "help.api": "Freigegebenes KiraBridge-API-Profil (/api zeigt die Profile)",
        "help.model": "Modell aus der geprüften KiraBridge-Liste (/model zeigt sie)",
        "help.tools": "Dateiwerkzeuge von KiraBridge einschalten (Lesen, Schreiben nach Freigabe)",
        "model.free": "kostenlos",
        "model.paid": "kostenpflichtig",
        "model.access": "KiraBridge-Zugang: {agent}",
        "model.price": "USD je 1 Mio. Tokens: Eingabe {input} / Ausgabe {output}",
        "model.price_unavailable": "Preis nicht verfügbar",
        "model.tools": "Werkzeuge",
        "model.workspace_unconfirmed": (
            "Das gespeicherte Modell dieser KirOS-Sitzung ist nicht bestätigt."
        ),
        "model.unknown": "Modell {model} steht nicht auf der KiraBridge-Liste; /model zeigt sie.",
        "repl.api_unknown": "API-Profil nicht verfügbar. /api zeigt freigegebene Profile.",
        "repl.api_selected": "API-Profil {agent} · Modell {model}",
        "repl.model_fixed": "Dieses API-Profil verwendet das konfigurierte Modell {model}.",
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
        "help.housekeeper": "Ein bestehender Hausmeister-Auftrag mit gebundener Sitzung.",
        "help.order_id": "Vorhandene Auftrags-ID für einen Einzelauftrag mit JSON-Ausgabe",
        "help.instructions_file": "Gespeicherte UTF-8-Anweisungen für einen Einzelauftrag",
        "order.instructions_unreadable": "Die Instruktionsdatei ist keine lesbare reguläre Datei.",
        "order.instructions_not_text": "Die Instruktionsdatei benötigt nichtleeren UTF-8-Text.",
        "help.allow_tool": "Dateioperation für den Auftrag freigeben (wiederholbar)",
        "order.usage": "Ein Auftrag benötigt eine gültige --order-id und --principal. "
        "--instructions-file und --allow-tool gelten nur für Einzelaufträge.",
        "order.tool_unavailable": "Eine gewählte Dateioperation ist für diesen Auftrag "
        "nicht freigegeben.",
        "help.subcommands": "Weitere Befehle: team, mcp, host (jeweils --help).",
        "mcp.arguments": "Die Argumente müssen ein JSON-Objekt sein.",
        "mcp.description": "MCP-Werkzeuge des lokalen KiraBridge-Dienstes nutzen",
        "mcp.help.call": "Ein Werkzeug mit JSON-Argumenten aufrufen",
        "mcp.help.tools": "Freigegebene Werkzeuge auflisten",
        "repl.help": "Befehle:\n"
        "  /api [PROFIL]  Freigegebene API-Profile anzeigen oder wechseln\n"
        "  /model [ID]    Modelle anzeigen oder wechseln\n"
        "  /tools [on|off]  Dateiwerkzeuge von KiraBridge\n"
        "  /cost          Tokens und gemeldete Kosten dieser Sitzung\n"
        "  /new           Gesprächskontext löschen\n"
        "  /send TEAM EMPFÄNGER TEXT  Nachricht im KiraBridge-Teamkanal\n"
        "  /inbox [TEAM]  Posteingang oder Teamprotokoll lesen\n"
        "  /overview TEAM [--work-id WORK_ID]  Teamübersicht mit Aufgaben und Sitzungen\n"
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
        "codex.team_claim": "Kein neuer Auftrag bestätigt. Codex wurde nicht gestartet.",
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
        "send.tollgate_resume": (
            "Nach der Freigabe in TollGate mit Eingabetaste fortsetzen. Strg+C beendet das Warten. "
        ),
        "send.tollgate_budget": (
            "TollGate hat diesen Teilaufruf vor dem "
            "Anbieter gestoppt. Prüfe Budget und Freigabe in TollGate."
        ),
        "send.payment": "OpenRouter verlangt Guthaben für diese Anfrage.",
        "send.authentication": "OpenRouter hat den Schlüssel abgelehnt. Prüfe ihn in KiraBridge.",
        "send.partial": "Schritte davor können schon ausgeführt sein; prüfe den Arbeitsordner, "
        "bevor du neu fragst.",
        "send.no_text": "Der Agent hat keinen Text geliefert.",
        "send.unconfirmed": "Ergebnis unklar: Auftrag {task} ist noch nicht fertig. Nichts "
        "wird erneut gesendet.",
        "team.description": "Nachrichten im KiraBridge-Teamkanal senden und lesen",
        "team.empty": "Keine Nachrichten.",
        "work.help.assign": "Auftrag an ein Teammitglied vergeben (einmalig, ohne Wiederholung)",
        "work.help.assignee_session": (
            "Ziel für einen manuellen Auftrag (z. B. codex#2). Erst claim bestätigt die Annahme."
        ),
        "work.assignee_session": "Ungültiges Ziel für --assignee-session. Beispiel: codex#2.",
        "work.help.claim": "Einen manuell zugewiesenen Auftrag als erhalten melden",
        "work.help.progress": "Zwischenstand oder Blocker zu aktiver Arbeit melden",
        "work.help.blocked": "Als vorübergehenden Blocker melden (beendet nichts)",
        "work.help.complete": "Ergebnis eines manuell zugewiesenen Auftrags melden",
        "work.help.failed": "Als fehlgeschlagen melden statt als erfolgreich",
        "work.help.coordinator": "Koordination lesen oder die Koordinatorrolle anbieten",
        "work.help.status": "Koordinator, Kandidaten, Übergabe und Codex-Verlauf zeigen",
        "work.threads.header": "Codex-Threads (historisch, Live-Status unbekannt)",
        "work.threads.unavailable": "Codex-Threads: keine Auskunft verfügbar",
        "work.threads.empty": "Codex-Threads: keine Beobachtungen gemeldet",
        "work.threads.truncated": "Weitere Codex-Beobachtungen gekürzt.",
        "work.threads.incomplete": "Vollständigkeit der Liste unbekannt.",
        "work.help.handoff": "Eine gelistete Sitzung als Koordinator anbieten (einmalig)",
        "work.help.state": "Arbeitsstand für die Übergabe (Text)",
        "work.help.key": "Idempotenzschlüssel; nur für bewusste Wiederholung nach unklarem Ausgang",
        "work.field": "Ungültiger Wert für {field}.",
        "work.key": "Der Schlüssel darf nur Buchstaben, Ziffern und . _ : - enthalten.",
        "work.session": (
            "Die Sitzungskennung darf nur Buchstaben, Ziffern und . _ : - enthalten und muss "
            "mit einem Buchstaben oder einer Ziffer beginnen (kein #; höchstens 256 Zeichen)."
        ),
        "work.unconfirmed": (
            "Ergebnis unklar: KiraBridge hat die Anfrage möglicherweise angenommen. "
            "Nichts wurde erneut gesendet. Bewusste Wiederholung nur mit --key {key}."
        ),
        "work.handoff_denied": "Dieser Zugang darf die Koordination nicht verwalten.",
        "work.handoff_pending": "Eine Übergabe wartet noch auf Bestätigung.",
        "work.handoff_unreadable": "Der Koordinationsstand von KiraBridge ist nicht lesbar.",
        "work.handoff_candidate": "Diese Sitzung ist kein eindeutiger Kandidat in KiraBridge.",
        "work.sender_unsupported": (
            "Unterstützung für expected_sender unklar. KiraBridge prüfen. Nichts gesendet."
        ),
        "work.sender_mismatch": (
            "KiraBridge bestätigt die Absendersitzung nicht. Es wurde nichts gesendet."
        ),
        "work.wrong_account": (
            "Falsches Konto: KiraBridge kennt diesen Zugang als {actual}, angefordert war "
            "{expected}. Es wurde nichts gesendet."
        ),
        "work.account_unreadable": (
            "Das Konto ist bei KiraBridge nicht prüfbar (session_whoami). Es wurde nichts gesendet."
        ),
        "work.account_refused": (
            "KiraBridge verweigert die Kontoprüfung ({code}). Es wurde nichts gesendet."
        ),
        "team.help.overview": "Teamübersicht mit Aufgaben und Sitzungen",
        "detail.help": "Einen Auftrag im angegebenen Team direkt und nur lesend prüfen",
        "detail.target": "Zielsitzung",
        "detail.acceptance": "Annahme",
        "detail.worker": "Belegte Sitzung",
        "detail.activity": "Arbeit",
        "detail.unknown": "unbekannt",
        "detail.recorded": "belegt",
        "detail.missing": "fehlt",
        "detail.inconsistent": "widersprüchlich",
        "detail.stale": "veraltet",
        "detail.historical": "historisch",
        "detail.core_running": "Core-Ausführung beobachtet",
        "detail.core_completed": "Core-Abschluss beobachtet",
        "detail.worker_report": "Abschlussmeldung des Workers",
        "detail.reported_progress": "Fortschritt gemeldet",
        "detail.reported_blocker": "Blocker gemeldet",
        "overview.invalid": "Ungültige Teamdaten von KiraBridge.",
        "overview.unsupported": "Dieser KiraBridge-Host unterstützt die kompakte "
        "Teamübersicht nicht. Bitte aktualisieren. Kein Abruf der Vollhistorie.",
        "overview.truncated": "Aufgabenauszug. Weitere Aufgaben wurden nicht geladen.",
        "overview.not_shown": "Keine Aufgabe im Auszug",
        "overview.usage": "Verbrauch",
        "overview.unknown": "unbekannt",
        "overview.session": "Sitzung",
        "overview.own": "nur eigene Sitzung sichtbar",
        "overview.task": "Aufgabe",
        "overview.blocker": "Blocker",
        "overview.parent": "Übergeordnet",
        "overview.evidence": "Beleg",
        "overview.empty": "Keine Aufgaben",
        "overview.coordinator": "Koordination",
        "overview.dependencies": "Abhängigkeiten",
        "team.help.inbox": "Eigenen Posteingang (ohne Team) oder ein Teamprotokoll lesen",
        "team.help.send": "Nachricht an ein Teammitglied oder 'coordinator' senden",
        "team.help.to_session": "Gezielt an eine aktive Sitzung senden (z. B. kiros#2)",
        "host.description": "Eigene CLI-Sitzungen hosten: Teams, Profile, Layouts, Terminals",
        "host.team.description": "Gespeicherte Teams verwalten",
        "host.team.list": "Teams auflisten",
        "host.team.create": "Team anlegen (Name, optional Thread- und KiraBridge-Team-Verknüpfung)",
        "host.team.edit": "Teamname oder Verknüpfungen ändern ('none' löst eine Verknüpfung)",
        "host.team.delete": "Team löschen",
        "host.team.select": "Team auswählen",
        "host.member.description": "Startprofile (CLI, Modell, Rolle) eines Teams verwalten",
        "host.member.add": "Profil hinzufügen und einen Layout-Platz dafür anlegen",
        "host.member.role_help": "Teamrolle aus 'kiros host member roles' (Standard worker)",
        "host.member.roles": "Auswählbare KiraBridge-Teamrollen und ihre Profile anzeigen",
        "host.member.list": "Profile eines Teams auflisten",
        "host.member.remove": "Profil und seine Layout-Plätze entfernen",
        "host.layout.description": "Terminalanordnung eines Teams verwalten",
        "host.layout.show": "Modus und berechnete Fensteranteile je Platz anzeigen",
        "host.layout.mode": "Anordnung setzen: single, grid, horizontal, vertical, free",
        "host.layout.select": "Einzelansicht auf einen Platz legen",
        "host.layout.resize": "Größe ändern: --weight (Splits) oder --frame x,y,w,h (free)",
        "host.layout.maximize": "Platz maximieren oder mit 'none' aufheben",
        "host.session.description": "Eigene CLI-Sitzungen in eigenen PTYs starten und steuern",
        "host.session.start": "Sitzung aus einem Profil starten (--command hostet einen Befehl)",
        "host.session.list": "Sitzungen auflisten (optional je Team)",
        "host.session.read": "Letzte Terminalausgabe lesen",
        "host.session.write": "Eingabe an die Sitzung senden",
        "host.session.resize": "Terminalgröße (Zeilen/Spalten) setzen",
        "host.session.detach": "Terminal auskoppeln (derselbe Prozess läuft weiter)",
        "host.session.attach": "Ausgekoppeltes Terminal wieder einhängen",
        "host.session.stop": "Sitzung beenden",
        "host.session.status": "Zustand, Prozess und Kennung der Sitzung anzeigen",
        "host.session.register": "Fremd gehaltene Sitzung unter kanonischer Kennung registrieren",
        "host.session.unregister": "Sitzungsregistrierung aufheben (Besitzer hat sie freigegeben)",
        "host.session.empty": "Keine Sitzungen.",
        "host.overview": "Je Profil Sitzung, PID, Generation und Zustand zeigen (nur lesend)",
        "host.overview.unknown": "Unbekannt",
        "host.overview.empty": "Keine Profile.",
        "host.session_conflict": "Die bereits belegte Sitzung konnte nicht bestätigt werden.",
        "host.session_visible_required": "Starte neue CLI-Sitzungen auf dem Mac "
        "im sichtbaren KirOS-Terminal.",
        "host.prepare_failed": "KiraBridge konnte den Sitzungsstart nicht vorbereiten.",
        "host.owner": "Owner muss python oder swift sein.",
        "host.session_invalid": "Ungültige Sitzungskennung.",
        "host.identity": "Das KiraBridge-Gateway hat keine Sitzungskennung ausgestellt.",
        "host.store_invalid": "Die gespeicherte Arbeitsfläche ist ungültig.",
        "host.store_unreadable": "Die gespeicherte Arbeitsfläche {path} ist nicht lesbar.",
        "host.store_version": "Die Arbeitsfläche {path} hat eine nicht unterstützte Version.",
        "host.store_private": "Die Arbeitsfläche {path} ist nicht privat (chmod 600 erwartet).",
        "host.store_changed": "Arbeitsfläche inzwischen geändert; nichts gespeichert.",
        "host.duplicate_id": "Doppelte Kennung in der Arbeitsfläche.",
        "host.team_name": "Der Teamname darf nicht leer sein.",
        "host.bridge_team_id": "Ungültige KiraBridge-Teamkennung.",
        "host.cli": "Unbekannte CLI; erlaubt: codex, claude, qwen, grok, kiros.",
        "host.role": "Rolle muss coordinator oder worker sein.",
        "host.role_unselectable": "Diese Rolle ist im KiraBridge-Katalog nicht auswählbar.",
        "host.roles_unreadable": "Der KiraBridge-Rollenkatalog konnte nicht gelesen werden.",
        "host.roles_unknown": "KiraBridge liefert keine Rollenprofile. Verfügbar sind {ids}.",
        "host.roles_empty": "KiraBridge meldet keine auswählbaren Rollen für KirOS.",
        "host.coordinators": "Ein Team hat höchstens einen Koordinator.",
        "host.mode": "Unbekannte Anordnung; erlaubt: single, grid, horizontal, vertical, free.",
        "host.member_missing": "Ein Layout-Platz verweist auf ein fehlendes Profil.",
        "host.frame": "Ungültiger Fensteranteil (x,y,width,height im Bereich 0..1).",
        "host.weight": "Ungültiges Gewicht (endlich und größer als 0 erwartet).",
        "host.pane_missing": "Der ausgewählte Platz fehlt im Layout.",
        "host.team_missing": "Das ausgewählte Team fehlt.",
        "host.team_unknown": "Team {team} ist nicht bekannt.",
        "host.member_unknown": "Profil {member} ist nicht bekannt.",
        "host.pane_unknown": "Platz {pane} ist nicht bekannt.",
        "host.registry_unreadable": "Das Sitzungsverzeichnis ist nicht lesbar.",
        "host.command": "Leerer Befehl; nichts wurde gestartet.",
        "host.input_uncertain": (
            "Eingabe in {session} unklar. {confirmed} Bytes bestätigt. "
            "Keine weiteren Eingaben bis zum Neustart der Sitzung."
        ),
        "repl.origin_unknown": "Zuordnung unklar. Keine neue Anfrage gestartet.",
        "host.session_ended": "Die Sitzung {session} ist beendet.",
        "host.size": "Zeilen und Spalten müssen größer als 0 sein.",
        "host.session_unknown": "Sitzung {session} ist nicht bekannt.",
        "host.session_offline": "Sitzung {session} ist nicht erreichbar (kein Supervisor).",
        "host.workdir": "Arbeitsordner nicht gefunden: {path}",
        "host.start_timeout": "Sitzung {session} wurde nicht rechtzeitig bereit.",
        "host.action": "Unbekannte Host-Aktion.",
    },
    "en": {
        "engine.missing": "KiraBridge provides no permitted API profile for KirOS.",
        "engine.old": "This KiraBridge version lists no selectable models yet; please update.",
        "footer.tool_calls": "tools: {calls}",
        "help.api": "Permitted KiraBridge API profile (/api lists the profiles)",
        "help.model": "Model from KiraBridge's reviewed list (/model shows it)",
        "help.tools": "Switch on KiraBridge's file tools (read; writes after approval)",
        "model.free": "free",
        "model.paid": "paid",
        "model.access": "KiraBridge access: {agent}",
        "model.price": "USD per 1M tokens: input {input} / output {output}",
        "model.price_unavailable": "price unavailable",
        "model.tools": "tools",
        "model.workspace_unconfirmed": (
            "The saved model for this KirOS session could not be confirmed."
        ),
        "model.unknown": "Model {model} is not on the KiraBridge list; /model shows it.",
        "repl.api_unknown": "API profile unavailable. Use /api to list permitted profiles.",
        "repl.api_selected": "API profile {agent} · Model {model}",
        "repl.model_fixed": "This API profile uses its configured model {model}.",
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
        "help.housekeeper": "An existing Hausmeister order with its bound session.",
        "help.order_id": "Existing order ID for a single order with JSON output",
        "help.instructions_file": "Saved UTF-8 instructions for a single order",
        "order.instructions_unreadable": "The instructions file is not a readable regular file.",
        "order.instructions_not_text": "The instructions file must contain nonempty UTF-8 text.",
        "help.allow_tool": "Allow one file operation for the order (repeatable)",
        "order.usage": "An order requires a valid --order-id and --principal. "
        "--instructions-file and --allow-tool apply only to single orders.",
        "order.tool_unavailable": "A selected file operation is unavailable for this order.",
        "help.subcommands": "More commands: team, mcp, host (each with --help).",
        "mcp.arguments": "The arguments must be a JSON object.",
        "mcp.description": "Use the MCP tools of the local KiraBridge service",
        "mcp.help.call": "Call one tool with JSON arguments",
        "mcp.help.tools": "List the granted tools",
        "repl.help": "Commands:\n"
        "  /api [PROFILE] list or switch permitted API profiles\n"
        "  /model [ID]    list or switch the model\n"
        "  /tools [on|off]  KiraBridge's file tools\n"
        "  /cost          tokens and reported cost of this session\n"
        "  /new           clear the conversation context\n"
        "  /send TEAM RECIPIENT TEXT  message in the KiraBridge team channel\n"
        "  /inbox [TEAM]  read the inbox or a team log\n"
        "  /overview TEAM [--work-id WORK_ID]  Team overview with assignments and sessions\n"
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
        "codex.team_claim": "KiraBridge did not confirm a new request. Codex was not started.",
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
        "send.tollgate_resume": (
            "After approval in TollGate, press Enter to continue. Ctrl+C stops waiting. "
        ),
        "send.tollgate_budget": (
            "TollGate stopped this step before it "
            "reached the provider. Check the budget and approval in TollGate."
        ),
        "send.payment": "OpenRouter requires credit for this request.",
        "send.authentication": "OpenRouter rejected the key. Check it in KiraBridge.",
        "send.partial": "Earlier steps may already have run; check the work folder before "
        "asking again.",
        "send.no_text": "The agent returned no text.",
        "send.unconfirmed": "Outcome unknown: task {task} has not finished. Nothing is sent again.",
        "team.description": "Send and read messages on the KiraBridge team channel",
        "team.empty": "No messages.",
        "work.help.assign": "Assign work to a team member (sent once, never repeated)",
        "work.help.assignee_session": (
            "Target for manual work (e.g. codex#2). Only a successful claim confirms acceptance."
        ),
        "work.assignee_session": "Invalid --assignee-session target. Example: codex#2.",
        "work.help.claim": "Acknowledge manually assigned work",
        "work.help.progress": "Report progress or a blocker on active work",
        "work.help.blocked": "Report a temporary blocker (ends nothing)",
        "work.help.complete": "Report the result of manually assigned work",
        "work.help.failed": "Report failure instead of success",
        "work.help.coordinator": "Read coordination or offer the coordinator role",
        "work.help.status": "Show coordinator, candidates, handoff and Codex history",
        "work.threads.header": "Codex threads (historical, live state unknown)",
        "work.threads.unavailable": "Codex threads: information unavailable",
        "work.threads.empty": "Codex threads: no observations reported",
        "work.threads.truncated": "Additional Codex observations omitted.",
        "work.threads.incomplete": "List completeness unknown.",
        "work.help.handoff": "Offer a listed session the coordinator role (once)",
        "work.help.state": "Working state for the handoff (text)",
        "work.help.key": "Idempotency key; only to repeat on purpose after an unclear outcome",
        "work.field": "Invalid value for {field}.",
        "work.key": "The key may contain only letters, digits and . _ : - (at most 128).",
        "work.session": (
            "The session id may contain only letters, digits and . _ : - and must start with "
            "a letter or digit (no #; at most 256 characters)."
        ),
        "work.unconfirmed": (
            "Outcome unknown: KiraBridge may have accepted the request. "
            "Nothing was sent again. Repeat on purpose only with --key {key}."
        ),
        "work.handoff_denied": "This identity may not manage coordination.",
        "work.handoff_pending": "A handoff is still awaiting confirmation.",
        "work.handoff_unreadable": "KiraBridge's coordination state is unreadable.",
        "work.handoff_candidate": "This session is not a unique candidate in KiraBridge.",
        "work.sender_unsupported": (
            "Cannot verify expected_sender support. Check the KiraBridge version. Nothing was sent."
        ),
        "work.sender_mismatch": (
            "KiraBridge could not confirm the sender session. Nothing was sent."
        ),
        "work.wrong_account": (
            "Wrong account: KiraBridge knows this access as {actual}, but {expected} was "
            "requested. Nothing was sent."
        ),
        "work.account_unreadable": (
            "The account cannot be checked with KiraBridge (session_whoami). Nothing was sent."
        ),
        "work.account_refused": (
            "KiraBridge refused the account check ({code}). Nothing was sent."
        ),
        "team.help.overview": "Team overview with assignments and sessions",
        "detail.help": "Read one assignment directly in the specified team",
        "detail.target": "Target session",
        "detail.acceptance": "Acceptance",
        "detail.worker": "Evidenced session",
        "detail.activity": "Work",
        "detail.unknown": "unknown",
        "detail.recorded": "recorded",
        "detail.missing": "missing",
        "detail.inconsistent": "inconsistent",
        "detail.stale": "stale",
        "detail.historical": "historical",
        "detail.core_running": "Core execution observed",
        "detail.core_completed": "Core completion observed",
        "detail.worker_report": "Worker completion report",
        "detail.reported_progress": "Progress reported",
        "detail.reported_blocker": "Blocker reported",
        "overview.invalid": "Invalid team data from KiraBridge.",
        "overview.unsupported": "This KiraBridge host does not support the compact "
        "team overview. Update the host. No full history requested.",
        "overview.truncated": "Partial assignment list. More assignments were not loaded.",
        "overview.not_shown": "No assignment in this excerpt",
        "overview.usage": "Usage",
        "overview.unknown": "unknown",
        "overview.session": "Session",
        "overview.own": "only own session visible",
        "overview.task": "Task",
        "overview.blocker": "Blocker",
        "overview.parent": "Parent",
        "overview.evidence": "Evidence",
        "overview.empty": "No assignments",
        "overview.coordinator": "Coordinator",
        "overview.dependencies": "Dependencies",
        "team.help.inbox": "Read your own inbox (no team) or a team log",
        "team.help.send": "Send a message to a team member or 'coordinator'",
        "team.help.to_session": "Address one active session (for example, kiros#2)",
        "host.description": "Host own CLI sessions: teams, profiles, layouts, terminals",
        "host.team.description": "Manage saved teams",
        "host.team.list": "List teams",
        "host.team.create": "Create a team (name, optional Thread and KiraBridge team links)",
        "host.team.edit": "Change a team name or links ('none' clears a link)",
        "host.team.delete": "Delete a team",
        "host.team.select": "Select a team",
        "host.member.description": "Manage a team's launch profiles (CLI, model, role)",
        "host.member.add": "Add a profile and a layout slot for it",
        "host.member.role_help": "Team role from 'kiros host member roles' (default worker)",
        "host.member.roles": "Show selectable KiraBridge team roles and their profiles",
        "host.member.list": "List a team's profiles",
        "host.member.remove": "Remove a profile and its layout slots",
        "host.layout.description": "Manage a team's terminal arrangement",
        "host.layout.show": "Show the mode and computed canvas fractions per slot",
        "host.layout.mode": "Set the arrangement: single, grid, horizontal, vertical, free",
        "host.layout.select": "Put the single view on one slot",
        "host.layout.resize": "Resize: --weight (splits) or --frame x,y,w,h (free)",
        "host.layout.maximize": "Maximize a slot, or 'none' to clear",
        "host.session.description": "Start and control own CLI sessions in owned PTYs",
        "host.session.start": "Start a session from a profile (--command hosts a command)",
        "host.session.list": "List sessions (optionally per team)",
        "host.session.read": "Read recent terminal output",
        "host.session.write": "Send input to the session",
        "host.session.resize": "Set the terminal size (rows/cols)",
        "host.session.detach": "Detach the terminal (the same process keeps running)",
        "host.session.attach": "Re-attach a detached terminal",
        "host.session.stop": "End the session",
        "host.session.status": "Show the session's state, process and identity",
        "host.session.register": "Register an external session under its canonical identity",
        "host.session.unregister": "Drop a session registration (its owner released it)",
        "host.session.empty": "No sessions.",
        "host.overview": "Show session, pid, generation and state per profile (read-only)",
        "host.overview.unknown": "Unknown",
        "host.overview.empty": "No profiles.",
        "host.session_conflict": "The existing session could not be verified.",
        "host.session_visible_required": "Start new CLI sessions on Mac "
        "in the visible KirOS terminal.",
        "host.prepare_failed": "KiraBridge could not prepare the session launch.",
        "host.owner": "Owner must be python or swift.",
        "host.session_invalid": "Invalid session identity.",
        "host.identity": "The KiraBridge gateway issued no session identity.",
        "host.store_invalid": "The saved workspace is invalid.",
        "host.store_unreadable": "The saved workspace {path} is not readable.",
        "host.store_version": "The workspace {path} has an unsupported version.",
        "host.store_private": "The workspace {path} is not private (chmod 600 expected).",
        "host.store_changed": "The workspace changed meanwhile; nothing was saved.",
        "host.duplicate_id": "Duplicate identifier in the workspace.",
        "host.team_name": "The team name must not be empty.",
        "host.bridge_team_id": "Invalid KiraBridge team identifier.",
        "host.cli": "Unknown CLI; allowed: codex, claude, qwen, grok, kiros.",
        "host.role": "Role must be coordinator or worker.",
        "host.role_unselectable": "This role is unavailable in the KiraBridge catalog.",
        "host.roles_unreadable": "The KiraBridge role catalog could not be read.",
        "host.roles_unknown": "KiraBridge supplies no role profiles. Available IDs are {ids}.",
        "host.roles_empty": "KiraBridge reports no selectable roles for KirOS.",
        "host.coordinators": "A team has at most one coordinator.",
        "host.mode": "Unknown arrangement; allowed: single, grid, horizontal, vertical, free.",
        "host.member_missing": "A layout slot refers to a missing profile.",
        "host.frame": "Invalid canvas frame (x,y,width,height within 0..1).",
        "host.weight": "Invalid weight (finite and greater than 0 expected).",
        "host.pane_missing": "The selected slot is missing from the layout.",
        "host.team_missing": "The selected team is missing.",
        "host.team_unknown": "Team {team} is unknown.",
        "host.member_unknown": "Profile {member} is unknown.",
        "host.pane_unknown": "Slot {pane} is unknown.",
        "host.registry_unreadable": "The session registry is not readable.",
        "host.command": "Empty command; nothing was started.",
        "host.input_uncertain": (
            "Input to {session} uncertain. {confirmed} bytes confirmed. "
            "Further input blocked until session restart."
        ),
        "repl.origin_unknown": "Origin unconfirmed. No new request started.",
        "host.session_ended": "Session {session} has ended.",
        "host.size": "Rows and cols must be greater than 0.",
        "host.session_unknown": "Session {session} is unknown.",
        "host.session_offline": "Session {session} is not reachable (no supervisor).",
        "host.workdir": "Working folder not found: {path}",
        "host.start_timeout": "Session {session} did not become ready in time.",
        "host.action": "Unknown host action.",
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
