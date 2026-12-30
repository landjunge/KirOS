<!-- readme-header-v1: Kopf nach ThreadDesk docs/contracts/readme-header-v1.md. Nicht von Hand umgestalten; scripts/readme_header.py apply/check verwenden. -->

<p align="center"><a href="README.md">English</a> &nbsp;|&nbsp; <strong>Deutsch</strong></p>

<p align="center">
  <img src="assets/readme/normalized/KirOS-large.svg" alt="KirOS" width="256" height="256">
</p>

<p align="center">
  <a href="https://github.com/landjunge/KiraBridge/blob/main/README.de.md" title="KiraBridge"><img src="assets/readme/normalized/KiraBridge-small.svg" alt="KiraBridge" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/ThreadDesk/blob/main/README.de.md" title="ThreadDesk"><img src="assets/readme/normalized/ThreadDesk-small.svg" alt="ThreadDesk" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/4AllPass/blob/main/README.de.md" title="4AllPass"><img src="assets/readme/normalized/4AllPass-small.svg" alt="4AllPass" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/TollGate/blob/main/README.de.md" title="TollGate"><img src="assets/readme/normalized/TollGate-small.svg" alt="TollGate" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/AgentAuthority/blob/master/README.de.md" title="Agent Authority"><img src="assets/readme/normalized/Agent-Authority-small.svg" alt="Agent Authority" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/BlockDesign/blob/main/README.de.md" title="BlockDesign"><img src="assets/readme/normalized/BlockDesign-small.svg" alt="BlockDesign" width="48" height="48"></a>
</p>

<!-- README-MEDIA:START -->
## Einblicke

_Aktuelle Aufnahmen mit befüllten Beispielteams und Sitzungen folgen._

<!-- README-MEDIA:END -->


<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/design/wordmarks/KirOS-dark.svg"><img src="assets/design/wordmarks/KirOS-light.svg" alt="KirOS" width="160"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <a href="https://github.com/landjunge/KirOS/releases/download/macos-0.8.0rc111-intel/KirOS-macOS-Intel.pkg" title="KirOS macOS Intel · PKG"><img src="assets/readme/download-Intel.svg" alt="KirOS macOS Intel · PKG" width="190" height="52"></a>
  <a href="https://github.com/landjunge/KirOS/releases/download/macos-0.8.0rc113-arm64/KirOS-macOS-AppleSilicon.pkg" title="KirOS macOS Apple Silicon · PKG"><img src="assets/readme/download-AppleSilicon.svg" alt="KirOS macOS Apple Silicon · PKG" width="190" height="52"></a>
  <a href="https://github.com/landjunge/KirOS/archive/refs/heads/main.zip" title="KirOS-main.zip herunterladen / download"><img src="assets/readme/download-source.svg" alt="Download Quellcode / Source ZIP · main" width="190" height="52"></a>
</p>
<!-- AUTO-DOWNLOADS:END -->

### So startest du

**Die Teamansicht benötigt eine passende KiraBridge-Laufzeit.**

