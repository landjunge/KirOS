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

KirOS ist eine Agenten-CLI fürs Terminal mit eigenem Quellcode-Repository. KiraBridge-Entwicklungspakete enthalten bereits die KirOS-CLI. Die gebündelte CLI wurde lokal auf macOS Intel geprüft. KirOS ist hier als Quellcode verfügbar. Ein eigener öffentlicher Installer steht noch aus. [KiraBridge-Paketierung im Quellcode](https://github.com/landjunge/KiraBridge/blob/9a12cfb4dac24fb55d0bb74f952574ee365459f7/scripts/build_release.py#L144)

> Der CLI-Kern (S2–S6) und die Worker- und Koordinatorfunktionen (K1) sind in `main` verfügbar. Die grafische Integration in die Family-App steht aus.

## Richtung (beschlossen am 26. November 2026)

- Zuerst eine klassische CLI im Terminal: Prompteingabe, direkte OpenRouter- und DeepSeek-API-Anbindung (DeepSeek zunächst über das OpenRouter-Guthaben), Modellauswahl, Agentenfunktionen (Dateien, Befehle, mehrstufige Aufgaben).
- API-Schlüssel kommen aus 4AllPass (mit Freigabe des Nutzers); Budgets je Schlüssel über TollGate.
- Native MCP- und ACP-Schnittstellen, Rollenverwaltung, Nachrichtenkanal und Completion-Hooks, damit KirOS neben Codex, Claude und Qwen Worker oder Koordinator sein kann.
- Erst danach: grafische Integration in die gemeinsame Family-App (Tabs, Sidebars, Medienvorschau).

## CLI-Vorschau

Die erste Implementierung ergänzt einen Einzelprompt-Befehl und eine REPL im Arbeitsspeicher:

```sh
uv sync --locked
uv run kiros
uv run kiros "Erkläre diesen Fehler"
uv run kiros models
uv run kiros models sync
uv run kiros key status
uv run kiros --model nvidia/nemotron-3-ultra-550b-a55b:free "Fasse diesen Text zusammen"
uv run kiros --model deepseek/deepseek-v4.1-flash --allow-paid --max-cost 0.10 "Erkläre diesen Fehler"
uv run kiros --tools --model particle-ai/particle-1:free "Lies README.md und korrigiere den Tippfehler"
```

Die REPL unterstützt `/model [ID]`, `/cost`, `/tools on|off`, `/send`, `/inbox`, `/acp`, `/new`, `/help` und `/quit`. Strg-C bricht eine laufende Anfrage ab und kehrt zum Prompt zurück; Strg-C am leeren Prompt oder Strg-D beendet. Im Einzelprompt-Modus endet Strg-C mit Status 130. Sie nutzt den gepinnten KiraBridge-OpenRouter-Adapter und die geschlossene Modellliste. Standard sind kostenlose Modelle. Bezahlte Nutzung braucht sowohl `--allow-paid` als auch eine positive Sitzungsobergrenze mit `--max-cost`. `kiros models sync` gleicht die gepinnte Liste ohne Schlüssel mit dem öffentlichen OpenRouter-Modellkatalog ab: fehlende Modelle, kostenlose Modelle, die jetzt Geld kosten, ein bezahlter Preis über der freigegebenen Grenze, geänderte Werkzeugfähigkeit und bis zu 10 kostenlose werkzeugfähige Modelle, die nicht gepinnt sind. Er ändert nichts; die Liste bleibt in KiraBridge gepinnt, und eine Änderung braucht deine ausdrückliche Freigabe. Status 0 heißt, jedes gepinnte Modell ist in Ordnung, 1 ein Problem, 2 der Katalog war nicht erreichbar. `kiros key status` zeigt jede Schlüsselquelle und welche eine Sitzung nutzen würde. Der Schlüssel kommt vom 4AllPass-Broker (mit `FOURALLPASS_BROKER_TOKEN`), danach aus dem Keychain-Eintrag `KiraBridge.OpenRouter`, danach aus OpenCode `auth.json`; siehe [docs/BROKER.md](docs/BROKER.md). Schlüsselwerte bleiben im Speicher und erscheinen weder als Kommandozeilenargument noch in der Umgebung oder Ausgabe.

Die Ausgabesprache ist standardmäßig Deutsch; `--lang en` oder `language = "en"` in der Konfiguration schaltet auf Englisch. Die optionale, nur gelesene Konfiguration `~/.config/kiros/config.toml` (Ort überschreibbar mit `KIROS_CONFIG_HOME` oder `XDG_CONFIG_HOME`) kennt `default_model`, `max_cost`, `allow_paid`, `language`, `history` und `tools`; Kommandozeilenoptionen haben Vorrang, unbekannte Schlüssel oder ungültige Werte enden mit Status 2, und eine für Gruppe oder Andere lesbare Datei löst eine Warnung aus. Jede Sitzung wird unter `~/.local/state/kiros/` protokolliert (`XDG_STATE_HOME`; Verzeichnis 0700, Dateien 0600, eine JSONL-Datei je Sitzung), Geheimnismuster werden durch `[REDACTED]` ersetzt; abschaltbar mit `--no-history` oder `history = false`. Ist ein kostenloses Modell ausgelastet, weicht die Anfrage auf die anderen gepinnten kostenlosen Modelle aus; bezahlte Modelle haben nie einen Rückfall. Antworten werden nicht gestreamt: der gepinnte KiraBridge-Adapter sendet Anfragen ohne Streaming.

Agenten-Werkzeuge sind standardmäßig aus. `--tools`, `tools = true` in der Konfiguration oder `/tools on` schalten sie für die werkzeugfähigen Modelle ein (`kiros models` markiert sie; das Standardmodell `particle-ai/particle-1:free` gehört dazu). Ist beim Einschalten ein kostenloses Modell ohne Werkzeuge gewählt, wechselt KirOS mit einem Hinweis auf das Standardmodell. Ein mit `--model` oder `/model` ausdrücklich gewähltes Modell ohne Werkzeuge wird abgelehnt, bezahlte Modelle werden nie getauscht. Das Modell kann dann im aktuellen Arbeitsverzeichnis Verzeichnisse auflisten, Dateien lesen und Text suchen; Pfade, die es verlassen, auch über symbolische Links, werden abgewiesen. Jedes Schreiben oder Ändern einer Datei zeigt Pfad und vollständigen Diff, jeder Befehl die vollständige Befehlszeile, und beides läuft erst nach `j` an der Abfrage `[j/N]`. Bei umgeleiteter Eingabe kann KirOS nicht fragen; Schreiben und Befehle werden dann abgelehnt, außer mit `--auto-approve`, das jedes Schreiben und jeden Befehl ohne Rückfrage freigibt. Ein abgelehnter Aufruf führt nichts aus; das Modell erhält eine Ablehnung. Befehle laufen mit minimaler Umgebung (keine Schlüssel, Tokens oder andere geheim wirkende Variablen), 60 Sekunden Zeitlimit und begrenzter Ausgabe. Dateiinhalte und Befehlsausgaben, die Werkzeuge liefern, gehen an den Modellanbieter. Jeder Werkzeugaufruf erscheint als eine Zeile (`» read_file README.md`) auf stderr und steht im Sitzungsverlauf. Die Grenzen setzt der Werkzeugkreis von KiraBridge: höchstens 16 Werkzeuge, begrenzte Werkzeug- und Ergebnisgrößen, 8 Modellzüge und 16 Werkzeugaufrufe je Prompt; bei bezahlten Modellen reserviert jeder Werkzeugzug seine Kostenobergrenze gegen die Sitzungsobergrenze.

## Worker und Koordinator (K1)

KirOS arbeitet in KiraBridge neben Codex, Claude und Qwen, als Worker oder als Koordinator. Es nutzt dafür die Bausteine von KiraBridge über die Fassade `kirabridge.kiros_api`; es gibt keinen eigenen Daemon und keinen eigenen Nachrichtenspeicher.

```sh
echo "Fasse die offenen Punkte zusammen" | kiros worker --json
kiros team send TEAM coordinator "Stand: erledigt" --kind result
kiros team inbox [TEAM]
kiros mcp tools
kiros mcp call team_work_create '{"request": {...}}'
kiros acp qwen "Prüfe diesen Diff"
kiros acp claude
```

- **Worker:** Die KiraBridge-Agentenart `kiros` startet je Auftrag ein `kiros worker --json`, den Prompt über stdin. KirOS gibt JSON-Zeilen aus (eine Zeile `started`, dann genau eine Zeile `result`). Rolle und Rechte kommen aus KiraBridge: Werkzeuge (`--tools --auto-approve`) gibt es nur, wenn Core dem Auftrag `local_tools` erlaubt hat; sonst läuft er nur mit Text. Mit Werkzeugen läuft ein kostenloses Modell ohne Werkzeuge auf dem Standardmodell; die Zeile `result` nennt das verwendete Modell. Mit `--board BRETT --order-entry EINTRAG` schreibt KirOS das Ergebnis zusätzlich über den Completion-Hook von KiraBridge auf das ThreadDesk-Brett, liest es zurück und bestätigt es. Der Hook weist Text ab, der wie ein Zugangsschlüssel aussieht. Der Worker führt keinen Verlauf.
- **Teamkanal und MCP:** `kiros team send/inbox`, die REPL-Befehle `/send` und `/inbox` und `kiros mcp tools/call` nutzen dieselbe angemeldete Verbindung zum lokalen KiraBridge-Dienst wie `kirabridge team` (`--principal`, Standard `local`; `--bridge-config`). Als Koordinator vergibt KirOS Arbeit an Worker mit dem Dienst-Werkzeug `team_work_create`.
- **ACP:** `kiros acp qwen|claude|codex [PROMPT]` steuert einen installierten ACP-Agenten über den `ACPClient` von KiraBridge: ein Prozess und eine Sitzung, ein Zug je Prompt oder Eingabezeile, `/quit` beendet. Bittet der Agent um Erlaubnis für eines seiner eigenen Werkzeuge, zeigt KirOS Agent, Werkzeugtitel, Art, Pfade und die Roheingabe (Steuerzeichen maskiert, begrenzt) und fragt `[j/N]` wie bei den eigenen Werkzeugen; `j` erlaubt genau diesen einen Aufruf (`allow_once`), alles andere, Strg-D oder Strg-C lehnt ihn ab (`reject_once`). KirOS wählt nie „immer erlauben“, jede Anfrage wird also erneut gestellt; eine Anfrage ohne einmalige Erlaubnis-Option wird abgelehnt. Bei umgeleiteter Eingabe wird jede Anfrage abgelehnt, außer mit `kiros acp ... --auto-approve`. Jede Entscheidung steht als eine Zeile auf stderr (`» acp qwen TITEL (freigegeben)`). KirOS kann nur Anfragen beantworten, die der Agent stellt, und die Voreinstellungen der Agenten geben selbst frei. Deshalb startet KirOS `qwen` mit `--approval-mode default` und schaltet vor dem ersten Prompt jeden bekannten Agenten in seinen fragenden Sitzungsmodus (`qwen` und `claude`: `default`, `codex`: `read-only`); ein Agent ohne diesen Modus wird abgelehnt. Ein als Pfad angegebener Agent behält seinen eigenen Modus. Der Agent arbeitet im aktuellen Verzeichnis mit seinen eigenen Werkzeugen und minimaler Umgebung; eigenen Datei- oder Terminalzugriff bietet KirOS ihm nicht an. Die Bedenkzeit zählt zum Zug-Timeout. Zeitüberschreitung oder Verbindungsabbruch beenden die Sitzung mit unbekanntem Ausgang; nichts wird wiederholt. `/acp AGENT PROMPT` in der REPL führt einen Zug aus. Die Startprogramme müssen im `PATH` liegen: `qwen` (Qwen Code), `claude-agent-acp` (npm `@agentclientprotocol/claude-agent-acp`) und `codex-acp` (npm `@agentclientprotocol/codex-acp`); sie nutzen die vorhandenen Anmeldungen der Agenten.

Das [UI-Schema](docs/UI-SCHEMA.md) beschreibt die verfügbaren Befehle, das Terminalverhalten und die Prüfschritte.

## Lizenz

Netzwerkpunkt Personal Use License 1.0 (siehe [LICENSE](LICENSE)).
