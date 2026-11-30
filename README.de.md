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

KirOS ist der Terminal-Chat der Werkzeugfamilie. Stelle eine einzelne
Textfrage oder starte eine interaktive Sitzung mit einem OpenRouter-Modell
deiner Wahl und Kostenanzeige im Terminal. Mit einer eingerichteten
KiraBridge-Verbindung kannst du dein Team verfolgen und vom Dienst
freigegebene Werkzeuge aufrufen.

> KirOS ist der Terminal-Chat der Werkzeugfamilie. Es baut nichts nach, was die anderen Werkzeuge schon können: Agenten und Teamkanal kommen von KiraBridge, Budgets, Limits und Modellliste künftig von TollGate, Schlüssel von 4AllPass.

## Funktionen

| Stand | Was du nutzen kannst |
| --- | --- |
| Im Quellstand verfügbar | Terminal-Chat, Modellwahl, Kosten je Sitzung und deutsche oder englische Ausgabe. Team- und MCP-Befehle nutzen eine eingerichtete KiraBridge-Verbindung und deren Freigaben. |
| Experimentell | Eine frühere, in KiraBridge-Entwicklungspaketen gebündelte KirOS-CLI wurde auf macOS Intel geprüft. Die Bündelung folgt dem eigenen KirOS-Quellstand-Pin von KiraBridge. |
| Geplant | TollGate übernimmt Budgets, Nutzungslimits, Modelllisten und Anbieteraufrufe, sobald sein Gateway lokal verfügbar ist. |

Agenten, Werkzeuge und Freigaben liegen bei KiraBridge. Die aktuelle CLI
enthält den Terminal-Chat und Client-Befehle für KiraBridge. Der frühere
ACP-Client, Worker-Modus, eigene Werkzeuge, Modellabgleich und Sitzungsverlauf
wurden aus dem eigenständigen Quellstand entfernt. [Aktueller CLI-Vertrag](docs/UI-SCHEMA.md) ·
[Änderung des Funktionsumfangs](https://github.com/landjunge/KirOS/pull/17)

- **KirOS:** Chat im Terminal mit einem kostenlosen oder einem freigegebenen bezahlten OpenRouter-Modell, Kostenanzeige je Sitzung, Deutsch oder Englisch.
- **KiraBridge:** Agenten (Claude, Codex, Qwen, OpenRouter und weitere), ihre Werkzeuge und Freigaben, der Teamkanal. KirOS schreibt und liest dort Nachrichten; Agenten und Werkzeuge bleiben bei KiraBridge.
- **TollGate:** Nutzungslimits, Budgets, Modellliste und der Anbieteraufruf. KirOS leitet seine Modellaufrufe über das TollGate-Gateway, sobald es lokal läuft; bis dahin ruft KirOS OpenRouter über den Adapter von KiraBridge auf und behält seine Obergrenze je Sitzung.
- **4AllPass:** Zugangsdaten. 4AllPass gibt Programmen keine Schlüssel heraus; mit TollGate braucht KirOS keinen eigenen Schlüssel.

## Downloads

KirOS ist eine Agenten-CLI fürs Terminal mit eigenem Quellcode-Repository. KiraBridge-Entwicklungspakete enthalten bereits die KirOS-CLI. Der frühere gebündelte Stand `3078399` wurde lokal auf macOS Intel geprüft. Dieser Test fand vor KirOS #17 statt. KirOS ist hier als Quellcode verfügbar. Ein eigener öffentlicher Installer steht noch aus. [KiraBridge-Paketierung im Quellcode](https://github.com/landjunge/KiraBridge/blob/9a12cfb4dac24fb55d0bb74f952574ee365459f7/scripts/build_release.py#L144)

## Installation

Für den Start aus dem Quellcode brauchst du Python ab 3.11 und uv. Öffne den
entpackten Quellcode-Ordner und installiere die Abhängigkeiten aus der
Lockdatei. Starte den Chat oder nutze die folgenden Befehle.

```sh
uv sync --locked
uv run kiros
uv run kiros "Erkläre diesen Fehler"
uv run kiros models
uv run kiros key status
uv run kiros --model nvidia/nemotron-3-ultra-550b-a55b:free "Fasse diesen Text zusammen"
uv run kiros --model deepseek/deepseek-v4.1-flash --allow-paid --max-cost 0.10 "Erkläre diesen Fehler"
uv run kiros team send TEAM codex "Status: erledigt" --kind result
uv run kiros team inbox [TEAM]
uv run kiros mcp tools
```

Die REPL unterstützt `/model [ID]`, `/cost`, `/send`, `/inbox`, `/new`, `/help` und `/quit`. Strg-C bricht eine laufende Anfrage ab und kehrt zum Prompt zurück; Strg-C am leeren Prompt oder Strg-D beendet. Im Einzelprompt-Modus endet Strg-C mit Status 130. Standard sind kostenlose Modelle; ist eines ausgelastet, weicht die Anfrage auf die anderen kostenlosen Modelle aus, bezahlte Modelle haben nie einen Rückfall. Bezahlte Nutzung braucht sowohl `--allow-paid` als auch eine positive Sitzungsobergrenze mit `--max-cost`. Antworten sind reiner Text und werden nicht gestreamt. KirOS schreibt keine Dateien: Es gibt keinen Sitzungsverlauf, und Ergebnisse von Agentenarbeit gehören über KiraBridge nach ThreadDesk.

`kiros key status` zeigt jede Schlüsselquelle und welche eine Sitzung nutzen würde: den 4AllPass-Broker (mit `FOURALLPASS_BROKER_TOKEN`), den Keychain-Eintrag `KiraBridge.OpenRouter`, danach OpenCode `auth.json`; siehe [docs/BROKER.md](docs/BROKER.md). Schlüsselwerte bleiben im Speicher und erscheinen weder als Kommandozeilenargument noch in der Umgebung oder Ausgabe.

`kiros team send/inbox`, `/send`, `/inbox` und `kiros mcp tools/call` nutzen dieselbe angemeldete Verbindung zum lokalen KiraBridge-Dienst wie `kirabridge team` (`--principal`, Standard `local`; `--bridge-config`). Arbeit für Claude, Codex, Qwen oder einen anderen Agenten geht an KiraBridge, zum Beispiel mit dem Dienst-Werkzeug `team_work_create`.

## Dokumentation

Die Ausgabesprache ist standardmäßig Deutsch; `--lang en` oder `language = "en"` in der Konfiguration schaltet auf Englisch. Die optionale, nur gelesene Konfiguration `~/.config/kiros/config.toml` (Ort überschreibbar mit `KIROS_CONFIG_HOME` oder `XDG_CONFIG_HOME`) kennt `default_model`, `max_cost`, `allow_paid` und `language`; Kommandozeilenoptionen haben Vorrang, unbekannte Schlüssel oder ungültige Werte enden mit Status 2, und eine für Gruppe oder Andere lesbare Datei löst eine Warnung aus.

Das [UI-Schema](docs/UI-SCHEMA.md) beschreibt die verfügbaren Befehle, das Terminalverhalten und die Prüfschritte.

[CLI und Prüfschritte](docs/UI-SCHEMA.md) · [Zugangsdaten](docs/BROKER.md) · [Entwicklungsgeschichte und Entwurf](docs/SPEC.md)

## Lizenz

Netzwerkpunkt Personal Use License 1.0 (siehe [LICENSE](LICENSE)).