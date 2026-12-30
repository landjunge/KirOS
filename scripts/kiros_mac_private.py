"""Offline-only checks for a private direct CLI. Never certify the embedded routes."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from scripts.kiros_layout import decode, digest, fail_walk, require
from scripts.kiros_mac import MacMirror, MacPins
from scripts.kiros_mac_install import _check_registry, fingerprint
from scripts.kiros_mac_stage import ABI, PYTHON


@dataclass(frozen=True)
class PrivatePins(MacPins):
    """External pins for the entire private tree, separate from the active receipt."""

    tree_sha256: str
    lock_sha256: str


class PrivateCLI(MacMirror):
    """Only for immutable mirrors. Cannot substitute for a normal full Mac review."""

    def __init__(self, root, profile, env, *, runtime):
        require(
            isinstance(runtime, PrivatePins) and re.fullmatch("[a-f0-9]{40}", runtime.bridge),
            "private pins",
        )
        self.base = profile.home / ".local/share/kiros" / ("runtime-" + runtime.bridge)
        super().__init__(root, profile, env, runtime=runtime)

    def _python_layout(self):
        p = self.runtime
        require(
            p.python == self.base / "python" / PYTHON / "bin" / ABI
            and p.bridge_home == p.direct_home == p.python.parent
            and not p.python_links
            and p.abi == p.bridge_abi == ABI,
            "private Python",
        )

    def dependencies(self, core):
        p = self.runtime
        release = self.release(p.bridge, core, p.receipt)
        info = decode(self.read(release / "release.json"))
        source = self.base / "source"
        require(
            info["lock_sha256"] == p.lock_sha256 == digest(self.read(source / "uv.lock"))
            and self.inventory(release / "source/src") == p.source_inventory,
            "private source binding",
        )
        return self._package_site(core, source)

    def routes(self, *args, **kwargs):
        raise ValueError("private verification cannot certify other routes")

    def verify(self, plan, known):
        """Require complete independent pins plus the existing session and team gates."""
        require(re.fullmatch("[0-9a-f]{64}", plan.vault or ""), "private vault required")
        _check_registry(self, plan, known)
        self.check_tree()
        direct, _ = self._bound_direct(plan.core, plan.td, plan.vault, plan.direct_inventory)
        site = self.base / "source/.venv/lib" / ABI / "site-packages"
        versions = decode(self.read(site / "kirabridge/release-versions.json"))["repositories"]
        require(versions["THREADDESK"] == plan.td, "private TD pin")
        for root in (
            direct / "kiros/src",
            direct / "td/src",
            direct / "env/lib" / ABI / "site-packages",
            site,
        ):
            for item in self.node(root).iterdir():
                require(
                    item.name.split(".")[0] not in {"sitecustomize", "usercustomize"},
                    "startup customization",
                )

        return {"direct": self.paths["wrapper"], "direct_root": direct}

    def check_tree(self):
        root = self.node(self.base)
        require(fingerprint(root) == self.runtime.tree_sha256, "private tree drift")
        for folder, dirs, files in os.walk(root, followlinks=False, onerror=fail_walk):
            for name in dirs + files:
                path = self.base / (Path(folder) / name).relative_to(root)
                link = root / path.relative_to(self.base)
                if not link.is_symlink():
                    continue
                require(link.lstat().st_uid == self.profile.uid, "private link owner")
                if path.parent == self.base / "source/.venv/bin":
                    self.interpreter(path)
                else:
                    target = os.readlink(link)
                    require(
                        path.is_relative_to(self.base / "python" / PYTHON)
                        and "/" not in target
                        and target not in {"", ".", ".."}
                        and self.node(path.parent / target).is_file(),
                        "private symlink",
                    )
