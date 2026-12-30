# KirOS · Verzeichnisabnahme

Der Patch ist eine importierbare Offline-Prüfung mit Dienstvorlage. Er ist
weder in den Installer noch in einen Startpfad eingebunden. Keine Live-Freigabe.

## Reproduktion

Im isolierten Checkout als normaler Benutzer mit Python 3.11 und umask 022 oder 077

    pytest -q tests/test_kiros_layout.py tests/test_host_origin.py
    python3 -B -m unittest discover -s tests -p test_kiros_layout.py -v
    ruff check --no-cache scripts/kiros_layout.py tests/test_kiros_layout.py
    ruff format --check --no-cache scripts/kiros_layout.py tests/test_kiros_layout.py

Die Tests verwenden nur temporäre künstliche Bäume. Kein Laden der Produkte.
Absolute Links im Abbild werden logisch relativ zum Abbild ausgewertet.
Mirror erwartet den kanonischen absoluten Pfad zu einem unveränderlichen
Abbild (0700, Eigentümer des Prüflaufs, ursprüngliche UIDs im Inhalt).
Kein Schutz gegen parallelen Austausch von Dateien. Nur synthetisch verwenden.
Profile erhält Plattform, bestätigte Maschinenkennung, UID und logisches Home.
Alle tatsächlich gesetzten Pfadvariablen separat erheben und als gefiltertes
Mapping übergeben. Unbekannte Abweichungen sperren die Freigabe. Die vorgesehenen
Aliase sind eng gefasst. Abweichende reale Schreibweisen, Rechte oder relative
Links bedürfen einer eigenen Prüfung. Fehlende Schlüssel und Lesefehler bedeuten Stopp.

## Reihenfolge vor einem späteren Einzelwechsel

1. Genau einen Host, Nutzer, Stillstand einschließlich Timer und Schreiber,
   erwartete Versionen und Rückkehrpunkt bestätigen. Alle folgenden Prüfschritte
   müssen gemeinsam bestehen. Erstinstallation nur bei belegtem Fehlen von Altbestand.
   Keine Pins aus dem zu prüfenden Baum ableiten. Unabhängig freigegebene Hashes,
   Manifestbytes, vollständige Direktinventare einschließlich Modi, Linkziele und
   Interpreter sowie die lokale Vault-Variante pro Host hinterlegen. SHA-256 allein
   belegt keine Herkunft. Paketformate vor Einsatz gegen freigegebene Abbilder prüfen.
2. Mac nur /Applications/KirOS.app mit identischem gestagtem Bundle. Abweichungen
   zwischen App und Manifest sperren die Freigabe. Kein Einzeldateitausch. Eigenständige App, eingebettete Ansicht,
   Wrapper und gebündelten Starter getrennt abnehmen. Debian beide externen
   Wrapper erhalten. Zusätzliche .pth-Abhängigkeiten und Interpreterherkunft
   separat abnehmen. Die Prüfung deckt keine komplette Python-Laufzeit ab.
3. Debian observer() liefert nur Text. Vor Übernahme Unit mit aktuellem install/packages
   neu erzeugen, systemd-Syntax, Benutzer, WorkingDirectory, observe.py, identity.py,
   vorhandene Bindung, Imports und Timerzuordnung separat prüfen. Bei jedem Update
   erneut binden. Alten rc91-Bestand und alte Unit gesichert belassen. Kein automatischer
   Rückgriff. Ohne gesonderte Freigabe weder laden noch auslösen.
4. Historische Bindungen aus unabhängiger Zuordnung je Sitzung beistellen, siehe
   test_history. Keine Zuordnung über Namen oder PID allein. Fehlende, konkurrierende
   und unbekannte Ordner separat mit Besitzer, Team, Bridge-Team und CWD klären.
   Keine automatische Verschiebung. Auch bei eindeutigem Ordner keine Freigabe
   fremder Mitglieder. Running bleibt blockiert bis Prozessstart, Generation,
   Host, UID und Socket unabhängig geklärt sind. Keine Wiederaufnahme.
5. Snapshot ist ein privates Benutzerarchiv mit vollständiger Workspace- und
   Registryhistorie des OS-Profils und genau einem Ergebnisbaum. Nur für den
   Profilbesitzer, niemals als Teamexport weitergeben. Fingerabdruck separat
   sichern. recover schreibt nur in einen neuen privaten Prüfunterordner,
   Dateien 0600, Verzeichnisse 0700. Keine Aktivierung. ACLs, xattrs, Zeitstempel,
   Schlüssel, direkte Freigaben, fremde Ergebnisbäume, Datenbank und Journale sind
   außerhalb dieses Nachweises. Vor Produktion vollständige separate Sicherung
   einschließlich Programme, Wrapper, Timer, Konfiguration, geschützter Identitäten,
   konsistenter Bridge-SQLite-Sicherung samt WAL-Behandlung und offener Vorgänge
   verifizieren. Locks, Sockets und PIDs nie aktiv übernehmen. Kein Replay.
6. Erst nach geprüfter Gesamtrücksicherung und Einzelfreigabe Startpfad,
   Inode, Hash, Prozessbesitz, genau eine Oberfläche, zwei Konten, eigene Ergebnisse,
   verweigerten Fremdzugriff, Neustart und zweites Update belegen. Bei Drift stoppen,
   neue Daten sichern, gemeinsam den vollständigen geprüften Vorzustand wiederherstellen
   und denselben Abgleich wiederholen. Keine Bereinigung davor.

