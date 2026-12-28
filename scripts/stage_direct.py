"""Build private CLI entry points next to two exported source trees using Bridge Python.

Run with the installed Bridge interpreter from a versioned directory containing
kiros/src and td/src. No writes into the active release, profile or bin directory.
"""

import argparse
import os
import shlex
import subprocess
import sys
import sysconfig
import venv
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    root = Path.cwd()
    os.umask(0o077)
    workspace = args.workspace.resolve(strict=True)
    if not workspace.is_dir() or workspace.stat().st_uid != os.getuid():
        raise ValueError("Invalid ThreadDesk workspace")
    trees = (root / "kiros/src", root / "td/src")
    for tree, module in zip(
        trees, ("kiros/direct.py", "threaddesk/services/commands/worker.py"), strict=True
    ):
        if not (tree / module).is_file():
            raise ValueError("Missing worker sources")
    env = root / "env"
    env.mkdir(mode=0o700)
    venv.EnvBuilder(with_pip=False, symlinks=True).create(env)
    lib = env / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
    base = Path(sysconfig.get_paths()["purelib"])
    (lib / "kiros-direct.pth").write_text(
        "".join(str(tree) + "\n" for tree in trees)
        + f"import site; site.addsitedir({str(base)!r})\n"
    )
    python = env / "bin/python"
    subprocess.run(
        [
            python,
            "-I",
            "-B",
            "-c",
            "from kiros import direct; from threaddesk.services.commands import worker; "
            "import kirabridge.kiros_workspace, jsonschema, pypdf; "
            "from pathlib import Path; "
            "assert Path(direct.__file__).resolve().is_relative_to(Path.cwd()/'kiros/src'); "
            "assert Path(worker.__file__).resolve().is_relative_to(Path.cwd()/'td/src')",
        ],
        check=True,
    )
    for cli, mod in [("kiros", "kiros.launcher"), ("td", "threaddesk.ui.cli")]:
        f = env / "bin" / cli
        code = f"from {mod} import main; raise SystemExit(main())"
        f.write_text(
            "#!/bin/sh\n"
            f"export THREADDESK_HOME={shlex.quote(str(workspace))}\n"
            f'exec {shlex.quote(str(python))} -I -B -c {shlex.quote(code)} "$@"\n'
        )
        f.chmod(0o700)
    subprocess.run([env / "bin/kiros", "--version"], check=True)
    subprocess.run([env / "bin/td", "--help"], stdout=subprocess.DEVNULL, check=True)


if __name__ == "__main__":
    main()
