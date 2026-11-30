# KirOS

[English](README.md) | **Deutsch**

KirOS ist eine Agenten-CLI fürs Terminal mit eigenem Quellcode-Repository. Die Auslieferung über den Desktop-Installer von KiraBridge ist geplant.

> Die erste S2/S3-CLI und ihre Mock-Tests sind in `main` verfügbar. Die Desktop-Integration steht aus.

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
uv run kiros key status
uv run kiros --model nvidia/nemotron-3-ultra-550b-a55b:free "Fasse diesen Text zusammen"
uv run kiros --model deepseek/deepseek-v4.1-flash --allow-paid --max-cost 0.10 "Erkläre diesen Fehler"
```

Die REPL unterstützt `/model [ID]`, `/cost`, `/new`, `/help` und `/quit`. Strg-C bricht eine laufende Anfrage ab und kehrt zum Prompt zurück; Strg-C am leeren Prompt oder Strg-D beendet. Im Einzelprompt-Modus endet Strg-C mit Status 130. Sie nutzt den gepinnten KiraBridge-OpenRouter-Adapter und die geschlossene Modellliste. Standard sind kostenlose Modelle. Bezahlte Nutzung braucht sowohl `--allow-paid` als auch eine positive Sitzungsobergrenze mit `--max-cost`. `kiros key status` zeigt jede Schlüsselquelle und welche eine Sitzung nutzen würde. Der Schlüssel kommt vom 4AllPass-Broker (mit `FOURALLPASS_BROKER_TOKEN`), danach aus dem Keychain-Eintrag `KiraBridge.OpenRouter`, danach aus OpenCode `auth.json`; siehe [docs/BROKER.md](docs/BROKER.md). Schlüsselwerte bleiben im Speicher und erscheinen weder als Kommandozeilenargument noch in der Umgebung oder Ausgabe.

Die Ausgabesprache ist standardmäßig Deutsch; `--lang en` oder `language = "en"` in der Konfiguration schaltet auf Englisch. Die optionale, nur gelesene Konfiguration `~/.config/kiros/config.toml` (Ort überschreibbar mit `KIROS_CONFIG_HOME` oder `XDG_CONFIG_HOME`) kennt `default_model`, `max_cost`, `allow_paid`, `language` und `history`; Kommandozeilenoptionen haben Vorrang, unbekannte Schlüssel oder ungültige Werte enden mit Status 2, und eine für Gruppe oder Andere lesbare Datei löst eine Warnung aus. Jede Sitzung wird unter `~/.local/state/kiros/` protokolliert (`XDG_STATE_HOME`; Verzeichnis 0700, Dateien 0600, eine JSONL-Datei je Sitzung), Geheimnismuster werden durch `[REDACTED]` ersetzt; abschaltbar mit `--no-history` oder `history = false`. Ist ein kostenloses Modell ausgelastet, weicht die Anfrage auf die anderen gepinnten kostenlosen Modelle aus; bezahlte Modelle haben nie einen Rückfall. Antworten werden nicht gestreamt: der gepinnte KiraBridge-Adapter sendet Anfragen ohne Streaming.

Das [UI-Schema](docs/UI-SCHEMA.md) beschreibt die verfügbaren Befehle, das Terminalverhalten und die Prüfschritte.

Die Planung liegt im ThreadDesk-Thread „KirOS Arbeiten“. Entscheidungen für die Produktfamilie stehen im Big Plan.

## Lizenz

Netzwerkpunkt Personal Use License 1.0 (siehe `LICENSE`).
