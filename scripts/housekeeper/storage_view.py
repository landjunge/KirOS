"""Allocated sizes only. Legacy locations are never eligible for removal."""

import sys
from pathlib import Path

from storage_tree import check, measure


def observed():
    home = Path.home()
    groups = {}

    def add(key, p, reason):
        try:
            check(p.resolve(strict=True) == p, "alias")
            size = measure(p)
        except (OSError, ValueError, RuntimeError):
            size = None
        groups[key] = {"bytes": size, "protected": reason}

    def children(path, mapping):
        try:
            check(path.resolve(strict=True) == path, "alias")
            paths = sorted(path.iterdir())
        except (OSError, ValueError, RuntimeError):
            groups[path.name] = {"bytes": None, "protected": "not_available"}
            return
        for child in paths:
            for prefix, reason in mapping.items():
                if child.name.startswith(prefix):
                    add(child.name, child, reason)
                    break

    if sys.platform == "darwin":
        add("app_backups", home / ".local/share/threaddesk/app-backups", "rollback_and_evidence")
        parent = home / ".threaddesk/artifacts/agent-authority"
        children(parent, {"threaddesk-view-": "linked_test_inventory"})
    else:
        server = home / ".local/share/threaddesk-server-20261107"
        children(
            server,
            {
                "recovery-": "recovery_and_user_data",
                "check-": "unmanaged_test",
                "restore-": "restored_user_data",
                "prepare-": "package_proof",
            },
        )
        add("server_releases", server / "releases", "current_and_rollback")
        add("server_backups", server / "backups", "rollback_and_evidence")
    return groups


def trend(now, previous):
    warnings = []
    delta = {}
    for name, current in now.items():
        prior = previous.get(name)
        if current is None:
            warnings.append([name, "not_measured"])
        if prior is not None and current is not None:
            delta[name] = current - prior
            if delta[name] >= 100 * 1024**2 or delta[name] >= 1024**2 and delta[name] * 4 >= prior:
                warnings.append([name, "unexpected_growth"])
        elif current is not None and current >= 1024**3:
            warnings.append([name, "large_inventory"])
    return dict(sizes=now, delta_bytes=delta, warnings=warnings)
