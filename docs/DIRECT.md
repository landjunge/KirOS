# KirOS-Worker mit ThreadDesk

## Einstieg

Die Befehle verwenden das lokale KirOS-Workspace-Dokument, die vorhandene
PTY-Registry, das private Worker-Journal und das ThreadDesk-Whiteboard.
Ein Auftrag verwendet immer dieselbe schreibende ThreadDesk-Instanz.

```sh
kiros worker inventory
kiros worker inventory --server
kiros worker capacity
kiros worker placement THREAD
kiros worker context THREAD > binding.json
jq '{thread:.result.source.id, context:.result, work_id:"research-1",
     grant:"research", order:"Vergleiche die freigegebenen Quellen",
     acceptance:"Zu jeder Aussage gehört ein Quellenbeleg"}' binding.json |
  kiros worker configure --server
kiros worker check research-1 --server
kiros worker start research-1 --server
kiros worker status research-1 --server
```

Der Start kann Modellkosten verursachen. Vorher das Ergebnis von `check`
lesen. Ein Prozess-Exitcode von null bedeutet, dass ein strukturierter
Befund vorliegt. Auch ein Befund mit `state=blocked` ist möglich.
Für einen Mac-Worker entfällt `--server`. Auf Debian direkt die dortige
Thread-ID und den lokalen Aufruf verwenden. Bei Fernkonfiguration immer
die lokale ID und das unveränderte Ergebnis von `context` benutzen.
Ohne gespeicherte Spiegelbindung oder bei abweichenden Inhalten scheitert
der Abgleich. Der Vergleich umfasst Titel, Beschreibung und Notizen.
Er setzt keine gleichen Revisionsnummern voraus. Ein vorhandener
Metadatenkonflikt blockiert die Zuweisung. Der gemeinsame Eigentümer führt
die atomare Vergabe pro Work-ID durch. Bei einer unterbrochenen Antwort
werden die Operationsquittung und das Whiteboard gelesen.

## Freigaben

Im privaten Benutzerprofil liegt `~/.config/kiros/direct.json` mit Modus 0600.
Die Freigaben binden konkrete Team- und Mitglieds-UUIDs, die Bridge-Richtlinie
gilt zusätzlich. Nur der Kontoinhaber richtet diese Freigaben ein. Die
Installation gewährt keine Modell-, Datei- oder Budgetrechte. Das folgende
Beispiel enthält Platzhalter, die keine ausführbare Freigabe ergeben.

```json
{
  "version": 1,
  "principal": "local",
  "locations": ["local", "server"],
  "owner_ssh": "my-debian",
  "grants": {
    "research": {
      "device": "my-mac.local",
      "owner": "ws-example",
      "thread": "server-thread",
      "team": "Research",
      "team_id": "11111111-1111-4111-8111-111111111111",
      "bridge_team_id": "research",
      "member_id": "22222222-2222-4222-8222-222222222222",
      "name": "Recherche",
      "cli": "kiros",
      "role": "worker",
      "mode": "bridge",
      "api": "openrouter",
      "model": "deepseek/deepseek-v4.1-flash",
      "provider": "openrouter",
      "access_id": "approved",
      "credential_ref": "4allpass:approved",
      "cwd": "/absolute/path/to/worktree",
      "branch": "research",
      "currency": "USD",
      "max_microusd": 0,
      "max_tokens": 4096,
      "max_steps": 2,
      "tools": [],
      "include_thread": false,
      "skills": {"sources": "Gib zu jedem Fund eine vollständige Quellenangabe an."}
    }
  }
}
```

Auf dem Eigentümer entfällt `owner_ssh`. Der Alias muss vorkonfiguriert
sein. SSH läuft mit Hostschlüsselprüfung ohne interaktiven Login.
Freigaben gehören jeweils auf den Ausführungsrechner. Der Ort wird vor der
Konfiguration gewählt. Die Lastempfehlung migriert keine Arbeit.
`placement` berücksichtigt passende Freigaben, Agenten und aktuelle
Kapazitätswerte. `inventory --budget TEAM_UUID MEMBER_UUID` prüft das
sichtbare Mitglied und liest dessen bestehendes TollGate-Budget.
Ein fehlender Wert bleibt unbekannt. Die Option `project_id` bindet ein
ThreadDesk-Projekt zusätzlich. `include_thread=true` gibt den geprüften
Text des einen Threads als Kontext frei. Dateien und Nachbarthreads
werden dabei nicht übertragen. Skills sind hier freigegebene Textvorgaben.
Optional bindet `workflow` die exakte ID des TollGate-Workflows.

