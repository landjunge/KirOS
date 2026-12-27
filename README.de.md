<!-- readme-header-v1: Kopf nach ThreadDesk docs/contracts/readme-header-v1.md. Nicht von Hand umgestalten; scripts/readme_header.py apply/check verwenden. -->

[English](README.md) · **Deutsch**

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

Echte macOS-Aufnahmen vom 26. Dezember 2026. Ein Klick öffnet das Original in voller Größe. Die Bilder werden bei UI-Updates ersetzt.

_macOS 0.8.0 RC91 · leere Teamübersicht; weitere Sitzungsansichten folgen._

<p align="center">
  <a href="assets/readme/media/kiros-01-overview.png" title="Teamübersicht"><img src="assets/readme/media/kiros-01-overview.png" alt="Teamübersicht" width="220"></a>
</p>

Weitere Ansichten werden ergänzt.

<!-- README-MEDIA:END -->


<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/design/wordmarks/KirOS-dark.svg"><img src="assets/design/wordmarks/KirOS-light.svg" alt="KirOS" width="160"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <a href="https://github.com/landjunge/KirOS/archive/refs/heads/main.zip" title="KirOS-main.zip herunterladen / download"><img src="assets/readme/download-source.svg" alt="Download Quellcode / Source ZIP · main" width="190" height="52"></a>
</p>
<!-- AUTO-DOWNLOADS:END -->

<!-- family-discovery-v1 -->
## Einstieg

**Stell ein Team aus verschiedenen KI-CLIs zusammen und wähle, wer einen gemeinsamen Auftrag koordiniert.**

Wir haben KirOS gebaut, weil mehrere offene Terminals schwer auseinanderzuhalten sind. Wenn in einem Codex und im anderen Claude läuft, sagt dir der Fenstertitel nicht, welche Sitzung welchen Auftrag angenommen hat. KirOS verwaltet die Sitzungen, die es selbst startet, hält sie auseinander und zeigt sie in einem Arbeitsbereich nebeneinander.

