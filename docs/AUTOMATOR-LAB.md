# Automator im isolierten Testbereich

Voraussetzung ist Python ab 3.11 mit SQLite und JSON-Funktionen. Aus dem Quellverzeichnis starten.

```sh
PYTHONPATH=src python3.11 -m kiros.automator
```

Die ausgegebene lokale Adresse im Browser öffnen. Der Server lauscht nur auf 127.0.0.1
an einem zufälligen Port. Strg+C beendet ihn. Der Browser-Testbereich beginnt bei jedem
Start leer. Ausschließlich die eingebauten Testdaten verwenden. Die Seite steuert keine
reale Anwendung. Die Worker-Namen bezeichnen simulierte Endpunkte. Es werden keine
CLI-Prozesse gestartet, Konten geladen, Modellaufrufe ausgelöst oder Daten synchronisiert.

## Erster Durchlauf

1. **Workflows** öffnen und „Abschluss in ThreadDesk ablegen“ wählen.
   In der Mitte zeigt der Graph die Reihenfolge. Die Listenansicht bietet dieselben Aktionen.
   Rechts den Worker wählen. Unter „Hook und Herkunft“ stehen Quelle und Filter.
2. **Vorschau** prüft die Schrittfolge, die Zuordnung und die benötigten Testrechte.
   **Isoliert testen** prüft jede Übergabe, die beobachtete Wirkung und die Antwort.
   Der Prüflauf besitzt eigene Testdaten. Erst danach wird **Aktivieren** verfügbar.
3. **Testereignis auslösen** öffnet den Lauf. **Nächster Schritt** führt genau eine
   Station aus. Nach der ersten Station pausieren und fortsetzen. Nach drei bestätigten
   Stationen stehen ein Eintrag im simulierten Board und die Quittung im Ergebnis.
4. **Duplikat testen** verwendet dieselbe Ereignis-ID. Lauf und Belege bleiben erhalten.
   **Rückfall** stellt im Editor die vorige Zuordnung wieder her. Beim ersten Rückfall
   wird die Vorlage inaktiv. Begonnene Läufe behalten ihren ursprünglichen Plan.
5. Bei **Modellpreise vergleichen** lassen sich die zwei Lesevorgänge vertauschen.
   Der Vergleich bleibt die letzte Station. Eine Rückmeldung vor der Prüfung des
   ThreadDesk-Eintrags scheitert dagegen schon in der Vorschau.

| Vorlage | Übernommener Vertrag als Fixture | Erwartetes Ergebnis |
| --- | --- | --- |
| Abschluss | KiraBridge 0d130090, completion_manager und completion_handoff | Nur gebundener Worker, Eintrag, Rücklesung, ACK |
| GitHub | ThreadDesk 3bbaf5e, github.status als Zuordnungsgrundlage | Fehlgeschlagene Prüfung nur am unveränderten Test-Commit |
| App-Karte | App-Atlas 01c8d0f, verify | Versionsvergleich vor Bestätigung |
| Modellpreise | TollGate 291b28d, hausmeister/pipeline | Änderungen anzeigen, Ausreißer halten, fehlendes Modell markieren |
| Papierkorb | 4AllPass 464e5ad3, cleanup und entries | Nur identische Dublette und bestätigter Widerruf markiert, null Löschungen |

Die Bezüge dokumentieren die Herkunft. Die Fixture-Verträge prüfen Ausschnitte der
Eigentümerfunktionen. Die Preisgrenze im Beispiel ist ein Testwert. Die Zuordnung von
CI-Fehlern und das Markieren im Tresor wirken ausschließlich auf lokale Testobjekte.

## Aufbau und Prüfumfang

- [Catalog](../src/kiros/automator/catalog.py) registriert unveränderliche Skill-,
  Workflow- und Hook-Versionen. Überlappende Regeln, fehlende Fähigkeiten, unklare
  Teamzuordnungen und zyklische Abhängigkeiten blockieren die Freigabe. Für getrennte
  Empfänger unterschiedliche fachliche Ziele verwenden, etwa `inbox/{worker}`.
  Für eine Migration positive und negative Ereignisse an `migrate` übergeben.
  Nur gleichwertige Zuordnungen wechseln. Geänderte Zuordnungen brauchen eine
  neue Prüfung mit der aktuellen Revision.
- [Maintenance](../src/kiros/automator/maintenance.py) schlägt Aktualisierungen aus
  angegebenen Versions-, Dokumentations- und Hilfeverweisen vor. Die Tests verwenden
  synthetische Quellen. Nach drei passenden Ereignissen kann die Pflege eine
  Vorlagenübernahme oder Pause vorschlagen. Eine Prüfung und explizite Übernahme
  bleiben erforderlich. Kataloghistorie und Rückfall sind in dieser Stufe pro Prozess.
- [Engine](../src/kiros/automator/runtime.py) führt das SQLite-Journal. Die Oberfläche
  verwendet eine Datenbank im Speicher. Die Neustarttests öffnen dieselbe temporäre
  Datei erneut. Ursprungs-ID, Quelle und Workspace identifizieren ein Ereignis.
  Eine zweite Belegung mit anderem Inhalt wird abgewiesen. Abhängigkeiten, Reihenfolge,
  Abbruch, laufende Reservierungen und bestätigte Schritte bleiben im Journal.
  Ein unklarer Ausgang hält die Reservierung fest. Nur ein Originalbeleg oder bewiesene
  Wirkungslosigkeit erlaubt die Auflösung. Der Aufrufer muss den alten Schreibanspruch
  vor einem Workerwechsel wirksam beenden und die Freigabe belegen.
