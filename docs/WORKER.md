# KirOS als Worker

## Ein Auftrag in mehreren Schritten

Diese Befehle gelten für den Entwicklungsstand. Verwende im KirOS-Terminal
`/doctor` und `/task`, wenn du die bereits angemeldete Sitzung nutzen willst.

```sh
kiros doctor
kiros task preview bericht --instructions-file auftrag.txt --step 'Prüfe die Aussagen und markiere offene Fragen.'
kiros task run bericht --instructions-file auftrag.txt --step 'Prüfe die Aussagen und markiere offene Fragen.' --jsonl
kiros task status bericht
kiros task extend bericht --step 'Formuliere daraus eine kurze Übergabe.'
```

Die Vorschau liest die angegebene Datei lokal. Erst `run` übergibt den Text
an das gewählte Modell. Dafür können Kosten anfallen. Verwende keine
Zugangsdaten als Auftragstext. Dateizugriff erfordert ein explizites
`--allow-tool file.read` oder eine andere freigegebene Operation. Ein
erfolgreicher Modellaufruf belegt noch keine fachliche Abnahme.

## Nach einer Unterbrechung

```sh
kiros task list
kiros task log bericht --json
kiros task status bericht --watch
kiros task resume bericht
```

Bleib im ursprünglichen Projektordner und verwende denselben Bridge-Zugang.
Bei benannten Sitzungen muss auch die authentifizierte Sitzung übereinstimmen.
Ein zweiter Prozess kann den Fortschritt lesen. Nur ein Prozess führt die
Schritte aus. Der lokale Verlauf rekonstruiert die letzten acht Dialogpaare.

Vor dem Versand schreibt KirOS die Task-ID dauerhaft auf die Festplatte.
Ein Prozessabbruch zwischen dieser Sicherung und der Antwort hinterlässt
`uncertain`. KirOS fragt beim Fortsetzen ausschließlich die gespeicherte ID
ab. Bei fehlendem Beleg bleibt der Ausgang offen. Prüfe die ID in KiraBridge,
bevor du über einen neuen Auftrag entscheidest. Ein neuer Name wäre ein
eigener Auftrag. Bei `approval` zuerst in KiraBridge freigeben. Bei
`blocked`, `failed` oder `cancelled` endet die automatische Kette.

Die privaten JSON-Dateien enthalten Eingaben, Antworten und Prüfdaten im
Klartext unter `$XDG_STATE_HOME/kiros/worker`, sonst unter
`~/.local/state/kiros/worker` (Ordner 0700, Dateien 0600). Bewahre die
Originale auf, solange eine Ausführung offen ist. Änderungen am Verlauf
können die Zuordnung zu den Originalaufträgen zerstören.

## Kosten und Budget

- `--stop-usd 0.05` prüft die gemeldete Summe vor jedem weiteren Schritt.
  Ein einzelner Schritt kann die Schwelle überschreiten. Bei fehlendem
  Kostenbeleg bleibt der nächste Schritt gesperrt. Bei bekannter Summe kann
  `kiros task resume bericht --stop-usd 0.08` die lokale Schwelle anheben.
- `kiros doctor --worker-budget WORKSPACE_UUID MEMBER_UUID` fragt das
  gebundene TollGate-Budget über RC101 ab. Dieselbe Option bei `task run`
  liest den angegebenen Budgetstand auch nach Schritten. Die Angaben sind
  Mikro-USD. Eine Million Mikro-USD entspricht einem USD. Die Abfrage
  ändert keine Zuteilung und weist dem Auftrag keinen anderen Zahler zu.
- Bei `paused` erst das Budget in TollGate prüfen. Danach bestätigt
  `kiros task resume bericht --continue-budget` ausschließlich die zuletzt
  protokollierte, weiterhin aktive Pause der Original-Sitzung.
- Unbekannte Werte erscheinen als `?` oder `null`. Tokenzahlen stammen aus
  der gelieferten Provider-Evidenz. Bei mehreren Modellaufrufen in einem
  Schritt kann RC101 nur die Token des letzten Aufrufs melden.

## Übergabe

```sh
kiros task handoff bericht --team redaktion --to codex --to-session 'codex#3' --note 'Prüfe die beiden offenen Quellen.'
kiros task receipt bericht
```

Der erste Befehl zeigt die Vorschau. Füge ihm bewusst `--send` hinzu, um
den Auftrag einmal zu übergeben. Wähle dafür die tatsächliche Identität und
Sitzung. Ohne Sitzungsangabe geht der Auftrag an das angegebene Teammitglied.
Übertragen werden Auftragskennung, Zustand, Schrittzahl und dein Übergabetext.
Ergänze benötigte Quellen oder Ergebnisse ausdrücklich im Text. Der zweite
Befehl liest nach dem Versand den Stand zurück. Eine Zuweisung belegt weder
Arbeitsbeginn noch Abschluss. Bei unklarem Ausgang prüfe den vorhandenen
TeamWork-Eintrag, statt die Übergabe zu wiederholen.

## Verification

Run `python -m pytest -q tests/test_worker.py tests/test_worker_e2e.py` in
the provisioned development environment. The end-to-end fixture uses a real
CLI subprocess and local MCP HTTP transport. It kills the client after
admission, checks the durable IDs, and verifies that the second process
observes the first result and submits only the next step. Provider responses
are synthetic. No external model, production session or billing is required.

## Modellwahl prüfen

```sh
kiros doctor --api openrouter --model particle-ai/particle-1:free --allow-tool file.read --json
kiros doctor --api openrouter --model nvidia/nemotron-3-ultra-550b-a55b:free --json
```

Die Beispiele stammen aus TollGate-Revision 17. Prüfe die aktuellen Namen
mit `/model` und wähle mit `/model ID`. Bei `worker.vault` fehlt ein eigener
geschützter Zugang für die CLI. Eine erfolgreiche Auswahl erlaubt noch keinen
Versand. Die Tagesfreigabe des Hausmeisters gilt ausschließlich für dessen
festgelegte Aufgabe. Die lokale Gegenprüfung bei veraltetem Katalog verändert
weder Sitzungsrechte noch die laufende KiraBridge.
