# KirOS als Codex-Sitzungs-Host (Pilot)

Grundlage: Big Plan #65, #69 und #70, KirOS Arbeiten #9 sowie der Auftrag des Koordinators vom 01.12.2026 (Variante B). Umgesetzt ist das in [`src/kiros/codex_host.py`](../src/kiros/codex_host.py).

## Was der Host tut

- KirOS startet `codex app-server` selbst über stdio (JSON-RPC) und hält den Prozess. Ein eigener Gesprächsfaden läuft mit `approvalPolicy: never` und `sandbox: read-only`.
- Jeder Auftrag hat eine feste Kennung. Vor dem ersten `turn/start` schreibt KirOS den Auftrag ins Auftragsbuch: Kennung, KirOS-Sitzung (z. B. `kiros#7`), Gesprächsfaden, Prozessgeneration und Prüfsumme des Texts. Das Auftragsbuch liegt in `$XDG_STATE_HOME/kiros/codex-host.sqlite3` (0600).
- Den Lauf verfolgt KirOS über die Ereignisse des app-servers: `turn/started`, `item/completed` (Nutzernachricht mit `clientId`, Abschlussantwort) und `turn/completed`. Gespeichert werden nur die nötigen Belege. Die Prüfung erhält den vollständigen Antworttext.
- Das Ende eines Laufs belegt KiraBridges Regel `kirabridge.kiros_api.codex_verified_answer` (genau eine Nutzernachricht mit exakt dem Text, genau eine Abschlussantwort).

## Regeln

| Lage | Ergebnis |
| --- | --- |
| Auftrag läuft, dieselbe Kennung kommt noch einmal | derselbe Lauf, Zustand `running` |
| Ende belegt, dieselbe Kennung kommt noch einmal | dieselbe KirOS-Sitzung erhält das gespeicherte Ergebnis, auch nach Prozessende |
| Antwort auf `turn/start` verloren, Prozess läuft | Zuordnung über `clientId` in diesem Faden und dieser Generation, genau ein Treffer |
| Prozess endet vor dem belegten Ende | `unknown` (`host_ended`), kein weiterer Lauf |
| Belege fehlen, sind mehrdeutig oder unvollständig | `unknown`. Bei unklarem Turn-Ende bleibt der Faden für neue Aufträge gesperrt |
| Ein anderer Auftrag läuft im Faden | Ablehnung `codex.busy`, nichts gesendet, kein Eintrag |
| Codex hängt fremde Eingaben in einen laufenden Lauf | beide Aufträge `unknown` (`merged_into_turn`/`turn_shared`) |
| Nach dem gemeldeten Ende kommen widersprechende Belege | `unknown` (`turn_evidence_conflict`), die Antwort wird zurückgezogen, der Faden bleibt gesperrt |
| Schreiben oder `drain` von `turn/start` schlägt fehl | KirOS beendet den eigenen Kindprozess. Der Auftrag bleibt `unknown`, dieselbe Kennung wird nicht erneut gesendet |

Codex hängt ein `turn/start`, das während eines laufenden Laufs kommt, an diesen Lauf an. Deshalb läuft je Faden immer nur ein Lauf.

## Grenze im getesteten Profil

Codex 0.172.0 beantwortet außerhalb des verwalteten Dienstes `thread/turns/list` und `thread/read` mit Läufen mit „list_turns is not supported yet“. Das gilt für stdio genauso wie für `--listen unix://`. Ein Lauf, dessen Prozess vor dem belegten Ende endet, lässt sich deshalb nicht wiederaufnehmen. Er bleibt `unknown`. Belegt ist sicheres Anhalten, nicht die Wiederaufnahme.

## Isolierter Nachweis

Die Probe prüft Ende und Duplikat, Duplikat während des Laufs, zweiten Auftrag während des Laufs, verlorene Startantwort, Prozessabbruch und Ergebnis nach Prozessende. Der Lauf vom 01.12.2026 mit Codex 0.172.0 zählte über die Probe je einen `turn/start` für die vier gestarteten Aufträge. Der abgelehnte Auftrag löste keinen `turn/start` aus. [Prüfskript](../scripts/codex_host_probe.py)

