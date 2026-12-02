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

[`scripts/codex_host_probe.py`](../scripts/codex_host_probe.py) prüft gegen ein echtes `codex app-server` in einem eigenen Ordner mit harmlosen Aufträgen: Ende und Duplikat, Duplikat während des Laufs, zweiter Auftrag während des Laufs, verlorene Startantwort, Prozessabbruch und Ergebnis nach Prozessende. Gezählt wird jedes gesendete `turn/start`. Lauf vom 01.12.2026 mit codex 0.172.0: alle Fälle wie in der Tabelle, je Auftrag genau ein `turn/start`, der abgelehnte Auftrag ohne `turn/start`.

Das Skript meldet nur Erfolg (Exit-Status 0), wenn jeder Fall sein erwartetes Ergebnis zeigt, die Ausgabe jedes Kindprozesses vollständig gelesen wurde und der endgültige Stand, nach dem Schließen aller Prozesse frisch aus dem Auftragsbuch gelesen, mit den Fällen übereinstimmt (a, b, c `completed`, d `unknown`, e ohne Eintrag) und die Zahl der `turn/start` stimmt (je ein Aufruf für a bis d, keiner für e). Fehlender Beleg, abgebrochener Lauf oder falsche Turn-Zahl ergeben Exit-Status 1 mit der Liste unter `problems`. Die Prüfung ist mit dem Fake-App-Server getestet (`tests/test_codex_host_probe.py`).

Noch offen ist die Abschlussabnahme: zehn gesprochene Aufträge an ChatGPT mit zehn korrekt zugeordneten Antworten.


## Einzelner Teamauftrag

`kiros team codex-once TEAM MESSAGE --codex PATH --workdir PATH` verarbeitet
genau einen aktiven Teamauftrag von einer authentifizierten Ursprungssitzung an
diese KirOS-Sitzung. Eine Kira-Verbindung ohne Ursprungssitzung bleibt eine offene
Voraussetzung für die Sprachabnahme.
`KIRABRIDGE_SESSION_FILE` bezeichnet die vorhandene KiraBridge-Sitzungsdatei.
KirOS prüft die Sitzung und liest den Auftrag ohne Quittierung. Die Teamnachrichten-ID
bleibt die Auftragskennung im Auftragsbuch. Bei einer bestätigten Antwort sendet
KirOS sie über den Teamkanal als Antwort auf diese ID und quittiert danach den
Auftrag. Ein weiterer Aufruf muss warten, solange derselbe lokale Host-Ledger
für einen Codex-Lauf belegt ist. Bei unklarem Ausgang bleiben nur derselbe Auftrag und dieselbe
Antwortkennung zur gezielten Prüfung. Das Schließen des eigenen Codex-Prozesses verarbeitet noch
letzte Ereignisse. Deshalb entscheidet der gespeicherte Stand nach dem Schließen: Zieht ein spätes,
widersprechendes Ereignis die Antwort zurück, sendet KirOS weder Antwort noch Quittung, der Auftrag
bleibt `unknown` und ein erneuter Aufruf startet keinen zweiten Lauf. Läuft die Ausgabe des beendeten Kindprozesses nicht vollständig aus (Zeitgrenze beim Schließen), gilt das
Lesen als unvollständig: Der Auftrag bleibt dauerhaft `unknown` (`reader_incomplete`), ohne Antwort und Quittung, auch wenn vorher
ein Fehler auftrat. Der Befehl startet keinen Hintergrundempfänger.

Der Team-Pilot speichert den Lesebeleg nach erfolgreichem Schließen und erneuter
Prüfung des Auftrags. Fehlt dieser Beleg nach einem Neustart, bleibt der Auftrag
`unknown`, auch wenn schon eine vorläufige Antwort gespeichert war.
