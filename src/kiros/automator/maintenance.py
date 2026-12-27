"""Offline proposals for a single-writer fixture catalog, never provider discovery."""

from copy import deepcopy

from .catalog import _digest, _matches, _text


class Maintenance:
    """Review an exact draft on a shadow copy before switching registrations."""

    def __init__(self, catalog):
        self.catalog = catalog
        self._events = {}
        self._drafts = {}
        self._reviews = {}
        self._retired = {}
        self._changes = []

    def _proposal(self, reason, rows, **evidence):
        proposal = {
            "reason": reason,
            "definitions": rows,
            "evidence": evidence,
            "revision": self.catalog.revision,
        }
        self._drafts[_digest(proposal)] = deepcopy(proposal)
        return proposal

    def _next(self, row):
        return row | {"version": max(self.catalog.status(row["id"])["versions"]) + 1}

    def propose_update(
        self, adapter, version, *, provider, platform, documentation, help_ref, capabilities
    ):
        """Map old to observed capability names. Never add an action, right or target."""
        for item in (adapter, version, provider, platform, documentation, help_ref):
            _text(item)
        active = [
            r
            for r in self.catalog.definitions()
            if self.catalog.status(r["id"])["version"] == r["version"]
        ]
        changed, pins, missing = [], {}, []
        for kind in ("skill", "workflow", "hook"):
            for row in active:
                if row["kind"] != kind:
                    continue
                if kind == "skill":
                    if (row.get("adapter"), row.get("platform"), row.get("provider")) != (
                        adapter,
                        platform,
                        provider,
                    ):
                        continue
                    capability = capabilities.get(row["capability"])
                    if capability is None:
                        missing.append(row["id"])
                        continue
                    if (row["adapter_version"], row["capability"]) == (version, capability):
                        continue
                    patch = {"adapter_version": version, "capability": _text(capability)}
                elif kind == "workflow":
                    steps = [
                        s | {"version": pins.get((s["skill"], s["version"]), s["version"])}
                        for s in row["steps"]
                    ]
                    if steps == row["steps"]:
                        continue
                    patch = {"steps": steps}
                else:
                    ref = row["workflow"], row["workflow_version"]
                    if ref not in pins:
                        continue
                    patch = {"workflow_version": pins[ref]}
                new = self._next(row) | patch
                pins[row["id"], row["version"]] = new["version"]
                changed.append(new)
        return self._proposal(
            "contract",
            changed,
            documentation=documentation,
            help_ref=help_ref,
            adapter=adapter,
            version=version,
            missing=missing,
        )

    def observe(self, event, hook_id, *, failed=False):
        """Suggest an existing inactive template or a pause, after three distinct events."""
        status = self.catalog.status(hook_id)
        if not status["versions"] or status["active"] != failed:
            return None
        version = status["version"] or self._retired.get(hook_id)
        if version is None:
            return None
        row = next(
            r for r in self.catalog.definitions() if r["id"] == hook_id and r["version"] == version
        )
        if row["kind"] != "hook" or not _matches(row, event):
            return None
        if not failed and self.catalog.explain(event)["plans"]:
            return None
        seen = self._events.setdefault((hook_id, version, failed, self.catalog.revision), set())
        event_id = _text(event["id"])
        if event_id in seen or len(seen) >= 3:
            return None
        seen.add(event_id)
        if len(seen) != 3:
            return None
        if failed:
            return self._proposal("pause", [], hook=hook_id, events=sorted(seen))
        return self._proposal("repeated", [self._next(row)], events=sorted(seen))

    @staticmethod
    def _stage(catalog, proposal, events):
        if proposal["reason"] == "pause":
            catalog.deactivate(proposal["evidence"]["hook"])
            return []
        reports = []
        for row in proposal["definitions"]:
            catalog.register(row)
            report = catalog.preview(row["id"], row["version"], events)
            catalog.activate(row["id"], row["version"], approval=report["digest"])
            reports.append(report)
        return reports

    def review(self, proposal, events):
        if _digest(proposal) not in self._drafts or proposal["revision"] != self.catalog.revision:
            raise ValueError("unrecognized or stale draft")
        if proposal["reason"] == "contract" and (
            proposal["evidence"]["missing"] or not proposal["definitions"]
        ):
            raise ValueError("missing capability or no compatible change")
        samples = deepcopy(list(events))
        reports = self._stage(deepcopy(self.catalog), proposal, samples)
        token = _digest([proposal, reports])
        self._reviews[token] = (deepcopy(proposal), samples)
        return {"digest": token, "reports": reports}

    def apply(self, digest):
        proposal, events = self._reviews.pop(digest, (None, None))
        if not proposal or proposal["revision"] != self.catalog.revision:
            raise ValueError("review required for current revision")
        if proposal["reason"] == "pause":
            self.retire(proposal["evidence"]["hook"])
            return
        before = {r["id"]: self.catalog.status(r["id"])["version"] for r in proposal["definitions"]}
        self._stage(self.catalog, proposal, events)
        self._changes.append((proposal["definitions"], before))

    def rollback(self):
        if not self._changes:
            raise ValueError("no applied update")
        rows, before = self._changes[-1]
        for catalog in (deepcopy(self.catalog), self.catalog):
            for row in reversed(rows):
                key = row["id"]
                if catalog.status(key)["version"] != row["version"]:
                    raise ValueError("changed since update")
                if before[key] is None:
                    catalog.deactivate(key)
                else:
                    catalog.rollback(key)
        self._changes.pop()

    def retire(self, identifier):
        version = self.catalog.status(identifier)["version"]
        if version is None:
            raise ValueError("not active")
        self.catalog.deactivate(identifier)
        self._retired[identifier] = version

    def restore(self, identifier):
        if identifier not in self._retired or self.catalog.status(identifier)["active"]:
            raise ValueError("not retired")
        self.catalog.activate(identifier, self._retired[identifier])
        self._retired.pop(identifier)
