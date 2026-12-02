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

## Abnahme

- Native Tests verwenden eigene Test-PTYs. Start, Auswahl, Teamwechsel, Layoutwechsel, Maximieren, Auskoppeln und Wiedereinhängen sind anhand derselben Prozess- und Sitzungsidentität vergleichbar. Die gespeicherten Einstellungen werden nach einem Neustart zurückgelesen.
- Die aktuelle Codex-Abnahme nach KirOS Arbeiten #20 umfasst gezielten Textversand, Zuordnung zur vorgesehenen CLI-Sitzung, Antwort, Quittung und manuellen Abruf durch Kira. Der Team-Test verwendet einen isolierten KiraBridge-Dienst und einen synthetischen Codex-Prozess. Die Probe erfasst außerdem Wiederzustellung und `unknown`.
- Reale Providerläufe, die native Abschlussmeldung je interaktiver CLI und die spätere Sprachabnahme sind eigene Nachweise. Die exklusive Work-Chat-Ursprungsroute und automatische Weckung sind zurückgestellt. [UI-Schema und Prüfbefehle](UI-SCHEMA.md)
