"""Synthetic release and package contracts. No native build or Installer invocation."""

import hashlib
import json
import plistlib
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from scripts import kiros_downloads as links
    from scripts import kiros_pkg as pkg
finally:
    sys.path.pop(0)


def test_bom():
    expected = {".": (0o40755, None), "./KirOS.app": (0o40755, None)}
    rows = ".\t40755\t0\t0\n./KirOS.app\t40755\t0\t0"
    pkg.check_bom(rows, expected)
    for bad in (
        rows.replace("755", "700"),
        rows.replace("\t0", "\t501"),
        rows + "\n" + rows,
        rows.splitlines()[0],
    ):
        with pytest.raises(ValueError):
            pkg.check_bom(bad, expected)


def test_inventory(tmp_path):
    tmp_path.chmod(0o755)
    f = tmp_path / "test"
    f.write_text("test")
    f.chmod(0o644)
    pkg.inventory(tmp_path)
    for mode in [0o600, 0o666, 0o755]:
        f.chmod(mode)
        with pytest.raises(ValueError):
            pkg.inventory(tmp_path)
    f.unlink()
    f.symlink_to(tmp_path)
    with pytest.raises(ValueError):
        pkg.inventory(tmp_path)


@pytest.mark.parametrize("cpu", pkg.CPU.values())
def test_source(tmp_path, cpu):
    tmp_path.chmod(0o755)
    prefix = "native/KirOS.app/"
    bridge = "1" * 40
    kiros = "2" * 40
    files = {}
    modes = {}
    for rel in pkg.EXEC | {"Contents/Info.plist", "Contents/_CodeSignature/CodeResources"}:
        file = tmp_path / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        for folder in file.parents:
            if folder == tmp_path:
                break
            folder.chmod(0o755)
        file.write_bytes(
            plistlib.dumps(
                dict(
                    CFBundleIdentifier=pkg.ID,
                    CFBundleExecutable="KirOS",
                    KiraBridgeSourceCommit=bridge,
                    KiraBridgeVersion="0.8.0rc111",
                )
            )
        )
        modes[prefix + rel] = 0o755 if rel in pkg.EXEC else 0o644
        file.chmod(modes[prefix + rel])
        files[prefix + rel] = pkg.sha(file)
    desc = dict(
        schema="kirabridge.native-app.v1",
        path=prefix[:-1],
        bundle_id=pkg.ID,
        executable="KirOS",
        source_commit=bridge,
        binary_sha256=files[prefix + "Contents/MacOS/KirOS"],
        signing="ad-hoc",
        architecture=cpu,
    )
    info = dict(
        native_apps=dict(kiros=desc),
        version="0.8.0rc111",
        commit=bridge,
        source_commit=bridge,
        kiros=dict(commit=kiros),
        platforms=["Darwin-" + cpu],
        files=files,
        file_modes=modes,
    )
    pkg.check_bundle(tmp_path, info, bridge, kiros, cpu)
    for args in [(bridge, bridge, cpu), (kiros, kiros, cpu), (bridge, kiros, "wrong")]:
        with pytest.raises(ValueError):
            pkg.check_bundle(tmp_path, info, *args)
    (tmp_path / "Contents/MacOS/KirOS").write_bytes(b"changed")
    with pytest.raises(ValueError):
        pkg.check_bundle(tmp_path, info, bridge, kiros, cpu)


def test_hosts(monkeypatch):
    monkeypatch.setattr(pkg.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(pkg.os, "getuid", lambda: 501)
    monkeypatch.setattr(pkg.platform, "machine", lambda: "arm64")
    monkeypatch.setenv("RUNNER_ARCH", "ARM64")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "github-hosted")
    pkg.host("AppleSilicon")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "self-hosted")
    with pytest.raises(ValueError):
        pkg.host("AppleSilicon")
    monkeypatch.setattr(pkg.platform, "machine", lambda: "x86_64")
    with pytest.raises(ValueError):
        pkg.host("Intel")
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS")
    monkeypatch.setattr(
        pkg, "run", lambda *a: "GenuineIntel" if a[-1] == "machdep.cpu.vendor" else ""
    )
    pkg.host("Intel")


