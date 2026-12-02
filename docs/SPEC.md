# KirOS – CLI-Sitzungshost (v0.4, 02.12.2026)

KirOS hostet die CLIs der KiraBridge Family in eigenen sichtbaren Sitzungen. Die macOS-Oberfläche nutzt den bestehenden Family-Header und das eingebettete Terminal. Externe Mac-Terminals öffnet und verwaltet KiraBridge. Die bisherige OpenRouter-CLI bleibt als eigener Befehl und als möglicher Teilnehmer eines Teams verfügbar. Grundlage sind KirOS Arbeiten #9, #20–22 und #25–26 sowie Big Plan #49, #65, #67, #69 und #72.

## Team und Sitzung

- Der Team-Editor speichert Name, die optionale ThreadDesk-Verknüpfung, die optionale KiraBridge-Teamkennung und Startprofile für CLIs. Ein Profil hält CLI, Modellwahl und Rolle. KiraBridge bleibt zuständig für Teammitgliedschaft, Nachrichten und Aufträge. Ein gespeichertes Startprofil beschreibt die Auswahl für einen späteren Start.
- Das Öffnen einer CLI startet einen eigenen Prozess in einer eigenen PTY. Der Host hält Prozess, Terminalansicht und Identität zusammen. Das Profil entscheidet, welche CLI und welches Modell gestartet werden. KiraBridge stellt bei einem dafür konfigurierten Principal eine zusätzliche, adressierbare Sitzungskennung aus. Jede gestartete Sitzung gehört zu ihrem Team.
- Layoutwechsel, Maximieren, Wechsel von Team oder Family-Ansicht und Auskoppeln ändern die Darstellung der vorhandenen Sitzung. Das Auskoppeln zieht dieselbe Terminalansicht in ein eigenes Fenster. Beim Schließen dieses Fensters kehrt die Ansicht in den Arbeitsbereich zurück. Ein explizites Sitzungsende oder App-Ende beendet die betroffenen Prozesse.
- Gespeichert werden Teamprofile und Layout. Beim Wiederöffnen der App lassen sich die gespeicherten Teams und Anordnungen erneut nutzen. Ein erneuter Start erzeugt einen neuen Prozess und eine neue Laufzeitkennung.

## Bedienung in der Family-App

