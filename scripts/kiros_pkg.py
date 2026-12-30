"""Repackage the exact KirOS bundle from an independently approved host PKG."""

import argparse
import hashlib
import json
import os
import platform
import plistlib
import re
import shutil
import stat
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

CPU = {"Intel": "x86_64", "AppleSilicon": "arm64"}
APP = "KirOS.app"
ID = "de.netzwerkpunkt.kiros"
COMPONENT = "KirOS.pkg"
RUNTIME = "Runtime.pkg/Payload/KiraBridge installieren.app/Contents/Resources/Runtime"
EXEC = {"Contents/MacOS/KirOS", "Contents/MacOS/FamilyPTYChild"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*args):
    return subprocess.check_output(args, text=True, timeout=180).strip()


def inventory(root):
    rows = {}
    for path in [root, *root.rglob("*")]:
        st = path.lstat()
        name = "." if path == root else "./" + path.relative_to(root).as_posix()
        if stat.S_ISDIR(st.st_mode):
            mode, digest = stat.S_IFDIR | 0o755, None
        else:
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "special file or link")
            mode = stat.S_IFREG | (0o755 if name[2:].removeprefix(APP + "/") in EXEC else 0o644)
            digest = sha(path)
        require(st.st_mode == mode, "payload permissions")
        rows[name] = (mode, digest)
    return rows


def check_bom(text, expected):
    found = {}
    for line in text.splitlines():
        name, mode, owner, group = line.split("\t")
        require(name not in found and (owner, group) == ("0", "0"), "BOM owner or duplicate")
        found[name] = int(mode, 8)
    require(found == {n: v[0] for n, v in expected.items()}, "BOM differs from payload")


def check_bundle(app, info, bridge, kiros, cpu):
    require(
        info["commit"] == info["source_commit"] == bridge
        and info["kiros"]["commit"] == kiros
        and info["platforms"] == ["Darwin-" + cpu],
        "pins",
    )
    desc = info["native_apps"]["kiros"]
    prefix = "native/KirOS.app/"
    files = {k[len(prefix) :]: v for k, v in info["files"].items() if k.startswith(prefix)}
    modes = {k[len(prefix) :]: v for k, v in info["file_modes"].items() if k.startswith(prefix)}
    require(
        files.keys() == modes.keys()
        and EXEC | {"Contents/Info.plist", "Contents/_CodeSignature/CodeResources"} <= files.keys(),
        "incomplete bundle",
    )
    require(
        desc
        == dict(
            schema="kirabridge.native-app.v1",
            path=prefix[:-1],
            bundle_id=ID,
            executable="KirOS",
            source_commit=bridge,
            binary_sha256=files["Contents/MacOS/KirOS"],
            signing="ad-hoc",
            architecture=cpu,
        ),
        "descriptor",
    )
    actual = inventory(app)
    require(
        {k[2:]: (stat.S_IMODE(m), d) for k, (m, d) in actual.items() if d}
        == {n: (modes[n], d) for n, d in files.items()},
        "bundle manifest",
    )
    meta = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    require(
        meta["CFBundleIdentifier"] == ID
        and meta["CFBundleExecutable"] == "KirOS"
        and meta["KiraBridgeSourceCommit"] == bridge
        and meta["KiraBridgeVersion"] == info["version"],
        "identity",
    )


def host(arch):
    require(
        platform.system() == "Darwin" and platform.machine() == CPU[arch] and os.getuid() != 0,
        "native user",
    )
    if arch == "Intel":
        require(
            not os.environ.get("CI")
            and not os.environ.get("GITHUB_ACTIONS")
            and run("/usr/sbin/sysctl", "-n", "machdep.cpu.vendor") == "GenuineIntel"
            and run("/usr/sbin/sysctl", "-in", "sysctl.proc_translated") != "1",
            "local Intel only",
        )
    else:
        require(
            os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ARCH") == "ARM64"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
            "GitHub ARM only",
        )


def verify_native(app, cpu):
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", app)
    for name in EXEC:
        require(
            run("/usr/bin/lipo", "-archs", app / name) == cpu
            and os.access(app / name, os.R_OK | os.X_OK),
            "executable",
        )