def test_only_arm_workflow():
    text = (ROOT / ".github/workflows/kiros-pkg.yml").read_text()
    assert text.count("runs-on:") == 1 and "runs-on: macos-15" in text
    assert "path: dist/KirOS-macOS-AppleSilicon.pkg" in text
    assert "KIROS_ARM_PKG_APPROVAL" in text and "workflow_dispatch:" in text
    assert all(
        x not in text for x in ("Intel", ".dmg", "contents: write", "pull_request:", "push:")
    )


def test_downloads(monkeypatch, tmp_path):
    for name in ("README.md", "README.de.md"):
        shutil.copy(ROOT / name, tmp_path / name)
    assets = tmp_path / "assets/readme"
    assets.mkdir(parents=True)
    shutil.copy(ROOT / "assets/readme/download-source.svg", assets)
    body = b"xar!fixture"
    digest = hashlib.sha256(body).hexdigest()
    tags = {"Intel": "macos-0.8.0rc111-intel", "AppleSilicon": "macos-0.8.0rc113-arm64"}
    data = dict(draft=False, assets=[])
    for arch in links.LABELS:
        name = f"KirOS-macOS-{arch}.pkg"
        data["assets"].append(
            dict(
                name=name,
                size=len(body),
                state="uploaded",
                digest="sha256:" + digest,
                browser_download_url=(
                    f"https://github.com/{links.REPO}/releases/download/{tags[arch]}/{name}"
                ),
            )
        )
    monkeypatch.setattr(
        links,
        "get",
        lambda url: (
            body
            if url.endswith(".pkg")
            else json.dumps(dict(data, tag_name=url.rsplit("/", 1)[1])).encode()
        ),
    )
    pins = {arch: (tags[arch], digest) for arch in links.LABELS}
    links.generate(tmp_path, pins)
    links.generate(tmp_path, pins)
    for name in ("README.md", "README.de.md"):
        page = (tmp_path / name).read_text()
        assert page.count('.pkg"') == 2 and "download-source.svg" in page
        for arch, label in links.LABELS.items():
            assert f"KirOS macOS {label} · PKG" in page
            assert f"landjunge/KiraBridge/releases/tag/{tags[arch]}" in page
            assert f"landjunge/KirOS/releases/tag/{tags[arch]}" in page
            assert ">PKG<" in (assets / f"download-{arch}.svg").read_text()
    with pytest.raises(ValueError):
        links.generate(tmp_path, {"Intel": pins["Intel"]})
    data["draft"] = True
    with pytest.raises(ValueError):
        links.generate(tmp_path, pins)
    data["draft"] = False
    body = b"bad!"
    with pytest.raises(ValueError):
        links.generate(tmp_path, pins)


def test_rc111_host_tag():
    import re

    workflow = (ROOT / ".github/workflows/kiros-pkg.yml").read_text()
    pattern = workflow.split('[[ "$TAG" =~ ')[1].split(" ]]")[0]
    assert '--host-tag "$TAG"' in workflow
    arm = "macos-0.8.0rc111-arm64"
    intel = "macos-0.8.0rc111-intel"
    assert re.fullmatch(pattern, arm)
    pkg.check_tag("AppleSilicon", "0.8.0rc111", arm)
    pkg.check_tag("Intel", "0.8.0rc111", intel)
    for wrong in (intel, "v0.8.0rc111", arm + "/extra", arm + "-intel", ""):
        assert not re.fullmatch(pattern, wrong)
        with pytest.raises(ValueError):
            pkg.check_tag("AppleSilicon", "0.8.0rc111", wrong)
    with pytest.raises(ValueError):
        pkg.check_tag("AppleSilicon", "0.8.0rc110", arm)