## Debian: reproduzierbare Probe für Dienst und direkten Starter

Im Repository mit Python 3.11 als normaler Benutzer ausführen. Die Probe
benötigt weder die installierte Anwendung noch ein Dienstkonto.

    (umask 077; python3.11 -B -m unittest discover -s tests -p test_kiros_layout.py -v)
    uv run --locked pytest -q tests/test_kiros_layout.py tests/test_host_origin.py

`DebianTrial.test_return_preserves_old_links_and_timer` erzeugt synthetische
Quell- und Zielbäume. Die beiden erwarteten Fingerabdrücke werden vor der
Rückprobe bestimmt. `scripts.kiros_debian.rehearse` erhält den eingefrorenen
Ausgangsbaum, die erwarteten Inventare und eine getrennt bereitgestellte
Zielumgebung. Es legt nur temporäre Kopien an. Es ersetzt dort die direkte
Umgebung als Ganzes und schreibt den neuen Diensttext an die geprüfte Stelle.
Die alte Umgebung enthält sowohl den rc91-Beobachter als auch das bisherige
Staging-Ziel des direkten Starters. Beide bleiben für den Rückweg erforderlich.

Die Probe vergleicht den Zielbaum mit dem Zielpin, verwirft die Testkopie,
stellt den Ausgangsbaum aus der Sicherung wieder her und vergleicht Quelle
und Rückkopie mit dem ursprünglichen Pin. Zum Fingerabdruck gehören relative
Namen, UID, GID, Typ, Modus, Linktexte und Dateiinhalte. Leere Verzeichnisse
bleiben erhalten. Die Testkopien dürfen nie gestartet werden. Absolute Links
bezeichnen logische Ziele im Abbild. ACLs, xattrs, Zeitstempel, laufende
Prozesse, Timerzustand, dynamische Imports, Datenbankkonsistenz und
Identitätsbestätigung durch die Bridge erfordern gesonderte Nachweise.

### Voraussetzungen für den Kandidaten

- `RuntimePins` benötigt getrennt freigegebene Werte für Bridge-Commit,
  Empfangsbeleg, absolutes Python-Ziel samt Hash, ABI sowie die Inventare
  der aktiven site-packages und des Bridge-Quellbaums. Die Tests erzeugen
  diese Werte aus künstlichen Referenzen. In der Abnahme dürfen Zielwerte
  niemals aus dem ungeprüften Paket stammen.
- Der Debian-Interpreter darf nur auf das ausdrücklich gebundene Ziel unter
  `install/python/cpython-…/bin` oder einen bereits zugelassenen Systempfad
  zeigen. Gleiche Bytes in einem anderen Release reichen nicht aus.
  `pyvenv.cfg`, Launcher und Python-Links müssen zum Ziel passen.
- Für die vollständige Paketliste zählen exportierte Quellen beider Produkte
  und Metadaten. Das Listenformat ist SHA-256, zwei Leerzeichen und ein
  relativer Pfad je Datei. Doppelte, zusätzliche oder fehlende Zeilen sperren.
  Die Liste selbst, generierte env-Dateien, rollback/ und Cachedateien unter
  __pycache__ sind über das separat genehmigte Gesamtinventar gebunden.
  Bytecode ist ein eigener Prüfgegenstand, auch bei deaktiviertem Schreiben.
- Die direkte .pth-Datei enthält beide exakten Quellpfade und nur den für
  die aktive Bridge vorgesehenen site.addsitedir-Aufruf. Der Prüfer liest
  diesen Text, führt ihn aber nie aus. Zusätzliche Hooks, alte Releases und
  fehlende Rollen-, Koordinator- oder Workerquellen sind Sperren. Die kurze
  Zwei-Pfad-Fixture ohne RuntimePins ist kein Freigabenachweis.
- Die Dienstprobe prüft die gespeicherte Unit, ihren Link, die Timerdatei
  und den Aktivierungslink sowie observe.py, identity.py und die private
  Bindung. Sie erzeugt keinen Grant. Die alte und neue Importumgebung vor
  einem echten Wechsel zusätzlich isoliert prüfen. Die aktive Unit und rc91
  erst nach vollständiger Rückprobe und separater Freigabe ablösen.
- Gruppen- oder fremdbeschreibbare Vorfahren bleiben gesperrt. Keine
  rekursive Rechtekorrektur. Zuerst Besitzer, Gruppen, ACLs und Mitbenutzer
  je Pfad klären. Bei gemeinsam genutzten Verzeichnissen einen separat
  geschützten Zielbaum planen und dafür eine neue Freigabe einholen.
  Historische rollback-Dateien sind inerte Belege. Ihr Ziel ist kein
  autorisierter Ersatz für die Sicherung des zuletzt aktiven Zustands.

Diese Erweiterung gibt weder eine Mac-App mit abweichendem Empfangsbeleg
noch einen ungeprüften Homebrew-Alias frei. Ein grüner Testlauf ersetzt
keinen vollständigen Rückweg auf einem echten Host.
