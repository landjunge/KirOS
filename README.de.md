<!-- readme-header-v1: Kopf nach ThreadDesk docs/contracts/readme-header-v1.md. Nicht von Hand umgestalten; scripts/readme_header.py apply/check verwenden. -->

[English](README.md) · **Deutsch**

<p align="center">
  <img src="assets/readme/normalized/KirOS-large.svg" alt="KirOS" width="256" height="256">
</p>

<p align="center">
  <a href="https://github.com/landjunge/KiraBridge/blob/main/README.de.md" title="KiraBridge"><img src="assets/readme/normalized/KiraBridge-small.svg" alt="KiraBridge" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/ThreadDesk#readme" title="ThreadDesk"><img src="assets/readme/normalized/ThreadDesk-small.svg" alt="ThreadDesk" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/4AllPass#readme" title="4AllPass"><img src="assets/readme/normalized/4AllPass-small.svg" alt="4AllPass" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/TollGate/blob/main/README.de.md" title="TollGate"><img src="assets/readme/normalized/TollGate-small.svg" alt="TollGate" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/AgentAuthority#readme" title="Agent Authority"><img src="assets/readme/normalized/Agent-Authority-small.svg" alt="Agent Authority" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/BlockDesign#readme" title="BlockDesign"><img src="assets/readme/normalized/BlockDesign-small.svg" alt="BlockDesign" width="48" height="48"></a>
</p>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/design/wordmarks/KirOS-dark.svg"><img src="assets/design/wordmarks/KirOS-light.svg" alt="KirOS" width="160"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <a href="https://github.com/landjunge/KirOS/archive/refs/heads/main.zip" title="KirOS-main.zip herunterladen / download"><img src="assets/readme/download-source.svg" alt="Download Quellcode / Source ZIP · 0.1.0" width="190" height="52"></a>
</p>
<!-- AUTO-DOWNLOADS:END -->

## Nutzen

KirOS ist der Terminal-Chat der Werkzeugfamilie. Sende eine einzelne Frage oder starte ein Gespräch mit einem KiraBridge-Agenten. Über dieselbe Verbindung erreichst du deinen Teamkanal und freigegebene MCP-Werkzeuge.

## Funktionen

| Stand | Was du nutzen kannst |
| --- | --- |
| Im Quellcode verfügbar | Einzelne Fragen und interaktiver Chat, Agentenwahl, gemeldete Sitzungskosten und Ausgabe auf Deutsch oder Englisch. |
| Setzt KiraBridge voraus | Jede Anfrage läuft über den lokalen KiraBridge-Dienst. Er stellt Agenten, Modelle, Werkzeuge und Freigaben bereit und fragt vor dem Start TollGate ab. |
| Mit einem früheren Entwicklungspaket geprüft | Der gebündelte KirOS-Stand `3078399` lief auf macOS Intel. Die aktuelle Bündelung folgt dem in KiraBridge hinterlegten KirOS-Quellstand. |

## Downloads

Nutze das Quellcode-ZIP oben. Ein eigener öffentlicher KirOS-Installer steht noch aus. [KiraBridge-Paketierung im Quellcode](https://github.com/landjunge/KiraBridge/blob/9a12cfb4dac24fb55d0bb74f952574ee365459f7/scripts/build_release.py#L144)

## Installation

Installiere Python ab 3.11 und uv. Öffne den entpackten Quellcode-Ordner und installiere die Abhängigkeiten aus der Lockdatei. Chat, Team-Befehle und MCP-Werkzeuge brauchen eine angemeldete Verbindung zum lokalen KiraBridge-Dienst.

```sh
uv sync --locked
uv run kiros
uv run kiros "Erkläre diesen Fehler"
uv run kiros --agent qwen "Prüfe diesen Diff"
uv run kiros agents
uv run kiros team send TEAM codex "Status: erledigt" --kind result
uv run kiros team inbox [TEAM]
uv run kiros mcp tools
```

Jeder Prompt wird ein Auftrag `agent.execute` für den gewählten Agenten (Standard `openrouter`; `--agent`, `agent = "..."` in der Konfiguration oder `/agent NAME`). KirOS wartet, bis der Auftrag endet, und zeigt die Antwort und eine Fußzeile mit Agent, Modell, Tokens, gemeldeten Kosten und der Entscheidung von TollGate. Braucht ein Auftrag eine Freigabe, zeigt KirOS den lokalen Freigabe-Link. Strg-C beendet das Warten; ein schon angenommener Auftrag läuft in KiraBridge weiter und wird nie doppelt gesendet. `kiros agents` listet die Agenten, die KiraBridge meldet, und markiert die, die dieser Prinzipal nicht nutzen darf.

Die REPL unterstützt `/agent [NAME]`, `/cost`, `/new`, `/send`, `/inbox`, `/help` und `/quit`. Der Gesprächskontext (die letzten 8 Züge) geht mit jedem Prompt mit; ein Agentenwechsel löscht ihn. KirOS schreibt keine Dateien.

`kiros team send/inbox`, `/send`, `/inbox`, `kiros agents` und `kiros mcp tools/call` nutzen dieselbe angemeldete Verbindung zum lokalen KiraBridge-Dienst wie `kirabridge team` (`--principal`, Standard `local`; `--bridge-config`).

## Dokumentation

Die Ausgabesprache ist standardmäßig Deutsch; `--lang en` oder `language = "en"` in der Konfiguration schaltet auf Englisch. Die optionale, nur gelesene Konfiguration `~/.config/kiros/config.toml` (Ort überschreibbar mit `KIROS_CONFIG_HOME` oder `XDG_CONFIG_HOME`) kennt `agent` und `language`; Kommandozeilenoptionen haben Vorrang, unbekannte Schlüssel oder ungültige Werte enden mit Status 2, und eine für Gruppe oder Andere lesbare Datei löst eine Warnung aus.

Das [UI-Schema](docs/UI-SCHEMA.md) beschreibt die verfügbaren Befehle, das Terminalverhalten und die Prüfschritte.

## Lizenz

Netzwerkpunkt Personal Use License 1.0 (siehe [LICENSE](LICENSE)).
