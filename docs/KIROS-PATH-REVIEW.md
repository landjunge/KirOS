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
