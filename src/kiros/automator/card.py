"""One command surface shared by the lab UI and a structured language client."""

from copy import deepcopy
from uuid import uuid4

from .catalog import Catalog
from .fixtures import SCOPE, SPECS, WORKERS, Sandbox, completion, spec
from .runtime import Engine
from .worker import FixtureWorker, observe

CARD = {
    "schema": "kiros.automator.card.v1",
    "mode": "fixture",
    "commands": {
        "list": "Kataloge und laufende Aufträge anzeigen",
        "explain": "Quelle, Bedingungen und letzte Entscheidung erklären",
        "preview": "Entwurf prüfen und erwartete Wirkungen anzeigen",
        "test": "Entwurf im leeren Testbereich ausführen",
        "activate": "Exakt geprüften Entwurf für die Simulation übernehmen",
        "rollback": "Letzte Zuordnung wiederherstellen oder deaktivieren",
        "trigger": "Ein Testereignis einliefern",
        "advance": "Nächsten Schritt ausführen",
        "pause": "Vor dem nächsten Schritt anhalten",
        "resume": "Pausierten Auftrag fortsetzen",
        "stop": "Auftrag stoppen",
    },
    "inputs": {
        "template": "id",
        "version": "positive integer",
        "worker": "fixture worker",
        "steps": "ordered step IDs",
        "run": "run ID",
        "expected_step": "required zero-based step index for advance",
        "event_id": "optional occurrence ID",
    },
    "required": {
        "list": [],
        "explain": ["template"],
        **{
            k: ["template", "version"]
            for k in ("preview", "test", "activate", "rollback", "trigger")
        },
        **{k: ["run"] for k in ("stop", "pause", "resume")},
        "advance": ["run", "expected_step"],
    },
    "effects": "Nur simulierte Daten. Kosten in Testpunkten.",
}
CONTROL = ("pause", "resume", "advance", "stop")


def event_for(template, occurrence):
    if template["id"] == "finish":
        binding = {"task_id": occurrence, "role": "worker", "session_id": "fixture-session"}
        return completion(
            binding
            | dict(
                state="completed", outcome="success", event_seq=1, execution_outcome_unknown=False
            ),
            binding,
        )
    return dict(
        id=occurrence,
        kind=template["kind"],
        source=template["source"],
        scope=SCOPE,
        fields=template["filters"].copy(),
    )


def draft(template, worker, order):
    """Compile a fresh, isolated candidate. Never edit the active route in place."""
    if worker not in WORKERS or (template["id"] in ("prices", "vault") and worker != "Hausmeister"):
        raise ValueError("Für diese Pflege ist der Hausmeister zuständig.")
    steps = template["steps"]
    if order != list(SPECS[template["id"]][-1]) and not (
        template["id"] == "prices" and order == ["prices.baseline", "prices.read", "prices.diff"]
    ):
        raise ValueError("Abhängigkeit verletzt. Zuerst Quelle prüfen, dann Wirkung bestätigen.")
    steps = sorted(steps, key=lambda s: order.index(s["id"]))
    cat = Catalog()
    version = template["version"] + 1
    origin = template["origin"]
    refs = []
    for step in steps:
        key = "skill." + step["id"]
        cat.register(
            dict(
                kind="skill",
                id=key,
                version=1,
                action=step["action"],
                cost=step["cost"],
                rights=step["rights"],
                origin=origin,
            )
        )
        cat.activate(key, 1)
        refs.append(dict(id=step["id"], skill=key, version=1, target=step["target"]))
    name = template["id"]
    cat.register(
        dict(
            kind="workflow",
            id=name,
            version=version,
            steps=refs,
            budget=template["budget"],
            rights=sorted({r for s in steps for r in s["rights"]}),
            origin=origin,
        )
    )
    cat.activate(name, version)
    hook = "hook." + name
    cat.register(
        dict(
            kind="hook",
            id=hook,
            version=version,
            source=template["source"],
            scope=SCOPE,
            event=template["kind"],
            filters=template["filters"],
            workflow=name,
            workflow_version=version,
            worker=worker,
            origin=origin,
            priority=10,
        )
    )
    cat.activate(hook, version)
    return cat


def probe(template, catalog):
    event = event_for(template, "trial")
    (plan,) = catalog.match(event)
    owner = Sandbox()
    endpoint = FixtureWorker(plan["worker"], owner)
    trial = FixtureWorker(plan["worker"], Sandbox())
    for step in plan["steps"]:
        if not observe(catalog, trial, step):
            raise ValueError("Übergabe, Wirkung oder Rückantwort unbestätigt.")
    engine = Engine(":memory:", endpoint.dispatch)
    try:
        run = engine.submit(event, plan)
        for _ in plan["steps"]:
            state = engine.advance(run)
        if (
            state["state"] != "completed"
            or engine.submit(event, plan) != run
            or owner.effects != [(s["action"], plan["worker"]) for s in plan["steps"]]
            or catalog.match(event | {"scope": "foreign"})
        ):
            raise ValueError("Test nicht bestanden")
        return state["receipts"]
    finally:
        engine.close()