1. Hast du KiraBridge mit KirOS schon eingerichtet? Öffne **KirOS** in deinen Programmen.
2. Wähle das KirOS-PKG für Intel oder Apple Silicon und die [passende KiraBridge-Version](#downloads). Das ZIP enthält nur Quellcode.
3. Öffne die Teamansicht und wähle dein Team. Für die Ansicht brauchst du den Quellcode oben nicht herunterzuladen.

<!-- family-discovery-v1 -->
### Einstieg

**Stell ein Team aus verschiedenen KI-CLIs zusammen und wähle, wer einen gemeinsamen Auftrag koordiniert.**

Wir haben KirOS gebaut, weil mehrere offene Terminals schwer auseinanderzuhalten sind. Wenn in einem Codex und im anderen Claude läuft, sagt dir der Fenstertitel nicht, welche Sitzung welchen Auftrag angenommen hat. KirOS verwaltet die Sitzungen, die es selbst startet, hält sie auseinander und zeigt sie in einem Arbeitsbereich nebeneinander.

Wer Orca kennt, kennt die Ansicht mit mehreren Terminals. Bei dem Ablauf, den wir darauf aufbauen, wählst du eine CLI als Koordinator. Sie kann einen Auftrag auf andere CLIs verteilen, auch wenn sie von anderen Anbietern kommen. [ThreadDesk](https://github.com/landjunge/ThreadDesk/blob/main/README.de.md) hält den gemeinsamen Arbeitsstand fest. Über [KiraBridge](https://github.com/landjunge/KiraBridge/blob/main/README.de.md) kannst du den Auftrag sprechen oder schreiben. CLI und Arbeitsbereich sind im Quellcode verfügbar; die zuverlässige Übergabe zwischen den verschiedenen CLIs wird weiter getestet.

[KiraBridge Family: Übersicht](https://github.com/landjunge/KiraBridge-Family#readme)

**Mitmachen:** [Offene Aufgaben und Fehler ansehen](https://github.com/landjunge/KirOS/issues).

**Erste Aufgaben zum Mitmachen:** [Erststart aus dem Quellcode prüfen](https://github.com/landjunge/KirOS/issues/43) · [Bridge-Verbindung erklären](https://github.com/landjunge/KirOS/issues/44).

## Nutzen

KirOS hostet sichtbare CLI-Sitzungen in der KiraBridge Family. Du kannst Sitzungen zu Teams zusammenfassen und als Tabs, Raster, Splits oder eigene Fenster anordnen. Der gebündelte Befehl `kiros` bietet außerdem OpenRouter-Chat, Teamnachrichten und Zugriff auf KiraBridges MCP-Werkzeuge.

## Funktionen

Normale Eingaben quittieren keine Postfachnachrichten. Eine Teamzuordnung setzt eine frische Bestätigung für die genannte Nachricht und beide Sitzungen voraus.

Eingehende Aufträge beginnen ohne lokalen Gesprächsverlauf. Bei abgebrochener Zuordnung startet KirOS keine neue Anfrage.

Ein Teamauftrag erfordert eine neue, sitzungsgebundene Bestätigung von KiraBridge. Ältere Bridges ohne claim_team_turn können diesen Modus nicht starten.

Bei einer unterbrochenen Terminaleingabe meldet KirOS die bestätigten Bytes und sperrt weitere Eingaben für diese Sitzung. Prüfe den Entwurf vor einem Neustart.

| Stand | Was du nutzen kannst |
| --- | --- |
| CLI-Quellcode | OpenRouter-Chat, Modellwahl, Dateiwerkzeuge, gemeldete Sitzungskosten, Teamnachrichten mit optionaler Sitzungsadresse und Ausgabe auf Deutsch oder Englisch. |
| Family-Arbeitsbereich im Quellcode | Gespeicherte Teams und Layouts, verstellbare Terminalanordnungen und auskoppelbare Fenster mit derselben laufenden Sitzung. Die macOS-Integration liegt in KiraBridge. [Anforderungen](docs/SPEC.md) |
| Sitzungs-Host im Quellcode | `kiros host` verwaltet gespeicherte Teams, Startprofile und Layouts und hostet eigene CLI-Sitzungen in eigenen PTYs mit fester Kennung. Layout-, Team- und Auskoppelwechsel erhalten dieselbe laufende Sitzung. [Host-Kern](docs/SPEC.md) |
| Codex-Pilot | Ein adressierter Teamauftrag über einen eigenen Codex app-server mit belegter Antwort und Quittung. [Codex-Pilot und Nachweise](docs/CODEX-HOST.md) |
| Setzt KiraBridge voraus | Der OpenRouter-Chat verwendet den lokalen KiraBridge-Dienst. Dieser stellt Schlüssel, Modellliste, Dateiwerkzeuge und Freigaben bereit und fragt vor dem Start TollGate ab. |
| Mit einem früheren Entwicklungspaket geprüft | Der gebündelte KirOS-Stand `3078399` lief auf macOS Intel. Die aktuelle Bündelung folgt dem in KiraBridge hinterlegten KirOS-Quellstand. |

Frühere macOS-Pakete von KiraBridge enthalten eine eigene `KirOS.app`. Der Magnet in der Titelleiste richtet teilnehmende Family-Fenster aneinander aus. Für den Wechsel zu KirOS über das Family-Dock der Tauri-Konsole muss KirOS als Ziel registriert sein. [Desktop-Arbeitsfläche](docs/UI-SCHEMA.md#desktop-workspace)

**Übergabe prüfen.** In diesem Quellstand verfolgst du mit `kiros team overview TEAM --work-id WORK_ID` einen einzelnen Auftrag. Bei unklarem Status prüfe vor einem erneuten Senden den Beleg der vorgesehenen Sitzung. Die installierte Desktop-App nutzt die mit KiraBridge ausgelieferte KirOS-Version.

<details>
<summary>Hinweise zu Downloads und Einrichtung</summary>

## Downloads

**Private Testpakete:** Installierte Entwicklungsstände können aktueller sein als die öffentlichen Downloads. Private Pakete sind keine öffentlichen Releases.

<!-- KIROS-SETUP -->
Beende KirOS. Installiere zuerst die passende KiraBridge-Version und öffne dann das KirOS-PKG. Starte `/Applications/KirOS.app`. Das Paket lässt vorhandene Benutzerprofile unverändert.

- **Intel (PKG)** · [KiraBridge 0.8.0rc111](https://github.com/landjunge/KiraBridge/releases/tag/macos-0.8.0rc111-intel) · [Prüfsumme](https://github.com/landjunge/KirOS/releases/tag/macos-0.8.0rc111-intel)
- **Apple Silicon (PKG)** · [KiraBridge 0.8.0rc113](https://github.com/landjunge/KiraBridge/releases/tag/macos-0.8.0rc113-arm64) · [Prüfsumme](https://github.com/landjunge/KirOS/releases/tag/macos-0.8.0rc113-arm64)
<!-- /KIROS-SETUP -->

Beide PKGs sind unsigniert und nicht notarisiert. macOS kann die Installation blockieren.

## Installation

**Start aus dem Quellcode**

Installiere Python ab 3.11 und uv. Öffne den entpackten Quellcode-Ordner und installiere die Abhängigkeiten aus der Lockdatei. Chat, Team-Befehle und MCP-Werkzeuge brauchen eine angemeldete Verbindung zum lokalen KiraBridge-Dienst.

Im Paket nutzt KirOS die Python-Umgebung des Hosts und dessen KiraBridge-Adapter. KirOS installiert selbst keine zweite Bridge. Für den Start aus dem Quellcode lass die Standardgruppe `dev` aktiviert. Sie enthält [KiraBridge 0.8.0rc88 (fb6b3a52)](https://github.com/landjunge/KiraBridge/commit/fb6b3a52a7b9831444ab5aacf4b28d0f72ade2be).

Für einen neuen Durchlauf mit `kiros team codex-once` muss KiraBridge einen neuen Auftrag einmalig bestätigen. Den geprüften Hosts (`fb6b3a52` und `97e65059`) fehlt diese Funktion. KirOS lässt die Nachricht unquittiert und startet Codex nicht. Eine bereits geprüfte und gespeicherte Antwort für dieselbe Sitzung und Nachricht kann KirOS weiterhin ohne neuen Durchlauf verwenden.

```sh
uv sync --locked
uv run kiros
uv run kiros "Erkläre diesen Fehler"
uv run kiros --model baidu/ernie-5.5-flash-preview:free "Fasse das zusammen"
uv run kiros --tools "Lege eine README für diesen Ordner an"
uv run kiros team send TEAM codex "Status: erledigt" --kind result
uv run kiros team send TEAM kiros --kind question --to-session 'kiros#2' -- "Status?"
uv run kiros team inbox [TEAM]
uv run kiros team overview TEAM [--work-id WORK_ID] [--json]
uv run kiros team assign TEAM claude "Title" "Text"
uv run kiros team claim TEAM WORK --principal claude
uv run kiros team progress TEAM WORK "Status" [--blocked]
uv run kiros team complete TEAM WORK "Result" [--failed]
uv run kiros team coordinator status TEAM [--json]
uv run kiros team coordinator handoff TEAM claude claude-2
uv run kiros mcp tools
uv run kiros host team create "Mein Team"
uv run kiros host member roles
uv run kiros host member add TEAM --cli codex --role coordinator
uv run kiros host layout mode TEAM grid
uv run kiros host session start TEAM codex
uv run kiros host session list
uv run kiros host overview [TEAM] [--json]
```

Jeder Zug wird ein Auftrag `agent.execute` an den OpenRouter-Agenten von KiraBridge (Art `openrouter_api`, bevorzugt `openrouter`). Das Modell wählst du mit `--model`, `model = "..."` in der Konfiguration oder `/model ID` aus der Liste, die KiraBridge meldet; ohne Wahl gilt das dort eingestellte Modell. `--tools`, `tools = true` oder `/tools on` schaltet die Dateiwerkzeuge ein, die KiraBridge für diesen Agenten freigegeben hat (Lesen, Auflisten und, wenn erlaubt, Schreiben). Dafür braucht es ein Modell mit Werkzeugen. Die Werkzeuge wirken nur im aktuellen Arbeitsordner; im Home-Ordner und in `/` verweigert KirOS sie. Befehle führt KirOS nicht aus. `--workdir ORDNER` startet die Sitzung in diesem Ordner; mit `--session-file DATEI` (von KiraBridge übergeben) spricht KirOS als eigene Sitzung, etwa `kiros#2`. KirOS wartet, bis der Auftrag endet, und zeigt die Antwort und eine Fußzeile mit Modell, Tokens, Werkzeugaufrufen, gemeldeten Kosten und der Entscheidung von TollGate. Braucht ein Auftrag eine Freigabe, zeigt KirOS den lokalen Freigabe-Link. Strg-C beendet das Warten; ein schon angenommener Auftrag läuft in KiraBridge weiter und wird nie doppelt gesendet. Andere Agenten erreicht KirOS nur über den Teamkanal, nie über deren Fenster.

KirOS nimmt auch Aufträge in seiner sichtbaren Sitzung an. Stellt KiraBridge einen Auftrag an den Agenten `kiros` zu, erscheint der Text am Prompt `kiros>`, und KirOS bearbeitet ihn wie eine getippte Zeile. Nach Return zeigt KirOS eine Arbeitszeile; KiraBridge liest sie als Nachweis, dass die Zeile angekommen ist. Danach bestätigt KirOS den passenden Auftrag und schickt die Antwort an den Absender zurück: als Antwortnachricht, bei einer Teamnachricht als Antwort im Team. KiraBridge tippt nur in einen leeren Prompt, nie in eine laufende KirOS-Sitzung. Zugestellte Aufträge sind eine einfache Zeile mit höchstens 2000 Zeichen und ohne führenden Schrägstrich.

Die REPL unterstützt `/model [ID]`, `/tools [on|off]`, `/cost`, `/new`, `/send`, `/inbox`, `/overview TEAM`, `/help` und `/quit`. Sie hält die letzten acht Züge im Arbeitsspeicher und sendet sie mit jedem Prompt. KiraBridge führt Dateioperationen über die freigegebenen Werkzeuge aus.

`/model` zeigt den aktiven KiraBridge-Zugang und bestätigte TollGate-Preise in USD je Million Eingabe- und Ausgabetokens. Fehlende Preise kostenpflichtiger Modelle erscheinen als nicht verfügbar.

Eine in KirOS registrierte Worker-Sitzung liest vor dem nächsten Zug ihr gespeichertes Modell aus dem Team-Editor. Eine Modelländerung behält dieselbe Sitzung und den Gesprächsverlauf. Das gewählte Modell muss weiterhin die Zugangs- und TollGate-Prüfung in KiraBridge bestehen.

Für eine bestehende ThreadDesk-Hausmeister-Übergabe verwendet derselbe Auftragsmodus `--housekeeper` mit der ursprünglichen `--order-id` und dem gespeicherten Auftragstext. KiraBridge nimmt den Auftrag nur aus der gebundenen Hausmeister-Sitzung und über einen benannten OpenRouter-Zugang an.

`kiros team overview TEAM` oder `/overview TEAM` zeigt den Sitzungsstatus und bis zu 50 Aufgaben pro Team. KirOS ruft die kompakte Liste einmal ab. Aktive Aufgaben kommen zuerst, innerhalb jeder Gruppe die neuesten zuerst. Ein Hinweis und `truncated: true` in der JSON-Ausgabe kennzeichnen einen Ausschnitt. Bei älteren Hosts endet die Abfrage mit einem Aktualisierungshinweis und Exitcode 2. KirOS lädt weder weitere Seiten noch die Vollhistorie.

Je Aufgabe zeigt KirOS gemeldete Blocker, Abhängigkeiten, Belegreferenzen sowie belegten Tokenverbrauch und Budgetwerte in Token oder USD. Übergeordnete Aufgaben zeigen die Delegation. Fehlende Angaben bleiben unbekannt, auch bei den Teamsummen. Lange Texte werden für das Terminal gekürzt. `--json` liefert die gleiche Auswahl mit vollständigen Referenzen und `null` für unbekannte Werte. Ohne teamweiten Sitzungszugriff sieht man nur die eigene Sitzung. Die Abfrage liest kein Postfach und quittiert keine Nachrichten.

Mit `kiros team overview TEAM --work-id WORK_ID` oder `/overview TEAM --work-id WORK_ID` lässt sich ein einzelner Auftrag auch außerhalb der ersten 50 prüfen. Die vollständige ID besteht aus `tw-` und 32 kleinen Hexadezimalzeichen. KirOS ruft `team_work_get` einmal für dieses Team auf und prüft beide zurückgegebenen IDs. Text und `--json` lassen Titel, Inhalte, Ergebnisse, Verläufe und Zugangsdaten aus. Die Abfrage nutzt bestehende Rechte und löst keine Arbeit aus.

Zielfenster und annehmende Sitzung erscheinen getrennt. Eine Quittung belegt die Annahme nur bei passendem Konto, passender Sitzung, Generation und Annahmezeit. Bei fehlenden oder widersprüchlichen Belegen bleibt die Zuordnung unbekannt. Eine abweichende Generation kennzeichnet den Beleg als veraltet. Eine Abschlussmeldung des Workers ist historisch. Eine passende Core-Beobachtung belegt Ausführung ohne Fensterzuordnung.

Bei gezielten Aufträgen im Zustand `accepted_manual` zeigt KirOS **Fortschritt gemeldet** oder **Blocker gemeldet**, wenn der Host einen aktuellen Beleg (`progress_evidence`) mit positiver ganzzahliger Sequenznummer liefert und Konto, Sitzung und Generation zur Annahme passen. Ohne passenden Beleg bleibt die Aktivität unbekannt, auch bei älteren Hosts. Die Annahme bleibt sichtbar. Die Anzeige enthält keine Zusammenfassung und keinen Verlauf. Eine Meldung belegt keine Live-Aktivität.

`kiros team send/inbox/overview`, `/send`, `/inbox` und `kiros mcp tools/call` nutzen dieselbe angemeldete Verbindung zum lokalen KiraBridge-Dienst wie `kirabridge team` (`--principal`, Standard `kiros`, sobald KiraBridge diese Identität kennt, sonst `local`; `--bridge-config`).

In diesem Quellstand adressiert `kiros team assign TEAM codex "Prüfung" "Änderungen prüfen" --assignee-session 'codex#2'` einen manuellen Auftrag an eine aktive lokale KiraBridge-Sitzung. Dafür muss die Bridge `assignee_session` unterstützen. Absenderkonto und Teamrollen bleiben unverändert. `assignee_session` bezeichnet das Ziel. Erst ein erfolgreicher `claim` belegt die Annahme in `evidence.worker_session`. Bei Ablehnung oder Zeitüberschreitung wiederholt KirOS den Auftrag nicht ohne Ziel. Ohne die Option bleibt die bisherige Zuweisung erhalten.

Mit `kiros team claim TEAM WORK --session-file DATEI` wählst du die Absendersitzung für einen Befehl. Die Option kann auch vor `team` oder `mcp` stehen. Eine explizite Datei hat für diesen Befehl Vorrang vor der geerbten `KIRABRIDGE_SESSION_FILE`. Vor dem Schreiben prüft KirOS die Absenderkennung aus der Verbindungskonfiguration mit `session_whoami` auf derselben Verbindung. Das gilt auch vor der Koordinatorübergabe. Bei einem anderen Fenster desselben Kontos oder fehlender Sitzungsbestätigung bricht KirOS ohne Schreibversuch und ohne Wiederholung ab. Nur ein ungebundener Client akzeptiert `session: null`. Die Absendersitzung und das Auftragsziel (`--assignee-session`) sind unabhängig.

**Bridge-Kompatibilität dieses Quellstands.** Bei `assign`, `claim`, `progress`, `complete` und der Koordinatorübergabe `handoff` verlangt KirOS in der bestehenden Antwort auf `session_whoami` den booleschen Wert `team_expected_sender_v1: true`. Eine zusätzliche Abfrage entfällt. Neben `request` sendet es `expected_sender` mit dem geprüften `principal` und der geprüften `session` (bei ungebundenen Clients ausdrücklich `null`). KiraBridge prüft beides beim Schreiben erneut. So erkennt sie auch einen erst nach der Vorprüfung ausgetauschten oder verlorenen Sitzungsheader. Ältere Versionen wie `245a7094` können unbekannte Argumente ignorieren. Fehlt das Merkmal oder hat es einen anderen Wert, bricht KirOS vor dem Schreiben ab. Das gilt auch für direkte Aufrufe dieser Werkzeuge mit `mcp call`. KirOS wiederholt den Auftrag nie ohne diese Prüfung.

`kiros team assign|claim|progress|complete` und `kiros team coordinator status|handoff` nutzen die vorhandenen KiraBridge-Werkzeuge `team_work_create`, `team_work_claim`, `team_work_progress`, `team_work_complete`, `team_coordinator_status` und `team_coordinator_handoff` unter macOS und Linux, ohne neues Protokoll. Vor jedem Schreibaufruf fragt KirOS auf derselben Verbindung `session_whoami` bei KiraBridge ab. Kennt KiraBridge den Zugang unter einem anderen Principal als dem angeforderten (`--principal`) oder ist die Antwort leer, verweigert oder fehlerhaft (auch ein fehlendes Feld `session`; ein ausdrückliches `null` bleibt für einen Zugang ohne Sitzung erlaubt), meldet KirOS das falsche Konto und sendet nichts. Danach wird jeder Schreibaufruf einmal mit einem Idempotenzschlüssel gesendet und von KirOS nie wiederholt. Bei unklarem Ausgang sagt KirOS das und nennt den Schlüssel. Nur mit `--key SCHLÜSSEL` lässt sich genau diese Anfrage bewusst wiederholen; KiraBridge antwortet dann aus der eigenen Aufzeichnung. `handoff` liest zuerst den Status und bietet nur eine dort gelistete Sitzung an, mit der in diesem Moment gelesenen Generation und Revision. Die Sitzungskennung stammt aus `coordinator status`; sie darf nur Buchstaben, Ziffern und `. _ : -` enthalten, muss mit Buchstabe oder Ziffer beginnen und kein `#` enthalten, die lokale Identität `claude#2` wird also nicht angenommen. `--failed` und `--blocked` stehen hinter dem Text.

Teameigentümer und aktuelle Koordinatoren sehen mit `kiros team coordinator status TEAM` bis zu 20 historische Codex-Beobachtungen, die neuesten zuerst. Jede Zeile trennt CLI-, Anbieter- und Thread-ID und zeigt Mitglied, Quelle, Generation, Beobachtungszeit (`at` in Unix-Sekunden) und Auftrags-ID. `?` kennzeichnet fehlende oder ungültige Werte. Die CLI unterscheidet eine fehlende Auskunft von einer leeren Liste und weist auf ausgelassene Zeilen hin. `--json` liefert mit `…` gekürzte IDs in voller Länge. Der Live-Status bleibt unbekannt. Nur Einträge mit `candidate` kommen für eine Übergabe infrage.

`kiros host` ist der portable, headless nutzbare Kern des Sitzungshosts und teilt das gespeicherte Arbeitsflächen-Dokument mit der Family-Oberfläche. `team` und `member` verwalten gespeicherte Teams und Startprofile (CLI, Modell, Rolle), `layout` die Anordnung (Einzelansicht, Raster, horizontale/vertikale Splits, frei, Größen, Maximieren). `session start` startet eine eigene CLI-Sitzung in einer eigenen PTY mit fester Kennung `<cli>#<n>`; ohne `--command` wird der Start über KiraBridge vorbereitet, mit `--command` hostet KirOS einen expliziten Befehl. `session read/write/resize/detach/attach/stop` steuert die Sitzung über einen lokalen Socket. Layout-, Team-, Maximieren- und Auskoppelwechsel starten den Prozess nie neu; dieselbe PID und Generation laufen weiter. Externe Mac-Terminals bleiben KiraBridge.

`kiros host overview [TEAM] [--json]` zeigt unter macOS und Linux je gespeichertem Profil genau einen Zustand, nur lesend und ohne KiraBridge: `free`, `starting`, `running` oder `unknown`. `running` verlangt einen Eintrag für genau dieses Team und Profil mit gültiger, lebender PID, dazu passender Generation und einem Prozessalter, das innerhalb von 5 Sekunden zum Eintrag passt, zu alt wie zu jung. Alles, was sich nicht belegen lässt (fehlende, unzulässige oder unpassende PID oder Generation, wiederverwendete PID, nicht endliche oder zukünftige Startzeit oder Prozessalter, andere CLI, unbekannter Besitzer, fehlerhafte Kennung, eine Bridge-Sitzung, die von der Kennung abweicht, eine doppelt beanspruchte Identität, mehrere Einträge, ein Eintrag ohne brauchbares Team oder Profil, eine defekte Zeile, ein fremder Halter mit beendetem Prozess, ein unlesbares Register), ist `unknown` und nie `free`. Einträge ohne passendes Profil erscheinen als `unattributed`.

**Wo wurde die Sitzung gestartet?** `kiros host overview --json` trennt die aktuelle Konfiguration von der Herkunft unter `profiles[].session.binding`. Dort stehen die lokalen Team-, Mitglieds- und Pane-IDs, das Bridge-Team, der ThreadDesk-Thread und die Prozessgeneration. Bei mehreren Panes desselben Mitglieds kannst du mit `kiros host session start TEAM MEMBER --pane PANE_ID` die Pane festlegen. Ohne eindeutige Wahl bleibt sie offen. Verwende bei gleichen Namen oder CLIs die jeweiligen IDs.

Nach einer neuen Verknüpfung zeigt `changed` die abweichenden Felder. KirOS übernimmt die alte Sitzung dann nicht erneut. `legacy` und `incomplete` kennzeichnen fehlende Startdaten. Bei nativen Starts stammt der Kontext aus dem gespeicherten Workspace zur Reservierung und bleibt unbestätigt. Auch `matching` belegt nur, dass die gespeicherten Angaben übereinstimmen. Ob die PTY gerade mit diesem Thread verbunden ist, bleibt unbekannt (`live_state=unknown`).

Die Startvorbereitung verwendet die KiraBridge-Konfiguration des Hosts auch ohne aktiven KirOS-Startversuch. Nur während eines von KirOS verwalteten Starts verfolgt KirOS die Ausgabe der Sitzungskennung für eine mögliche Freigabe nach einem Fehler.

**Sitzungsstart nach einem Timeout.** Mit `kiros host session list --json` lässt sich der Zustand prüfen. `starting` reserviert das Mitglied. Sobald der Supervisor den Start übernimmt, steht dort `launching`. Bei einem Abbruch vor dieser Übernahme sperrt KirOS den alten Startversuch und gibt eine ausgestellte KiraBridge-Kennung erst nach bestätigtem Sitzungsende frei. Bei `unconfirmed` oder einem ungeklärten `launching` bleibt ein weiterer Start gesperrt (Exitcode 2). Prüfe den Zustand beim jeweiligen Besitzer, bevor du eine Registrierung aufhebst. Eine fehlende PID oder ein abgelaufener Timer allein belegt kein Prozessende. Ältere native Einträge ohne PID bleiben reserviert, bis der Besitzer den Lauf bestätigt oder die Sitzung freigibt.

`kiros host member roles` zeigt die auswählbaren Teamprofile aus KiraBridge. Mit `--bridge-config DATEI` erscheinen auch produktspezifische Referenzen aus der Betreiberkonfiguration. Ältere Adapter bieten weiterhin die IDs `coordinator` und `worker` an und melden, dass die Profildetails fehlen.

</details>

Terminalabfragen lesen nur den angeforderten Schlussabschnitt. Bei Lesefehlern erscheinen eine Fehlermeldung und Exitstatus 2.

Verbindungsaufbau, Auftrag und Abfragen teilen eine Frist. Nach Ablauf bleibt der Auftrag unbestätigt und wird nicht erneut versendet.

## Dokumentation

[KirOS als Worker](docs/WORKER.md) erklärt die Diagnose mit `kiros doctor`, die Vorschau mit `kiros task preview` und die Wiederaufnahme mit `kiros task resume`.

Die Ausgabesprache ist standardmäßig Deutsch; `--lang en` oder `language = "en"` in der Konfiguration schaltet auf Englisch. Die optionale, nur gelesene Konfiguration `~/.config/kiros/config.toml` (Ort überschreibbar mit `KIROS_CONFIG_HOME` oder `XDG_CONFIG_HOME`) kennt `model`, `tools` und `language`; Kommandozeilenoptionen haben Vorrang, unbekannte Schlüssel oder ungültige Werte enden mit Status 2, und eine für Gruppe oder Andere lesbare Datei löst eine Warnung aus.

Das [UI-Schema](docs/UI-SCHEMA.md) beschreibt die verfügbaren Befehle, das Terminalverhalten und die Prüfschritte.

## Lizenz

Netzwerkpunkt Personal Use License 1.0 (siehe [LICENSE](LICENSE)).

Wenn TollGate einen kostenpflichtigen Teilaufruf vor dem Versand sperrt, zeigt KirOS den Budgetstopp an. Frühere Schritte können bereits ausgeführt sein. KirOS lässt das Gespräch offen und sendet den gestoppten Aufruf nie automatisch erneut.

An einem kompatiblen KiraBridge-Host kann ein authentifiziertes KirOS-Terminal einen ungesendeten kostenpflichtigen Schritt anhalten, während du die Freigabe in TollGate prüfst. Setze am Budgethinweis mit Eingabetaste denselben Auftrag innerhalb seiner ursprünglichen Frist fort. Frühere Tool-Ergebnisse bleiben im laufenden Gespräch.

### OpenRouter-Konten einrichten

**Aus Zwischenablage übernehmen** funktioniert ohne 4AllPass. Kopiere den Schlüssel und starte `kiros account add --provider openrouter --account arbeit --source clipboard`. macOS verwendet den Schlüsselbund. Linux benötigt eine grafische Sitzung mit wl-paste oder xclip und einen verfügbaren Secret Service mit secret-tool. Die Zwischenablage bleibt unverändert. Lösche den Inhalt anschließend bei Bedarf.

**Aus 4AllPass auswählen** zeigt über `kiros account choices` die von KiraBridge und TollGate bestätigten Konten. Wähle eines mit `kiros account add --account NAME --source 4allpass`. Der Schlüssel bleibt im Tresor.

`kiros account list` zeigt nur Kontometadaten. Für `kiros --api PROFIL` muss der freigegebene Bridge-Alias zum eingerichteten Konto passen. Die lokale Referenz für das Beispiel lautet `kiros:openrouter:arbeit`. Eine Einrichtung erteilt keine Modellfreigabe. Worker benötigen weiterhin ihre Sitzungsbindung und ihr TollGate-Budget.
