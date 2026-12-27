"""Closed fixture contracts. No shell, network, credentials or application handles."""

from copy import deepcopy

SCOPE = "demo-project"
WORKERS = ("Codex", "Claude", "Grok Build", "Qwen", "OpenCode", "KirOS", "Hausmeister")
# Stable provenance, not another installation of the original trigger.
SPECS = {
    "finish": (
        "Abschluss in ThreadDesk ablegen",
        "KiraBridge",
        "completion",
        "KiraBridge@0d130090/completion_handoff.py",
        {"state": "completed", "role": "worker"},
        ("td.record", "td.verify", "kb.ack"),
    ),
    "checks": (
        "Fehler dem Worker zuordnen",
        "GitHub",
        "check_run",
        "ThreadDesk@3bbaf5e/github.status",
        {"conclusion": "failure", "head": "demo-head"},
        ("ci.resolve", "ci.assign"),
    ),
    "cards": (
        "App-Karte nach Update prüfen",
        "AppAtlas",
        "app.updated",
        "AppAtlas@01c8d0f/appatlas/verify.py",
        {"platform": "fixture"},
        ("app.inspect", "app.verify"),
    ),
    "prices": (
        "Modellpreise vergleichen",
        "TollGate",
        "schedule",
        "TollGate@291b28d/hausmeister/pipeline.py",
        {"due": True},
        ("prices.read", "prices.baseline", "prices.diff"),
    ),
    "vault": (
        "Papierkorb prüfen",
        "4AllPass",
        "cleanup.preview",
        "4AllPass@464e5ad3/cleanup.ts",
        {"owner": "demo"},
        ("vault.preview", "vault.mark"),
    ),
}
TARGETS = {
    "td": "ThreadDesk",
    "kb": "Koordination",
    "ci": "GitHub",
    "app": "AppAtlas",
    "prices": "TollGate",
    "vault": "4AllPass",
}
WRITES = {"td.record", "kb.ack", "ci.assign", "vault.mark"}


def spec(name):
    title, source, kind, origin, filters, actions = SPECS[name]
    steps = []
    for action in actions:
        target = TARGETS[action.split(".")[0]]
        rights = [target + (".simulate" if action in WRITES else ".read")]
        steps.append(dict(id=action, action=action, target=target, rights=rights, cost=1))
    return dict(
        id=name,
        title=title,
        source=source,
        kind=kind,
        scope=SCOPE,
        origin=origin,
        filters=filters.copy(),
        steps=steps,
        team="Demo",
        budget=len(steps),
        worker="Hausmeister" if name in ("prices", "vault") else "Codex",
    )


def completion(payload, binding):
    """Adapt only the identity and outcome subset of completion_payload, never its text."""
    if (
        not binding.get("session_id")
        or not binding.get("task_id")
        or any(payload.get(k) != binding[k] for k in ("session_id", "task_id"))
        or binding.get("role") != "worker"
        or payload.get("role", "worker") != "worker"
        or payload.get("state") != "completed"
        or payload.get("outcome") != "success"
        or payload.get("execution_outcome_unknown") is not False
        or type(payload.get("event_seq")) is not int
        or payload["event_seq"] < 1
    ):
        raise ValueError("Keine bestätigte Worker-Rückgabe")
    return dict(
        id=f"{payload['task_id']}:{payload['event_seq']}",
        source="KiraBridge",
        scope=SCOPE,
        kind="completion",
        fields={"state": "completed", "role": "worker", "session_id": binding["session_id"]},
    )


def price_diff(before, offers):
    changes = {}
    for model in sorted(before.keys() | offers.keys()):
        old, new = before.get(model), offers.get(model)
        if model not in offers:
            state = "model_missing"
        elif type(new) is not int or new < 0 or (old is not None and new > 2 * old):
            state = "held"
        elif old == new:
            continue
        else:
            state = "added" if old is None else "changed"
        changes[model] = {"old": old, "new": new, "status": state}
    return changes


def candidates(entries, *, retention=False):
    """Only vault-owner verdicts. Opaque equality classes cover the whole login."""
    if retention:
        return []
    keep = set()
    result = []
    for item in entries:
        if item.get("owner") != "demo" or item.get("protected"):
            continue
        verdict = item.get("verdict")
        group = item.get("exact_group")
        if verdict in ("invalid_confirmed", "superseded_confirmed"):
            result.append(item["id"])
        elif verdict == "valid" and group:
            if group in keep:
                result.append(item["id"])
            keep.add(group)
    return result