def package(root, tmp, version, arch, expected):
    component = tmp / COMPONENT
    conf = tmp / "components.plist"
    run("/usr/bin/pkgbuild", "--analyze", "--root", root, conf)
    rows = plistlib.loads(conf.read_bytes())
    require(len(rows) == 1 and rows[0]["RootRelativeBundlePath"] == APP, "component")
    rows[0].update(
        BundleIsRelocatable=False,
        BundleHasStrictIdentifier=True,
        BundleOverwriteAction="upgrade",
        BundleIsVersionChecked=True,
    )
    conf.write_bytes(plistlib.dumps(rows))
    run(
        "/usr/bin/pkgbuild",
        "--root",
        root,
        "--component-plist",
        conf,
        "--identifier",
        ID + ".pkg",
        "--version",
        version,
        "--ownership",
        "recommended",
        "--install-location",
        "/Applications",
        component,
    )
    xml = tmp / "Distribution.xml"
    run("/usr/bin/productbuild", "--synthesize", "--package", component, xml)
    tree = ET.parse(xml)
    tree.find("options").set("hostArchitectures", CPU[arch])
    ET.SubElement(
        tree.getroot(),
        "domains",
        enable_anywhere="false",
        enable_currentUserHome="false",
        enable_localSystem="true",
    )
    tree.write(xml, encoding="utf-8", xml_declaration=True)
    out = tmp / f"KirOS-macOS-{arch}.pkg"
    run("/usr/bin/productbuild", "--distribution", xml, "--package-path", tmp, out)
    expanded = tmp / "expanded"
    run("/usr/sbin/pkgutil", "--expand-full", out, expanded)
    comp = expanded / COMPONENT
    meta = ET.parse(comp / "PackageInfo").getroot()
    require(
        meta.get("identifier") == ID + ".pkg"
        and meta.get("install-location") == "/Applications"
        and meta.get("relocatable") == "false"
        and not (comp / "Scripts").exists()
        and list(expanded.glob("*.pkg")) == [comp]
        and ET.parse(expanded / "Distribution").find("options").get("hostArchitectures")
        == CPU[arch],
        "package target",
    )
    check_bom(run("/usr/bin/lsbom", "-p", "fmug", comp / "Bom"), expected)
    require(inventory(comp / "Payload") == expected, "round trip")
    verify_native(comp / "Payload" / APP, CPU[arch])
    return out


def check_tag(arch, version, tag):
    suffix = {"AppleSilicon": "arm64", "Intel": "intel"}[arch]
    if arch == "AppleSilicon" or tag is not None:
        require(tag == f"macos-{version}-{suffix}", "host tag differs from package")


def build(args):
    host(args.arch)
    require(all(re.fullmatch("[0-9a-f]{40}", v) for v in (args.bridge, args.kiros)), "commit")
    require(
        args.input.name == f"KiraBridge-macOS-{args.arch}.pkg" and not args.input.is_symlink(),
        "source",
    )
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work).resolve()
        source = tmp / "host.pkg"
        shutil.copyfile(args.input, source)
        require(sha(source) == args.sha256, "host digest")
        run("/usr/sbin/pkgutil", "--expand-full", source, tmp / "host")
        runtime = tmp / "host" / RUNTIME
        app = runtime / "native" / APP
        require(app.resolve() == app.absolute(), "bundle path")
        info = json.loads((runtime / "release.json").read_bytes())
        match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)rc(\d+)", info["version"])
        require(match, "version")
        check_tag(args.arch, info["version"], args.host_tag)
        root = tmp / "root"
        root.mkdir()
        root.chmod(0o755)
        shutil.copytree(app, root / APP, symlinks=True)
        for directory in (root / APP, *list((root / APP).rglob("*"))):
            if directory.is_dir() and not directory.is_symlink():
                directory.chmod(0o755)
        check_bundle(root / APP, info, args.bridge, args.kiros, CPU[args.arch])
        verify_native(root / APP, CPU[args.arch])
        out = package(root, tmp, ".".join(match.groups()), args.arch, inventory(root))
        args.output.mkdir()
        shutil.copyfile(out, args.output / out.name)
        require(sha(out) == sha(args.output / out.name), "transfer")
        print(out.name, sha(out), args.bridge, args.kiros, info["version"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--host-tag")
    p.add_argument("--arch", choices=CPU, required=True)
    for key in ("bridge", "kiros", "sha256"):
        p.add_argument("--" + key, required=True)
    for key in ("input", "output"):
        p.add_argument("--" + key, type=Path, required=True)
    build(p.parse_args())