Die direkte Ausführung unterstützt den eigenständigen KirOS-Worker über
OpenRouter. Andere CLI- und Rollenprofile können im Team sichtbar sein.
Bei fehlendem Adapter, unbestätigter Anmeldung, nicht unterstützter
Denkstufe oder fehlender Rollenfreigabe bleibt die Ausführung gesperrt.
Offizielle Anmeldungen erfolgen im jeweiligen Anbieter-Client.
Es gibt keine Schlüsselübergabe über das Terminal oder einen Auftrag.
Die Bridge muss eine passende 4AllPass-Route, das Agentenprofil und den
KirOS-Principal bereitstellen. RC110 akzeptiert für das Workerbudget nur
Umgebungsreferenzen. Damit ist der hier geforderte 4AllPass-Pfad gesperrt.

`max_tokens` begrenzt die Ausgabetokens des Auftrags. Die erlaubte
Obergrenze der Bridge muss inklusive möglicher Tool-Runden hineinpassen.
Beträge sind ganzzahlige Millionstel USD. Eine beidseitig bestätigte
Nullbepreisung lässt ein Geldlimit von null zu. Fehlende Preise, ein
gestoppter Workflow oder eine unbekannte Abrechnung vor einem weiteren
kostenpflichtigen Schritt sperren den Aufruf. Es gibt höchstens 32 Schritte
und eine Stunde für neue Schritte und Eingaben. Laufende Modellaufrufe
haben ihr eigenes Zeitlimit.

## Steuerung und Belege

Jedes Steuerobjekt enthält die aus dem Status gelesenen Werte
`session_id` und `generation`. Für Änderungsereignisse wird zusätzlich
eine je Absicht eindeutige `operation_id` benötigt. JSON geht über stdin.

```sh
kiros worker status research-1 --server |
  jq '.result | {session_id,generation,operation_id:"change-1",text:"Nenne auch das Datum"}' |
  kiros worker change research-1 --server
```

* `change` ergänzt einen Schritt. `pause`, `resume` und `stop` benötigen
  keinen Text. Der Worker bestätigt den Empfang beim Polling. Er übernimmt
  die Änderung an einer sicheren Schrittgrenze. Ein bereits zugestellter
  Modellaufruf läuft bis zu seinem Abschluss weiter.
* Beginnt die Modellantwort mit `QUESTION:`, wartet der Worker auf
  `answer` mit `text` und der Frage-ID als `reply_to`.
* `switch` wählt vor dem Start eine andere freigegebene Vorlage über
  `grant`. Bei geändertem CLI- oder Modellprofil eine eigene Mitglieds-UUID
  verwenden. Ein bestehendes Profil wird nie überschrieben.
* `reconcile` liest nach einem Hostausfall den ursprünglichen Bridge-Task.
  Bei unklarem Ausgang bleibt der Neustart gesperrt. `recover` benötigt
  einen bestätigten Fehler oder Stopp, `grant` und gegebenenfalls den
  nächsten expliziten Auftrag in `order`. Es erhöht die Generation ohne
  Start. Erst ein neuer `start` bindet den letzten bestätigten Zwischenstand.
* `verify` verlangt die Ergebnis-ID als `reply_to`, die unveränderte
  `acceptance`, einen Prüfbericht als `assessment` und `evidence_ref`.
  Die fachliche Prüfung obliegt dem Prüfer. `trace` liefert eine validierte
  Hashkette aus den ThreadDesk-Belegen. Die Projektion erteilt keine
  Agent-Authority-Freigabe. Task-IDs verweisen auf die KiraBridge-Belege.
  Kosten an Zwischenstand und Ergebnis für dieselbe Task-ID nur einmal zählen.

## Bereitstellung

Die Python-Umgebung der installierten Bridge dient als Basis.
In einem neuen privaten Verzeichnis beide Git-Archive nach `kiros/` und
`td/` exportieren. Mit dem Bridge-Python im Verzeichnis
`python -I kiros/scripts/stage_direct.py /absolute/ThreadDesk/workspace`
ausführen. Das Skript erzeugt `env/bin/kiros` und `env/bin/td` mit isolierten
Importpfaden. Nach der Prüfung die bisherigen Starter sichern und die
neuen Starter im persönlichen bin-Verzeichnis verlinken. Der Serveraufruf
verwendet `~/.local/bin/kiros`. Bestehende Prozesse behalten ihre Umgebung.
Für die Rückkehr zum vorherigen Stand die gesicherten Starter wiederherstellen.

Wenn seit der Konfiguration eine andere Whiteboard-Revision entstanden ist,
`context` erneut prüfen und die bestätigte Bindung als Feld `context` an
`switch` übergeben. So bleibt die Work-ID erhalten. Für eine bereits
gestartete Zuweisung ist diese Änderung gesperrt. Die Rückkehr aus einer
Pause setzt die Übernahme eines `resume`-Ereignisses voraus.