class Sandbox:
    """One synthetic owner ledger per scenario. No user-defined action dispatch."""

    def __init__(self):
        self.board = {}
        self.receipts = {}
        self.effects = []
        self.entries = [
            {"id": name, "owner": "demo", "exact_group": group, "verdict": state}
            for name, group, state in [
                ("original", "a", "valid"),
                ("duplicate", "a", "valid"),
                ("different", "b", "valid"),
                ("timeout", "c", "network"),
                ("revoked", "d", "invalid_confirmed"),
            ]
        ]
        self.retention = False
        self.trash = set()
        self.offers = {"standard": 12, "review": 500, "new": 3}
        self.previous = {"standard": 10, "review": 10, "retired": 1}
        self.head = "demo-head"
        self.check_head = "demo-head"
        self.card = "fixture-v2"
        self.expected_card = "fixture-v2"
        self.context = {}

    def execute(self, step, key, worker):
        action = step["action"]
        if key in self.receipts:
            return self.receipts[key]
        if worker not in WORKERS:
            raise ValueError("Unbekannter Worker")
        ctx = self.context
        if action == "td.record":
            self.board[key] = {"thread_id": SCOPE, "entry_type": "result", "actor": worker}
            ctx["entry"] = key
        elif action == "td.verify":
            if self.board[ctx["entry"]]["thread_id"] != SCOPE:
                raise RuntimeError("ThreadDesk-Ziel unklar")
            ctx["verified"] = True
        elif action == "kb.ack":
            if not ctx.get("verified"):
                raise RuntimeError("Rücklesung fehlt")
            ctx["ack"] = ctx["entry"]
        elif action == "ci.resolve":
            if self.head != self.check_head:
                raise RuntimeError("Veralteter Commit")
            ctx["route"] = (worker, self.head)
        elif action == "ci.assign":
            if ctx["route"] != (worker, self.head) or self.head != self.check_head:
                raise RuntimeError("Zuordnung geändert")
            ctx["assignment"] = ctx["route"]
        elif action == "app.inspect":
            ctx["fingerprint"] = self.card
        elif action == "app.verify":
            if self.expected_card != ctx["fingerprint"] or self.card != self.expected_card:
                raise RuntimeError("Karte inkompatibel")
            ctx["verified"] = True
        elif action == "prices.read":
            ctx["source"] = deepcopy(self.offers)
        elif action == "prices.baseline":
            ctx["baseline"] = deepcopy(self.previous)
        elif action == "prices.diff":
            ctx["diff"] = price_diff(ctx["baseline"], ctx["source"])
        elif action == "vault.preview":
            ctx["snapshot"] = deepcopy(self.entries)
            ctx["selection"] = candidates(self.entries, retention=self.retention)
        elif action == "vault.mark":
            if ctx["snapshot"] != self.entries or self.retention:
                raise RuntimeError("Vorschau veraltet")
            self.trash.update(ctx["selection"])
        else:
            raise ValueError("Aktion außerhalb der Simulation")
        self.effects.append((action, worker))
        self.receipts[key] = f"{worker} · {action} · {len(self.receipts) + 1}"
        return self.receipts[key]

    def result(self, name):
        """Read only allowlisted result fields. Do not expose a vault snapshot."""
        ctx = self.context
        if name == "finish":
            return {
                "Projekt": self.board[ctx["ack"]]["thread_id"],
                "Einträge": len(self.board),
                "Rückmeldung": "quittiert",
            }
        if name == "checks":
            worker, head = ctx["assignment"]
            return {"Worker": worker, "Commit": head}
        if name == "cards":
            return {"App-Version": ctx["fingerprint"], "Karte geprüft": ctx["verified"]}
        if name == "prices":
            return {"Quelle": "fixture://offers", "Änderungen": ctx["diff"]}
        if name == "vault":
            return {
                "Markiert": len(self.trash),
                "Beibehalten": len(self.entries) - len(self.trash),
                "Gelöscht": 0,
            }
        raise ValueError("Keine solche Vorlage")
