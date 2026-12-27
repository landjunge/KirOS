"""Declarative, in-memory fixture registry. No imports or effects from definitions."""

import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime

_COMMON = {"id", "kind", "version", "origin", "schema", "description", "name"}
_FIELDS = {
    "skill": {
        "action",
        "cost",
        "retryable",
        "rights",
        "adapter",
        "adapter_version",
        "capability",
        "provider",
        "platform",
    },
    "workflow": {"steps", "budget", "rights"},
    "hook": {
        "source",
        "scope",
        "event",
        "workflow",
        "workflow_version",
        "worker",
        "workers",
        "team",
        "mode",
        "filters",
        "priority",
        "after",
        "alternates",
    },
}
_BINDING = ("adapter", "adapter_version", "capability", "platform", "provider")


def _digest(obj):
    raw = json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _text(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError("non-empty identifier required")
    return value


def _integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError("invalid version or limit")
    return value


def _names(values, *, required=False):
    if not isinstance(values, list) or (required and not values):
        raise ValueError("expected list")
    if len({_text(v) for v in values}) != len(values):
        raise ValueError("duplicate name")
    return values


def _check(row):
    kind = row.get("kind")
    if not isinstance(kind, str) or kind not in _FIELDS or row.keys() - _COMMON - _FIELDS[kind]:
        raise ValueError("unknown definition kind or field")
    _text(row.get("id"))
    _integer(row.get("version"), 1)
    if _integer(row.get("schema", 1)) != 1:
        raise ValueError("unsupported schema")
    for field in ("origin", "name", "description"):
        if field in row:
            _text(row[field])
    if kind in ("workflow", "skill"):
        _names(row.get("rights"))
    if kind == "skill":
        _text(row.get("action"))
        _integer(row.get("cost"))
        if type(row.get("retryable", False)) is not bool:
            raise ValueError("invalid retry policy")
        if any(k in row for k in _BINDING):
            for field in _BINDING:
                _text(row.get(field))
    elif kind == "workflow":
        _integer(row.get("budget"))
        if not isinstance(row.get("steps"), list) or not row["steps"]:
            raise ValueError("empty workflow")
        names = set()
        for step in row["steps"]:
            if not isinstance(step, dict) or set(step) != {"id", "skill", "version", "target"}:
                raise ValueError("invalid step")
            _integer(step["version"], 1)
            for field in ("id", "skill", "target"):
                _text(step[field])
            if step["id"] in names:
                raise ValueError("duplicate step")
            names.add(step["id"])
    else:
        for field in ("workflow", "source", "scope", "event"):
            _text(row.get(field))
        _integer(row.get("workflow_version"), 1)
        _integer(row.get("priority", 0))
        _names(row.get("after", []))
        _names(row.get("alternates", []))
        if row.get("mode", "exclusive") not in ("exclusive", "multiple"):
            raise ValueError("unknown mode")
        if len(row.keys() & {"worker", "workers", "team"}) != 1:
            raise ValueError("choose one assignment")
        if "workers" in row:
            _names(row["workers"], required=True)
        else:
            _text(row.get("worker", row.get("team")))
        filters = row.get("filters", {})
        if not isinstance(filters, dict):
            raise ValueError("invalid filters")
        for key, value in filters.items():
            _text(key)
            if type(value) not in (str, bool, int):
                raise ValueError("only scalar equality filters supported")


def _channel(hook):
    return hook["source"], hook["scope"], hook["event"]


def _overlap(a, b):
    left, right = a.get("filters", {}), b.get("filters", {})
    return _channel(a) == _channel(b) and all(
        _digest(left[k]) == _digest(right[k]) for k in left.keys() & right.keys()
    )


def _matches(hook, event):
    fields = event.get("fields", {})
    return _channel(hook) == (event["source"], event["scope"], event["kind"]) and all(
        k in fields and _digest(fields[k]) == _digest(v) for k, v in hook.get("filters", {}).items()
    )


class Catalog:
    """One single-writer fixture workspace, with immutable versions and pinned dependencies."""

    def __init__(self):
        self._rows = {}
        self._active = {}
        self._approved = set()
        self._retired = {}
        self._previous = {}
        self._teams = {}
        self._probes = {}
        self._last = {}
        self._revision = 0
        self._reviews = {}

    @property
    def revision(self):
        return self._revision

    def _changed(self):
        self._revision += 1
        self._reviews.clear()

    def register(self, definition):
        if not isinstance(definition, dict):
            raise ValueError("expected definition")
        row = deepcopy(definition)
        _check(row)
        key = (row["id"], row["version"])
        if key in self._rows:
            if _digest(self._rows[key]) != _digest(row):
                raise ValueError("version is immutable")
            return
        if any(i == key[0] and r["kind"] != row["kind"] for (i, _), r in self._rows.items()):
            raise ValueError("identifier already owned by another catalog")
        self._rows[key] = row
        self._changed()

    def definitions(self):
        return deepcopy(list(self._rows.values()))

    def status(self, identifier):
        version = self._active.get(identifier)
        return {
            "id": identifier,
            "active": version is not None,
            "version": version,
            "versions": sorted(v for (i, v) in self._rows if i == identifier),
            "last": deepcopy(self._last.get(identifier)),
        }

    def assign_team(self, identifier, workers):
        _text(identifier)
        _names(workers, required=True)
        if any(r.get("team") == identifier for r in self._hooks(self._active)):
            raise ValueError("active team must be changed via a new assignment")
        self._teams[identifier] = workers.copy()
        self._changed()

    def record_probe(
        self, adapter, version, capability, *, platform, provider, source, handoff, effect, reply
    ):
        """Register one observed capability, never infer additional rights or versions."""
        key = tuple(_text(s) for s in (adapter, version, capability, platform, provider))
        passed = all(x is True for x in (handoff, effect, reply))
        self._probes[key] = dict(zip(_BINDING, key, strict=True)) | {
            "source": _text(source),
            "handoff": handoff is True,
            "effect": effect is True,
            "reply": reply is True,
            "passed": passed,
            "at": datetime.now(UTC).isoformat(),
        }
        self._changed()
        return passed

    def matrix(self):
        return deepcopy(list(self._probes.values()))

    def affected(self, adapter):
        """Reverse dependencies, including drafts needing compatibility checks."""
        impacted = {r["id"] for r in self._rows.values() if r.get("adapter") == adapter}
        impacted.update(
            r["id"]
            for r in self._rows.values()
            if any(s["skill"] in impacted for s in r.get("steps", []))
        )
        impacted.update(r["id"] for r in self._rows.values() if r.get("workflow") in impacted)
        return sorted(impacted)

    def _lookup(self, identifier, version, kind=None):
        key = (_text(identifier), _integer(version, 1))
        row = self._rows.get(key)
        if not row or (kind and (row["kind"] != kind or key not in self._approved)):
            raise ValueError(f"missing or unapproved {kind or 'definition'}: {identifier}")
        return row

    def _hooks(self, active):
        return [self._rows[k] for k in active.items() if self._rows[k]["kind"] == "hook"]

    def _skill(self, skill):
        if "adapter" in skill:
            key = tuple(skill[field] for field in _BINDING)
            if not self._probes.get(key, {}).get("passed"):
                raise ValueError("missing or failed capability probe")

    def _workflow(self, flow):
        steps = []
        for ref in flow["steps"]:
            skill = self._lookup(ref["skill"], ref["version"], "skill")
            self._skill(skill)
            if not set(skill["rights"]).issubset(flow["rights"]):
                raise ValueError("insufficient workflow rights")
            steps.append(
                {
                    "id": ref["id"],
                    "target": ref["target"],
                    "action": skill["action"],
                    "rights": skill["rights"],
                    "cost": skill["cost"],
                    "skill": skill["id"],
                    "skill_version": skill["version"],
                    **{k: skill[k] for k in (*_BINDING, "retryable") if k in skill},
                }
            )
        if len({(s["action"], s["target"]) for s in steps}) != len(steps):
            raise ValueError("duplicate action and target")
        if sum(s["cost"] for s in steps) > flow["budget"]:
            raise ValueError("workflow exceeds budget")
        return {
            "id": flow["id"],
            "version": flow["version"],
            "steps": steps,
            "budget": flow["budget"],
            "rights": flow["rights"],
        }

    def _plans(self, hook):
        flow = self._lookup(hook["workflow"], hook["workflow_version"], "workflow")
        plan = self._workflow(flow)
        workers = (
            self._teams.get(hook["team"])
            if "team" in hook
            else hook.get("workers", [hook.get("worker")])
        )
        if not workers or (len(workers) > 1 and hook.get("mode") != "multiple"):
            raise ValueError("missing team or ambiguous exclusive assignment")
        resolved = []
        for worker in workers:
            steps = [s | {"target": s["target"].replace("{worker}", worker)} for s in plan["steps"]]
            if len({(s["action"], s["target"]) for s in steps}) != len(steps):
                raise ValueError("duplicate action and resolved target")
            resolved.append(
                plan | {"worker": worker, "steps": steps, "alternates": hook.get("alternates", [])}
            )
        return resolved

    @staticmethod
    def _ordered(hooks):
        waiting = {h["id"]: h for h in hooks}
        order = []
        while waiting:
            ready = [h for h in waiting.values() if not waiting.keys() & set(h.get("after", []))]
            if not ready:
                raise ValueError("cyclic hook dependencies")
            first = min(ready, key=lambda h: (-h.get("priority", 0), h["id"]))
            order.append(waiting.pop(first["id"]))
        return order

    def _validate(self, row):
        if row["kind"] == "skill":
            self._skill(row)
            return
        if row["kind"] == "workflow":
            self._workflow(row)
            return
        plans = self._plans(row)
        hooks = self._hooks(self._active | {row["id"]: row["version"]})
        self._ordered(hooks)
        for hook in hooks:
            if not set(hook.get("after", [])).issubset(
                {h["id"] for h in hooks if _channel(h) == _channel(hook)}
            ):
                raise ValueError("missing hook prerequisite")
            if hook["id"] == row["id"] or not _overlap(hook, row):
                continue
            existing = self._plans(hook)
            if row.get("origin") and row["origin"] == hook.get("origin"):
                raise ValueError("duplicate source owner")
            if _digest(plans) == _digest(existing):
                continue
            if row["workflow"] == hook["workflow"]:
                raise ValueError("overlapping assignments; use one multiple hook")
            targets = {s["target"] for plan in plans for s in plan["steps"]}
            if any(s["target"] in targets for plan in existing for s in plan["steps"]):
                raise ValueError("conflicting effects on shared target")

    def preview(self, identifier, version, events):
        """Compare routing without invoking an adapter or writing last-trigger metadata."""
        new = self._lookup(identifier, version)
        self._validate(new)
        active = self._active.get(identifier)
        old = self._rows.get((identifier, active))
        cases = []
        if new["kind"] == "hook":
            for event in events:
                before = self._plans(old) if old and _matches(old, event) else []
                after = self._plans(new) if _matches(new, event) else []
                cases.append({"event": event["id"], "before": before, "after": after})
            if not any(c["after"] for c in cases):
                raise ValueError("missing positive fixture")
        report = {"revision": self._revision, "before": old, "after": new, "cases": cases}
        token = _digest(report)
        self._reviews[token] = (identifier, version)
        return deepcopy(report | {"digest": token})

    def activate(self, identifier, version, *, approval=None):
        row = self._lookup(identifier, version)
        self._validate(row)
        current = self._active.get(identifier)
        if current == version:
            return
        if current is not None or self._retired.get(identifier, version) != version:
            if self._reviews.get(approval) != (identifier, version):
                raise ValueError("review the exact revision before switching")
        if current is not None:
            self._previous.setdefault(identifier, []).append(current)
        self._active[identifier] = version
        self._approved.add((identifier, version))
        self._changed()

    def migrate(self, identifier, version, events):
        """Only switch equivalent hooks after shadow comparison of supplied cases."""
        if identifier not in self._active:
            raise ValueError("no original assignment")
        report = self.preview(identifier, version, events)
        old, new = report["before"], report["after"]
        if old["kind"] != "hook":
            raise ValueError("migration expects a hook")
        routes = ("source", "scope", "event", "origin", "filters", "priority", "mode", "after")
        if any(_digest(old.get(k)) != _digest(new.get(k)) for k in routes) or any(
            c["before"] != c["after"] for c in report["cases"]
        ):
            raise ValueError("shadow comparison failed")
        self.activate(identifier, version, approval=report["digest"])
        return report

    def rollback(self, identifier):
        history = self._previous.get(identifier)
        if not history or identifier not in self._active:
            raise ValueError("no previous active version")
        self._validate(self._lookup(identifier, history[-1]))
        self._active[identifier] = history.pop()
        self._changed()

    def deactivate(self, identifier):
        if identifier not in self._active:
            return
        for key in self._approved:
            row = self._rows[key]
            if row["id"] not in self._active:
                continue
            if (
                row.get("workflow") == identifier
                or identifier in row.get("after", [])
                or any(step["skill"] == identifier for step in row.get("steps", []))
            ):
                raise ValueError("definition is still referenced")
        self._retired[identifier] = self._active.pop(identifier)
        self._approved = {k for k in self._approved if k[0] != identifier}
        self._previous.pop(identifier, None)
        self._changed()

    def explain(self, event):
        for field in ("id", "kind", "scope", "source"):
            _text(event.get(field))
        if not isinstance(event.get("fields", {}), dict):
            raise ValueError("invalid event fields")
        plans, reasons, seen, selected = [], [], {}, {}
        for hook in self._ordered(self._hooks(self._active)):
            if hook["scope"] != event["scope"]:
                continue
            reason = "filtered"
            if _matches(hook, event):
                if not set(hook.get("after", [])).issubset(selected):
                    reason = "prerequisite skipped"
                else:
                    after = sorted({selected[k] for k in hook.get("after", [])})
                    reason = "duplicate"
                    for plan in self._plans(hook):
                        key = _digest([plan, after])
                        if key not in seen:
                            reason = "matched"
                            plans.append(
                                deepcopy(
                                    plan
                                    | {
                                        "hook": hook["id"],
                                        "hook_version": hook["version"],
                                        "after": after,
                                    }
                                )
                            )
                            seen[key] = hook["id"]
                        selected[hook["id"]] = seen[key]
            reasons.append(
                {
                    "id": hook["id"],
                    "version": hook["version"],
                    "event": event["id"],
                    "reason": reason,
                }
            )
        return {"plans": plans, "reasons": reasons}

    def match(self, event):
        report = self.explain(event)
        for result in report["reasons"]:
            self._last[result["id"]] = result
        return report["plans"]