Wer Orca kennt, kennt die Ansicht mit mehreren Terminals. Bei dem Ablauf, den wir darauf aufbauen, wählst du eine CLI als Koordinator. Sie kann einen Auftrag auf andere CLIs verteilen, auch wenn sie von anderen Anbietern kommen. [ThreadDesk](https://github.com/landjunge/ThreadDesk) hält den gemeinsamen Arbeitsstand fest. Über [KiraBridge](https://github.com/landjunge/KiraBridge) kannst du den Auftrag sprechen oder schreiben. CLI und Arbeitsbereich sind im Quellcode verfügbar; die zuverlässige Übergabe zwischen den verschiedenen CLIs wird weiter getestet.

[KiraBridge Family: Übersicht](https://github.com/landjunge/KiraBridge#the-kirabridge-family)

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

Aus dem macOS-Entwicklungsstand lässt sich eine eigene `KirOS.app` bauen. Der Magnet in der Titelleiste hält kompatible Fenster der Werkzeugfamilie deckungsgleich. Die Produkt-Icons holen ihre Apps nach vorn. [Desktop-Arbeitsfläche](docs/UI-SCHEMA.md#desktop-workspace)

## Downloads

**Private Testpakete:** Installierte Entwicklungsstände können aktueller sein als die öffentlichen Downloads. Private Pakete sind keine öffentlichen Releases.

Nutze das Quellcode-ZIP oben. Ein eigener öffentlicher KirOS-Installer steht noch aus. [KiraBridge-Paketierung im Quellcode](https://github.com/landjunge/KiraBridge/blob/9a12cfb4dac24fb55d0bb74f952574ee365459f7/scripts/build_release.py#L144)

## Installation

Installiere Python ab 3.11 und uv. Öffne den entpackten Quellcode-Ordner und installiere die Abhängigkeiten aus der Lockdatei. Chat, Team-Befehle und MCP-Werkzeuge brauchen eine angemeldete Verbindung zum lokalen KiraBridge-Dienst.

```sh
uv sync --locked
uv run kiros
uv run kiros "Erkläre diesen Fehler"
uv run kiros --model baidu/ernie-5.5-flash-preview:free "Fasse das zusammen"
uv run kiros --tools "Lege eine README für diesen Ordner an"
uv run kiros team send TEAM codex "Status: erledigt" --kind result
uv run kiros team send TEAM kiros --kind question --to-session 'kiros#2' -- "Status?"
uv run kiros team inbox [TEAM]
uv run kiros mcp tools
uv run kiros host team create "Mein Team"
uv run kiros host member roles
uv run kiros host member add TEAM --cli codex --role coordinator
uv run kiros host layout mode TEAM grid
uv run kiros host session start TEAM codex
uv run kiros host session list
```

Jeder Zug wird ein Auftrag `agent.execute` an den OpenRouter-Agenten von KiraBridge (Art `openrouter_api`, bevorzugt `openrouter`). Das Modell wählst du mit `--model`, `model = "..."` in der Konfiguration oder `/model ID` aus der Liste, die KiraBridge meldet; ohne Wahl gilt das dort eingestellte Modell. `--tools`, `tools = true` oder `/tools on` schaltet die Dateiwerkzeuge ein, die KiraBridge für diesen Agenten freigegeben hat (Lesen, Auflisten und, wenn erlaubt, Schreiben). Dafür braucht es ein Modell mit Werkzeugen. Die Werkzeuge wirken nur im aktuellen Arbeitsordner; im Home-Ordner und in `/` verweigert KirOS sie. Befehle führt KirOS nicht aus. `--workdir ORDNER` startet die Sitzung in diesem Ordner; mit `--session-file DATEI` (von KiraBridge übergeben) spricht KirOS als eigene Sitzung, etwa `kiros#2`. KirOS wartet, bis der Auftrag endet, und zeigt die Antwort und eine Fußzeile mit Modell, Tokens, Werkzeugaufrufen, gemeldeten Kosten und der Entscheidung von TollGate. Braucht ein Auftrag eine Freigabe, zeigt KirOS den lokalen Freigabe-Link. Strg-C beendet das Warten; ein schon angenommener Auftrag läuft in KiraBridge weiter und wird nie doppelt gesendet. Andere Agenten erreicht KirOS nur über den Teamkanal, nie über deren Fenster.

KirOS nimmt auch Aufträge in seiner sichtbaren Sitzung an. Stellt KiraBridge einen Auftrag an den Agenten `kiros` zu, erscheint der Text am Prompt `kiros>`, und KirOS bearbeitet ihn wie eine getippte Zeile. Nach Return zeigt KirOS eine Arbeitszeile; KiraBridge liest sie als Nachweis, dass die Zeile angekommen ist. Danach bestätigt KirOS den passenden Auftrag und schickt die Antwort an den Absender zurück: als Antwortnachricht, bei einer Teamnachricht als Antwort im Team. KiraBridge tippt nur in einen leeren Prompt, nie in eine laufende KirOS-Sitzung. Zugestellte Aufträge sind eine einfache Zeile mit höchstens 2000 Zeichen und ohne führenden Schrägstrich.

Die REPL unterstützt `/model [ID]`, `/tools [on|off]`, `/cost`, `/new`, `/send`, `/inbox`, `/help` und `/quit`. Sie hält die letzten acht Züge im Arbeitsspeicher und sendet sie mit jedem Prompt. KiraBridge führt Dateioperationen über die freigegebenen Werkzeuge aus.

`kiros team send/inbox`, `/send`, `/inbox` und `kiros mcp tools/call` nutzen dieselbe angemeldete Verbindung zum lokalen KiraBridge-Dienst wie `kirabridge team` (`--principal`, Standard `kiros`, sobald KiraBridge diese Identität kennt, sonst `local`; `--bridge-config`).

`kiros host` ist der portable, headless nutzbare Kern des Sitzungshosts und teilt das gespeicherte Arbeitsflächen-Dokument mit der Family-Oberfläche. `team` und `member` verwalten gespeicherte Teams und Startprofile (CLI, Modell, Rolle), `layout` die Anordnung (Einzelansicht, Raster, horizontale/vertikale Splits, frei, Größen, Maximieren). `session start` startet eine eigene CLI-Sitzung in einer eigenen PTY mit fester Kennung `<cli>#<n>`; ohne `--command` wird der Start über KiraBridge vorbereitet, mit `--command` hostet KirOS einen expliziten Befehl. `session read/write/resize/detach/attach/stop` steuert die Sitzung über einen lokalen Socket. Layout-, Team-, Maximieren- und Auskoppelwechsel starten den Prozess nie neu; dieselbe PID und Generation laufen weiter. Externe Mac-Terminals bleiben KiraBridge.

`kiros host member roles` zeigt die auswählbaren Teamprofile aus KiraBridge. Mit `--bridge-config DATEI` erscheinen auch produktspezifische Referenzen aus der Betreiberkonfiguration. Ältere Adapter bieten weiterhin die IDs `coordinator` und `worker` an und melden, dass die Profildetails fehlen.

Terminalabfragen lesen nur den angeforderten Schlussabschnitt. Bei Lesefehlern erscheinen eine Fehlermeldung und Exitstatus 2.

Verbindungsaufbau, Auftrag und Abfragen teilen eine Frist. Nach Ablauf bleibt der Auftrag unbestätigt und wird nicht erneut versendet.

## Dokumentation

Die Ausgabesprache ist standardmäßig Deutsch; `--lang en` oder `language = "en"` in der Konfiguration schaltet auf Englisch. Die optionale, nur gelesene Konfiguration `~/.config/kiros/config.toml` (Ort überschreibbar mit `KIROS_CONFIG_HOME` oder `XDG_CONFIG_HOME`) kennt `model`, `tools` und `language`; Kommandozeilenoptionen haben Vorrang, unbekannte Schlüssel oder ungültige Werte enden mit Status 2, und eine für Gruppe oder Andere lesbare Datei löst eine Warnung aus.

Das [UI-Schema](docs/UI-SCHEMA.md) beschreibt die verfügbaren Befehle, das Terminalverhalten und die Prüfschritte.

## Lizenz

Netzwerkpunkt Personal Use License 1.0 (siehe [LICENSE](LICENSE)).
