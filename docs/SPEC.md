# KirOS — Anforderungen (v0.3, 01.12.2026)

Ersetzt v0.2. Grundlage sind die Nutzerentscheidungen vom 26.11.2026 (ChatGPT-Nachrichten 598 und 600–607) und die Oberflächenvorgaben H6, H10–H17 vom selben Tag. Dazu kommen die Klarstellung vom 30.11.: KirOS baut nichts doppelt, was TollGate, 4AllPass und KiraBridge können. Und die vom 01.12.: Jede CLI läuft sichtbar, KirOS nutzt die Sidebars.

## Korrektur gegenüber dem Stand vom 30.11.

Am 30.11. wurde KirOS zu einem Terminal-Chat umgebaut, der Aufträge an andere KiraBridge-Agenten weiterreicht. Das widerspricht der Entscheidung vom 26.11.: KirOS ist die **vierte CLI** neben Qwen, Claude und Codex, kein Weiterleiter. Die Weiterleitung führt außerdem in die sichtbaren Fenster fremder CLIs und dort in laufende Sitzungen (Befund 01.12.: nur `openrouter` antwortete, alle CLI-Agenten endeten an fehlenden oder belegten Fensterzuordnungen). Richtig bleibt: KirOS hat kein eigenes Budget, keine eigene Schlüsselverwaltung und keine eigene Modellliste.

## 1 Was KirOS ist

- KirOS ist ein eigener CLI-Agent und gleichrangig mit Qwen, Claude und Codex. Er kann Koordinator sein (K-Symbol).
- KirOS ist ein festes Modul von KiraBridge, kein sechstes Produkt. Der Desktop-Installer liefert ihn mit und aktualisiert ihn mit KiraBridge.
- KirOS läuft immer **sichtbar**: im Terminal und in der Family-App in seinem eingebetteten Terminal. Es gibt keinen unsichtbaren Hintergrundbetrieb.

## 2 Wer was macht (keine Doppelungen)

| Aufgabe | Zuständig | KirOS selbst |
| --- | --- | --- |
| Modellaufruf, geprüfte Modellliste, Preisgrenze | KiraBridge (OpenRouter-Adapter) | wählt nur aus der Liste |
| Werkzeuge (Dateien, Befehle, MCP) und Freigaben | KiraBridge (Werkzeugschleife, Freigabeseite) | zeigt Freigabeanfragen an |
| Budget je Agent, Kostenbuch | TollGate (über KiraBridge) | zeigt Entscheidung und Kosten |
| Schlüssel | 4AllPass; bis dessen Maschinenfreigabe steht: KiraBridge-Schlüsselbund | nichts |
| Teamkanal, Rollen, Completion-Hook | KiraBridge | Befehle `/send`, `/inbox`, Koordinatorrolle |
| Terminalfenster, Zustellung in sichtbare Sitzungen | KiraBridge (Visible Handoff) | eigene Sitzung mit eindeutigem Prompt |

## 3 Funktionen der CLI

1. **Prompteingabe** als Einzelaufruf (`kiros "…"`) und als Sitzung (`kiros>`), Deutsch und Englisch.
2. **Modellwahl** (`--model`, `/model`) aus KiraBridges geprüfter OpenRouter-Liste: kostenlose Modelle, DeepSeek nur ausdrücklich und mit Preisgrenze. KiraBridge bekommt dafür ein optionales Modellfeld je Auftrag, das nur Modelle dieser Liste annimmt.
3. **Agentenwerkzeuge**: Dateien lesen, suchen, schreiben und Befehle im Arbeitsordner, auch in mehrstufigen Aufgaben. Sie laufen über KiraBridges Werkzeugschleife, und jede Änderung braucht eine Freigabe. Standard: Werkzeuge aus.
4. **Kosten und Budget** in der Fußzeile jeder Antwort: Modell, Tokens, Kosten, TollGate-Entscheidung. Das Budget für `kiros` setzt der Nutzer in TollGate.
5. **Koordinatorfunktionen**: Teamnachrichten senden und lesen, Rolle übernehmen, Ergebnisse über den Completion-Hook melden, MCP-Werkzeuge von KiraBridge nutzen.
6. **Später** (eigene Freigabe): Sprachausgabe (ElevenLabs), Bild- und Videoerzeugung.

