"""Interactive profile setup. No secrets, installations or paid runs."""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

from runtime import RULES, require


def ask(label, default=""):
    return input(label + (" [" + default + "]" if default else "") + " > ").strip() or default


def main():
    print("KirOS · Hausmeister einrichten\nKeine Schlüssel eingeben.")
    alias = ask("Ausführungsort · hier oder eigener Debian-SSH-Alias", "hier")
    profile = ask("Profilname", "default")
    if alias != "hier":
        require(re.fullmatch("[A-Za-z0-9][A-Za-z0-9.-]{0,62}", alias), "ssh_alias")

    def call(action, *options):
        argv = [action, "--profile", profile, *options]
        if alias == "hier":
            command = [sys.executable, str(Path(__file__).with_name("runtime.py")), *argv]
        else:
            command = [
                "ssh",
                "-oBatchMode=yes",
                "-oStrictHostKeyChecking=yes",
                "-oForwardAgent=no",
                alias,
                "cd ~/.local/state/kiros/hausmeister-490 && exec ./kiros-python -B runtime.py "
                + shlex.join(argv),
            ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        if result.returncode:
            print(
                "Direkter Versand benötigt die Freigabe im 4AllPass-Tresor."
                if "direct_4allpass_required" in result.stderr
                else "Prüfung fehlgeschlagen. Profil, Zugriffsrechte und Verbindung prüfen."
            )
            sys.exit(2)
        return json.loads(result.stdout)

    choice = ask("Einrichten, Status, Prüfen, Aktivieren oder Pausieren (1–5)", "2")
    if choice != "1":
        action = {"2": "status", "3": "test", "4": "activate", "5": "pause"}[choice]
        print(json.dumps(call(action), ensure_ascii=False, indent=2))
        return
    print(
        "1 · Eigene API über 4AllPass\n2 · Lokales Ollama\n3 · Ollama-CLI\n"
        "4 · CLI mit bestehender Quote\n5 · Cloud-Auftrag mit bestehender Quote"
    )
    selection = ask("Laufzeit")
    kind = {"1": "vault", "2": "local", "3": "cli", "4": "cli", "5": "cloud"}[selection]
    app = ask("Aufgabe für " + ", ".join(RULES), "TollGate")
    print(RULES[app])
    model = ask("Modell-ID")
    opts = ["--kind", kind, "--app", app, "--model", model]
    if selection == "1":
        opts += ["--account", ask("TollGate-Konto-ID für die Tresorreferenz")]
    if selection in ("4", "5"):
        opts += [
            "--adapter",
            ask("Absoluter Pfad zum geprüften Quoten-Connector auf dem Zielgerät"),
        ]
    if kind != "cloud":
        opts += ["--at", ask("Zeitplan mit eingerichtetem Timer (HH:MM) oder event", "event")]
    print("Nur Leseaufgabe. Das Profil startet pausiert. Alte Aufträge bleiben erhalten.")
    if ask("Profil speichern? ja/nein", "nein") != "ja":
        return
    call("setup", *opts)
    print("Gespeichert. Prüfe Verbindung und Fähigkeiten.")
    print(call("test"))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.TimeoutExpired):
        sys.exit("Ungültige Auswahl oder Ziel nicht erreichbar.")