class Lab:
    """Single-writer, ephemeral demo. Only registered fixture actions can execute."""

    def __init__(self):
        self.templates = {
            name: spec(name)
            | dict(
                version=1,
                active=False,
                tested=False,
                previewed=False,
                last_status="inaktiv",
                last_reason="Noch nicht ausgelöst",
            )
            for name in SPECS
        }
        self.routes = {}
        self.history = {name: [] for name in SPECS}
        self.drafts = {}
        self.runs = {}
        self.owners = {}
        self.engine = Engine(":memory:", self._dispatch)
        self.engine.limit(SCOPE, 100)
        self.endpoints = {}

    def _dispatch(self, step, key, worker):
        return self.endpoints[key].dispatch(step, key, worker)

    def close(self):
        self.engine.close()

    def snapshot(self, message=""):
        runs = []
        for rid, info in reversed(self.runs.items()):
            state = self.engine.status(rid)
            state.update(info)
            if state["state"] == "completed":
                state["result"] = self.owners[rid].result(info["template"])
            state["trace"] = self.endpoints[state["keys"][0]].trace
            state["allowed"] = {
                "ready": ["advance", "pause", "stop"],
                "paused": ["resume", "stop"],
            }.get(state["state"], [])
            runs.append(state)
        return deepcopy(
            dict(
                card=CARD,
                templates=list(self.templates.values()),
                workers=list(WORKERS),
                runs=runs,
                message=message,
                catalog=[d for c in self.routes.values() for d in c.definitions()],
                compatibility=[p for c in self.routes.values() for p in c.matrix()],
            )
        )

    def command(self, request):
        action = request["action"]
        if action == "list":
            return self.snapshot()
        if action in CONTROL:
            rid = request["run"]
            info = self.runs[rid]
            if request.get("template", info["template"]) != info["template"]:
                raise ValueError("Lauf und Vorlage stimmen nicht überein.")
            if action == "advance" and (
                type(request.get("expected_step")) is not int
                or request["expected_step"] != self.engine.status(rid)["step"]
            ):
                raise ValueError("Schritt bereits geändert. Lauf neu lesen.")
            result = getattr(self.engine, action)(rid)
            template = self.templates[info["template"]]
            if template.get("last_run") == rid:
                template["last_status"] = result["state"]
            return self.snapshot("Lauf · " + result["state"])
        name = request["template"]
        t = self.templates[name]
        if action == "explain":
            return self.snapshot(f"{t['origin']} · {t['last_reason']} · {t['last_status']}")
        if type(request.get("version")) is not int or request["version"] != t["version"]:
            raise ValueError("Version geändert. Bitte neu laden.")
        worker = request.get("worker", t["worker"])
        order = request.get("steps", [s["id"] for s in t["steps"]])
        selection = (worker, order)
        if action == "preview":
            cat = draft(t, worker, order)
            (plan,) = cat.explain(event_for(t, "preview"))["plans"]
            self.drafts[name] = (deepcopy(selection), cat)
            t.update(previewed=True, tested=False, proof=[])
            return self.snapshot(
                f"{worker} · {', '.join(plan['rights'])} · "
                f"max. {plan['budget']} Testpunkte · keine Ausführung"
            )
        if action in ("test", "activate"):
            if name not in self.drafts or self.drafts[name][0] != selection:
                raise ValueError("Bitte genau diese Zuordnung zuerst in der Vorschau prüfen.")
            cat = self.drafts[name][1]
            if action == "test":
                t["tested"] = False
                t["proof"] = probe(t, cat)
                t["tested"] = True
                return self.snapshot("Isolierter Test bestanden · " + " / ".join(t["proof"]))
            if not t["tested"]:
                raise ValueError("Isolierter Test fehlt.")
            self.history[name].append((t["worker"], t["steps"], self.routes.get(name)))
            self.routes[name] = cat
            t.update(
                worker=worker,
                steps=sorted(t["steps"], key=lambda s: order.index(s["id"])),
                active=True,
                version=t["version"] + 1,
                previewed=False,
                tested=False,
            )
            self.drafts.pop(name)
            return self.snapshot("Im Testbereich aktiviert.")
        if action == "rollback" and self.history[name]:
            previous, old_steps, cat = self.history[name].pop()
            if cat:
                self.routes[name] = cat
            else:
                self.routes.pop(name)
            self.drafts.pop(name, None)
            t.update(
                worker=previous,
                steps=old_steps,
                active=bool(cat),
                version=t["version"] + 1,
                previewed=False,
                tested=False,
                proof=[],
            )
            return self.snapshot("Vorherige Zuordnung wiederhergestellt.")
        if action == "trigger" and t["active"]:
            if worker != t["worker"] or order != [s["id"] for s in t["steps"]]:
                raise ValueError("Nur die aktive Zuordnung kann auslösen.")
            occurrence = request.get("event_id", uuid4().hex)
            if not isinstance(occurrence, str) or not occurrence or len(occurrence) > 128:
                raise ValueError("Ereignis-ID fehlt.")
            event = event_for(t, occurrence)
            (plan,) = self.routes[name].match(event)
            rid = self.engine.submit(event, plan)
            new = rid not in self.runs
            if new:
                self.runs[rid] = dict(template=name, steps=plan["steps"], occurrence=occurrence)
                self.owners[rid] = Sandbox()
                endpoint = FixtureWorker(plan["worker"], self.owners[rid])
                for key in self.engine.status(rid)["keys"]:
                    self.endpoints[key] = endpoint
            reason = "Filter erfüllt" if new else "Duplikat unterdrückt"
            t.update(last_run=rid, last_reason=reason, last_status=self.engine.status(rid)["state"])
            return self.snapshot(reason)
        raise ValueError("Aktion nicht verfügbar.")