## 4 KirOS als Empfänger in KiraBridge

- KiraBridge führt `kiros` wieder als Agenten, jetzt mit **sichtbarer Zustellung**: Aufträge und Teamnachrichten an `kiros` landen in der sichtbaren KirOS-Sitzung. Bereit ist sie am Prompt `kiros>`, beschäftigt während einer laufenden Antwort. Die Wächter sind dieselben wie bei Qwen, Claude und Codex: kein Tippen in fremde oder belegte Fenster.
- KirOS leitet nichts in die Fenster anderer CLIs weiter. Andere Agenten erreicht er nur über den Teamkanal.

## 5 Oberfläche in der Family-App (H6, H10–H17)

- **Tabs** unter der Titelleiste: KiraBridge und KirOS. Der KirOS-Tab zeigt das eingebettete Terminal. Optional öffnet sich ein eigenes Fenster mit derselben Sitzung. Header-Ziel und eingebettetes Terminal gibt es bereits (KiraBridge #389, #395).
- **CLI-Karte** als vierte Karte neben Codex, Claude und Qwen, mit eigenem Icon (KO, #4FE08E). Sie hat dieselben Bedienelemente wie die anderen Karten: Modell, Denkstufe soweit das Modell sie hat, Rechte-Modus, K-Symbol, Play (startet KirOS sichtbar) und Reload (übernimmt geänderte Einstellungen samt Rolle).
- **Linke Sidebar** bleibt offen mit der Navigation wie in KiraBridge.
- **Rechte Sidebar** dient als Vorschau der Arbeitsergebnisse der laufenden KirOS-Sitzung: zuletzt geänderte oder erzeugte Dateien, Antworten mit Kosten, offene Freigaben.
- Das Design folgt Agent Authority: drei Bereiche, Sidebars unabhängig ein- und ausblendbar, Breite ziehbar.

## 6 Begriffe

- **Prinzipal `local`** ist die lokale Identität, mit der KirOS und `kirabridge` sich beim Dienst anmelden. Das ist kein Agent.
- **Agent `local`** ist ein zweiter, älterer Claude-Code-Eintrag in der Konfiguration, an ein früheres Terminalfenster gebunden. Er ist mit dem Prinzipal leicht zu verwechseln und wird umbenannt oder entfernt (Nutzerentscheidung offen).

## 7 Abnahme

- Jede Funktion aus Abschnitt 3 wird live im sichtbaren Terminal geprüft, mit kostenlosem Modell. DeepSeek wird nur mit ausdrücklicher Freigabe geprüft.
- `kirabridge ask kiros` und ein Teamauftrag an `kiros` erscheinen sichtbar in der KirOS-Sitzung, und die Antwort kommt zurück. Fremde Fenster bleiben unberührt.
- Die Family-App wird per Bildvergleich gegen Agent Authority abgenommen, mit den Punkten Tabs, Karte, linke und rechte Sidebar.

## 8 Reihenfolge

1. Anforderungen v0.3 (dieses Dokument) mit Nutzerfreigabe.
2. CLI: Modellwahl und Werkzeuge über KiraBridge wieder einbauen (KiraBridge: Modellfeld je Auftrag; KirOS: `/model`, `/tools`, Freigabeanzeige).
3. KiraBridge: Agent `kiros` mit sichtbarer Zustellung in die KirOS-Sitzung.
4. Family-App: KirOS-Tab, vierte CLI-Karte, rechte Sidebar als Ergebnisvorschau.
5. Später: Sprachausgabe sowie Bild- und Videoerzeugung.
