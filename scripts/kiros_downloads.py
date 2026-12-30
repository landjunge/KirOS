"""Generate paired download links from reviewed, anonymously downloadable releases."""

import argparse
import hashlib
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "landjunge/KirOS"
LABELS = {"Intel": "Intel", "AppleSilicon": "Apple Silicon"}
START = "<!-- AUTO-DOWNLOADS:START -->"
END = "<!-- AUTO-DOWNLOADS:END -->"


def get(url):
    with urllib.request.urlopen(url, timeout=90) as response:
        if response.status != 200 or not response.url.startswith("https://"):
            raise ValueError("anonymous HTTPS download required")
        return response.read(256 * 1024 * 1024 + 1)


def verified(arch, tag, digest):
    if (
        arch not in LABELS
        or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,80}", tag)
        or not re.fullmatch("[a-f0-9]{64}", digest)
    ):
        raise ValueError("invalid review pin")
    release = json.loads(get(f"https://api.github.com/repos/{REPO}/releases/tags/{tag}"))
    name = f"KirOS-macOS-{arch}.pkg"
    url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    if release["draft"] or release["tag_name"] != tag:
        raise ValueError("unpublished")
    (asset,) = [x for x in release["assets"] if x["name"] == name]
    if (
        asset["state"] != "uploaded"
        or asset["browser_download_url"] != url
        or asset["digest"] != "sha256:" + digest
    ):
        raise ValueError("unapproved asset")
    data = get(url)
    if (
        not data.startswith(b"xar!")
        or len(data) != asset["size"]
        or hashlib.sha256(data).hexdigest() != digest
    ):
        raise ValueError("download mismatch")
    return url


def generate(root, approved):
    assets = root / "assets/readme"
    template = (assets / "download-source.svg").read_text()
    buttons = []
    changes = {}
    for arch in LABELS:
        if arch not in approved:
            continue
        url = verified(arch, *approved[arch])
        label = "macOS " + LABELS[arch]
        title = f"KirOS {label} · PKG"
        svg = (
            template.replace("Download Quellcode / Source ZIP · main", title)
            .replace("Quellcode / Source", label)
            .replace("ZIP · main", "PKG")
        )
        if title not in svg or ">PKG<" not in svg:
            raise ValueError("changed SVG template")
        image = f"assets/readme/download-{arch}.svg"
        changes[root / image] = svg
        buttons.append(
            f'  <a href="{url}" title="{title}">'
            f'<img src="{image}" alt="{title}" width="190" height="52"></a>'
        )
    for name in ("README.md", "README.de.md"):
        path = root / name
        text = path.read_text()
        before, tail = text.split(START)
        block, after = tail.split(END)
        if any(f"download-{a}.svg" in block and a not in approved for a in LABELS):
            raise ValueError("preserve existing package links")
        (source,) = [line for line in block.splitlines() if "download-source.svg" in line]
        block = "\n" + "\n".join(['<p align="center">', *buttons, source, "</p>"]) + "\n"
        begin = "<!-- KIROS-SETUP -->"
        finish = "<!-- /KIROS-SETUP -->"
        left, rest = after.split(begin)
        _, right = rest.split(finish)
        de = name == "README.de.md"
        instructions = (
            "Beende KirOS. Installiere zuerst die passende KiraBridge-Version und "
            "öffne dann das KirOS-PKG. Starte `/Applications/KirOS.app`. "
            "Das Paket lässt vorhandene Benutzerprofile unverändert."
            if de
            else "Quit KirOS. Install the matching KiraBridge runtime first, then open the "
            "KirOS PKG. Launch `/Applications/KirOS.app`. Existing profiles are preserved."
        )
        check = "Prüfsumme" if de else "Checksum"
        rows = []
        for arch in LABELS:
            if arch not in approved:
                continue
            tag = approved[arch][0]
            suffix = "arm64" if arch == "AppleSilicon" else "intel"
            version = re.fullmatch(r"macos-(\d+\.\d+\.\d+rc\d+)-" + suffix, tag)
            if not version:
                raise ValueError("unexpected architecture or version in release tag")
            host = f"https://github.com/landjunge/KiraBridge/releases/tag/{tag}"
            release = f"https://github.com/{REPO}/releases/tag/{tag}"
            rows.append(
                f"- **{LABELS[arch]} (PKG)** · [KiraBridge {version[1]}]({host}) · "
                f"[{check}]({release})"
            )
        changes[path] = (
            before
            + START
            + block
            + END
            + left
            + begin
            + "\n"
            + instructions
            + "\n\n"
            + "\n".join(rows)
            + "\n"
            + finish
            + right
        )
    for path, text in changes.items():
        path.write_text(text)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--asset", action="append", nargs=3, metavar=("ARCH", "TAG", "SHA256"), required=True
    )
    args = p.parse_args()
    approved = {a: (t, d) for a, t, d in args.asset}
    if len(approved) != len(args.asset) or not approved.keys() <= LABELS.keys():
        p.error("one pin per supported architecture")
    generate(ROOT, approved)