- Die obere Registerleiste wechselt Teams. Ihr Plus öffnet den Team-Editor. Die zweite Registerleiste zeigt die CLI-Sitzungen des ausgewählten Teams und bietet den Start weiterer Sitzungen aus seinen Profilen.
- Der Arbeitsbereich bietet Einzelansicht, automatisches Raster, horizontale und vertikale Splits und freie Anordnung. Größen sind anpassbar. Einzelne Terminals lassen sich maximieren, auskoppeln und wieder einhängen.
- Die linke Sidebar zeigt den organisatorischen Kontext des Teams. Die rechte Sidebar zeigt Arbeitsergebnisse. Die vorhandenen Family-Bedienelemente steuern Sichtbarkeit und Breite. Die weiteren linken Module aus der Konzeptdiskussion bleiben Optionen. [Family UI schema](https://github.com/landjunge/KiraBridge/blob/main/docs/UI-SCHEMA.md)

## Aufträge und Ergebnisse

KiraBridge hält Aufträge, Teamzustellung und Quittungen. Eine Sitzung im Teamkanal ist über ihre ausgegebene Sitzungskennung adressierbar. `kiros team send` bietet dafür `--to-session`. Der vorhandene Teamkanal ermöglicht den manuellen Abruf über `kiros team inbox`. Geheimnisse, Freigaben, Budgets und Arbeitsdaten bleiben bei den vorgesehenen Komponenten der Family.

Die interaktive PTY meldet Prozessbeobachtungen. Ein belegter Arbeitszustand oder ein Zugende braucht die Schnittstelle der jeweiligen CLI. `kiros team codex-once` nutzt für den Codex-Pilot einen eigenen app-server, mit eigener Generation und eigenem Gesprächsfaden. Der belegte Antwort- und Quittungsweg dieses Befehls gilt für diesen Pilotprozess.

Bei erneuter Zustellung behält ein Auftrag seine Kennung. Ein laufender Auftrag behält seinen Lauf. Die zugehörige Sitzung bekommt für einen abgeschlossenen Auftrag sein gespeichertes Ergebnis. Ein ungeklärter Auftrag bleibt `unknown`, bis sich der ursprüngliche Ausgang belegen lässt. [Codex-Host und Auftragsbelege](CODEX-HOST.md)

## Portabler Host-Kern

`kiros host` stellt den portablen, headless nutzbaren Kern des Sitzungshosts bereit und teilt das gespeicherte Arbeitsflächen-Dokument mit der nativen Family-Oberfläche (`~/.config/kirabridge/kiros-workspace.json`, `{version, workspace}`). Teams halten Startprofile (CLI, Modell, Rolle) und ein Layout wiederverwendbarer Platz-Slots; der laufende Prozess und seine Sitzungskennung liegen im Sitzungs-Host, nicht im Dokument.

- Team-Editor-Daten: `team create/edit/delete/select`, `member add/list/remove` (höchstens ein Koordinator je Team).
- Layout: `layout show/mode/select/resize/maximize` für Einzelansicht, Raster, horizontale/vertikale Splits und freie Anordnung mit Gewichten und Fensteranteilen. Maximieren und Auswahl ändern nur die Darstellung; Plätze und ihre Sitzungen bleiben.
- Eigene Sitzungen: `session start` startet einen CLI-Prozess in einer eigenen PTY mit fester Kennung `<cli>#<n>` je Team (nie wiederverwendet). Ohne `--command` wird der Start über das KiraBridge-`kiros_workspace`-Gateway vorbereitet (Profil, Modell, Arbeitsordner, ausgestellte Sitzungskennung); `--command` hostet einen expliziten Befehl. Ein abgesetzter Supervisor hält die Sitzung über CLI-Aufrufe hinweg und bedient einen lokalen Socket für `status/read/write/resize/detach/attach/stop`.
- Erhalt der Sitzung: Layout-, Team-, Maximieren-, Auskoppel- und Einhäng-Wechsel starten den Prozess nie neu; dieselbe PID und Generation laufen weiter. Nur ein explizites Stop oder das Ende des Kindes beendet die Sitzung. Externe Mac-Terminals bleiben KiraBridge.
- Gemeinsame Sitzungsidentität: native Oberfläche und Python-Host teilen eine Registry (`sessions.json`) und eine kanonische Kennung je Team-Mitglied. Das KiraBridge-`kiros_workspace`-Gateway stellt die `cli#N`-Kennung aus und registriert sie mit `owner` (`swift` native, `python` Supervisor) bei `prepare`; `end` hebt sie auf. Die native Oberfläche behält ihre eigene PTY; der Python-Host adoptiert eine bestehende lebende Sitzung statt eine zweite zu starten (`session register/unregister` für fremd gehaltene Sitzungen). Ein Eintrag ohne positive PID bleibt dem Lebenszyklus seines Besitzers überlassen.

Die gespeicherte Arbeitsfläche wird privat (0600), atomar und mit optimistischer Nebenläufigkeit geschrieben; eine gleichzeitige Änderung bricht den Speichervorgang ab. IPC-Sockets liegen in einem kurzen Runtime-Verzeichnis, da macOS AF_UNIX-Pfade auf 104 Bytes begrenzt. [Host-Kern](../src/kiros/host.py) · [Sitzungs-Host](../src/kiros/host_session.py) · [UI-Schema](UI-SCHEMA.md)

## Abnahme

- Native Tests verwenden eigene Test-PTYs. Start, Auswahl, Teamwechsel, Layoutwechsel, Maximieren, Auskoppeln und Wiedereinhängen sind anhand derselben Prozess- und Sitzungsidentität vergleichbar. Die gespeicherten Einstellungen werden nach einem Neustart zurückgelesen.
- Der portable Host-Kern ist headless getestet: Arbeitsfläche (Validierung, optimistische Nebenläufigkeit, Fensteranteile je Modus) und eigene PTY-Sitzungen (eine Prozess- und Sitzungsidentität über Layout-, Team-, Maximieren-, Auskoppel- und Einhäng-Wechsel; abgesetzter Supervisor für Start/Lesen/Schreiben/Größe/Auskoppeln/Stopp über CLI-Aufrufe hinweg). [Host-Tests](../tests/test_host.py) · [Sitzungs-Tests](../tests/test_host_session.py)
- Die aktuelle Codex-Abnahme nach KirOS Arbeiten #20 umfasst gezielten Textversand, Zuordnung zur vorgesehenen CLI-Sitzung, Antwort, Quittung und manuellen Abruf durch Kira. Der Team-Test verwendet einen isolierten KiraBridge-Dienst und einen synthetischen Codex-Prozess. Die Probe erfasst außerdem Wiederzustellung und `unknown`.
- Reale Providerläufe, die native Abschlussmeldung je interaktiver CLI und die spätere Sprachabnahme sind eigene Nachweise. Die exklusive Work-Chat-Ursprungsroute und automatische Weckung sind zurückgestellt. [UI-Schema und Prüfbefehle](UI-SCHEMA.md)
