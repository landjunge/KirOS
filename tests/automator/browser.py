"""Start and close a single disposable loopback lab for the Chromium check."""

import subprocess
from pathlib import Path
from threading import Thread

from kiros.automator.__main__ import Server


def main():
    with Server() as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            subprocess.run(
                ["node", str(Path(__file__).with_name("ui.mjs")), "http://" + server.address + "/"],
                check=True,
                timeout=120,
            )
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