Das Skript meldet Erfolg (Exit-Status 0), wenn jeder Fall sein erwartetes Ergebnis zeigt, die Ausgabe jedes Kindprozesses vollständig gelesen wurde und der frisch aus dem Auftragsbuch gelesene Endstand zu den Fällen passt (a, b, c `completed`, d `unknown`, e ohne Eintrag). Der Beleg bindet jeden gespeicherten Auftrag an seine ursprüngliche Sitzung, seinen Thread und seine Prozessgeneration. Erwartet sind genau vier `turn/start` insgesamt, je einer für a bis d und keiner für e. Fehlender Beleg, abgebrochener Lauf oder falsche Turn-Zahl ergeben Exit-Status 1 mit der Liste unter `problems`.

Optional kann der Server eine eigene JSON-Zähldatei mit `turn_starts` als Ganzzahl und `by_client` als Zuordnung von Auftragskennungen zu Ganzzahlen schreiben (im Fake-App-Server über `--state`). Das vierte Argument des Skripts ist der Pfad zur Datei. Die Prüfung vergleicht Gesamtzahl und alle Kennungen mit dem eigenen Zähler. Eine zusätzliche Kennung, ein doppelter JSON-Schlüssel oder ein falscher Zahlentyp führt zum Fehlschlag. Fehlt das Argument, kennzeichnet `evidence_scope` den Zähler als interne Beobachtung. [Probe-Tests mit Fake-App-Server](../tests/test_codex_host_probe.py)


## Einzelner Teamauftrag

`kiros team codex-once TEAM MESSAGE --codex PATH --workdir PATH` verarbeitet
genau einen aktiven Teamauftrag von einer authentifizierten Ursprungssitzung an
diese KirOS-Sitzung. Der Aufrufer kann den Auftrag mit `kiros team send TEAM kiros --kind question --to-session SESSION -- TEXT` adressieren. Er liest die korrelierte Antwort mit `kiros team inbox TEAM` aus dem Postfach der authentifizierten Ursprungssitzung.
`KIRABRIDGE_SESSION_FILE` bezeichnet die vorhandene KiraBridge-Sitzungsdatei.
KirOS prüft die Sitzung und liest den Auftrag ohne Quittierung. Die Teamnachrichten-ID
bleibt die Auftragskennung im Auftragsbuch. Bei einer bestätigten Antwort sendet
KirOS sie über den Teamkanal als Antwort auf diese ID und quittiert danach den
Auftrag. Ein paralleler Aufruf meldet `codex.team_busy`, solange derselbe lokale Host-Ledger
für einen Codex-Lauf belegt ist. Bei unklarem Ausgang bleiben nur derselbe Auftrag und dieselbe
Antwortkennung zur gezielten Prüfung. Das Schließen des eigenen Codex-Prozesses verarbeitet noch
letzte Ereignisse. Deshalb entscheidet der gespeicherte Stand nach dem Schließen: Zieht ein spätes,
widersprechendes Ereignis die Antwort zurück, sendet KirOS weder Antwort noch Quittung, der Auftrag
bleibt `unknown` und ein erneuter Aufruf startet keinen zweiten Lauf. Läuft die Ausgabe des beendeten Kindprozesses nicht vollständig aus (Zeitgrenze beim Schließen), gilt das
Lesen als unvollständig: Der Auftrag bleibt dauerhaft `unknown` (`reader_incomplete`), ohne Antwort und Quittung, auch wenn vorher
ein Fehler auftrat. Der Befehl verarbeitet einen explizit gewählten Auftrag in einem eigenen app-server. Ein interaktives Codex-Terminal in der Family-Oberfläche hat einen eigenen PTY-Prozess.

Der Team-Pilot speichert den Lesebeleg nach erfolgreichem Schließen und erneuter
Prüfung des Auftrags. Fehlt dieser Beleg nach einem Neustart, bleibt der Auftrag
`unknown`, auch wenn schon eine vorläufige Antwort gespeichert war.

Die aktuelle Abnahme umfasst gezielten Textversand, CLI-Sitzungszuordnung, Antwort, Quittung und manuellen Abruf. Der isolierte Team-Test belegt diesen Weg mit echtem KiraBridge-Teamdienst und synthetischem Codex. Die Live-Abnahme mit realem Codex sowie der spätere Sprachtest bleiben offen. [Isolierter Team-Test](../tests/test_codex_team_once.py)