- Der Testbereich begrenzt das Projekt auf 100 Testpunkte. Vor jedem nächsten Schritt
  gelten Plankosten, Rechte und eine Frist von standardmäßig 900 Sekunden pro Lauf.
  Bereits laufende Aktionen können nur an ihrer Rückkehrgrenze angehalten werden.
  Externe Budgetdurchsetzung und Prozessabbruch sind hier nicht angeschlossen.
- [Worker](../src/kiros/automator/worker.py) trennt Annahme, Start, Wirkung und
  geprüfte Rückgabe. Die Versionsmatrix enthält nur beobachtete Testfähigkeiten.
  Die Namen der sechs CLI-Varianten belegen keine Live-Kompatibilität.

## Automator-Karte

`GET /api` liefert die Karte `kiros.automator.card.v1`, Vorlagen, Rollenwahl,
aktive Definitionen, Kompatibilitätsnachweise und Laufzustände. Die UI und ein
strukturierter Sprachclient verwenden [Lab.command](../src/kiros/automator/card.py).
Der Testbereich enthält keine Spracherkennung und keinen Modellzugang.
`POST /api` erfordert die genaue lokale Origin und JSON. Einen Lauf über seine ID
adressieren. Für den nächsten Schritt muss der zuletzt gelesene Index mitgegeben werden.

```json
{"action":"preview","template":"finish","worker":"Claude","version":1}
```

Für den Test und die Aktivierung dieselbe Auswahl mit `test` und `activate` senden.
Die neue Vorlagenrevision zurücklesen. `trigger` erzeugt ein Testereignis. Eine
stabile `event_id` erlaubt die Prüfung einer mehrfach eingegangenen Meldung.
Bei einer veralteten Ansicht zuerst neu lesen. Keine automatische Wiederholung.
Die Laborkarte ist auf die fünf freigegebenen Vorlagen beschränkt. Weitere Adapter,
Mehrfachzuordnungen, Wiederaufnahme und Versionspflege werden über die isolierten
Python-Verträge getestet.

## Reproduzierbare Prüfung

```sh
PYTHONPATH=src python3.11 -m unittest discover -s tests/automator -v
PYTHONPATH=src python3.11 tests/automator/browser.py
```

Für den zweiten Befehl müssen Node.js, das Modul Playwright und Chromium bereits
verfügbar sein. Der Test startet einen eigenen lokalen Server und schließt ihn wieder.
Der [separate GitHub-Test](../.github/workflows/automator-lab.yml) führt beide
Prüfungen nur auf dem isolierten Zweig durch. Er baut kein KirOS-Paket und startet
keine Veröffentlichung. Die normale KirOS-Regressionsprüfung benötigt den in
pyproject.toml festgelegten KiraBridge-Quellstand.

Eine spätere produktive Anbindung erfordert gesonderte Freigabe. Vor dem Umschalten
müssen die aktiven Originalauslöser, Sitzungs- und Rechtebindung, die realen
Rückwege sowie die unabhängigen TollGate- und Authority-Belege geprüft werden.
AutoNext bleibt entfernt. Workplan-Loop, Team-Fortsetzung und bestehende Timer
werden im Labor weder aktiviert noch ersetzt.

## Prüfprotokoll vom 27. Dezember 2026

Geprüfter Modulstand `8c923e45` im separaten Worktree auf macOS mit Python 3.11.
Der reguläre Testsatz lief mit den Quellen des in KirOS festgelegten KiraBridge-Commits
`e39b14aca6d06730c49c42bc8a9c96649d94c6cf` auf dem Python-Suchpfad.
Die vorgefundene virtuelle Umgebung allein enthielt kein `kirabridge.session_identity`.

| Prüfung | Beobachtung |
| --- | --- |
| Python-Gesamttest | 331 Tests und 18 Untertests bestanden, darin 39 Automator-Tests |
| Getrennte Standardbibliothek-Suite | 39 Tests bestanden, ohne laufende Family-Dienste als Voraussetzung |
| Chromium | 1366 × 880 und 375 × 790, alle sechs Ansichten ohne horizontales Überlaufen in der schmalen Prüfung |
| Zwei Browserkontexte | Veralteter Schritt mit HTTP 400 abgewiesen, kein zusätzlicher Schritt ausgelöst |
| Wiederzustellung | Ein abgeschlossener Lauf, dieselben drei Belege, keine zweite Ablage |
| Abbruch und Rückfall | Zweiter Lauf gestoppt, vorherige inaktive Zuordnung wiederhergestellt |
| Reihenfolge | Verfrühte Bestätigung abgewiesen, Tausch der beiden Preis-Leseschritte zugelassen |
| Codequalität | Ruff-Prüfung und Formatprüfung bestanden |

Die Browserprüfung verwendet zwei getrennte Kontexte auf derselben lokalen Testinstanz.
Die Neustartprüfung betrifft das SQLite-Journal und die simulierte Übernahme. Sie
belegt keine Wiederherstellung produktiver Prozesse. Der erste GitHub-Lauf bestand
die Python-Tests. Für den Browser benötigt die festgelegte Playwright-Version ein
unterstütztes Runner-Abbild. Der Workflow verwendet dafür Ubuntu 24.04.
