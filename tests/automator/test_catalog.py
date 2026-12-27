"""Contract checks for the isolated Automator catalogs. No live probes."""

from unittest import TestCase

from kiros.automator.catalog import Catalog

SKILL = dict(kind="skill", id="save", version=1, action="td.save", rights=["write"], cost=2)
STEP = dict(id="record", skill="save", version=1, target="board")
FLOW = dict(kind="workflow", id="finish", version=1, steps=[STEP], rights=["write"], budget=3)
HOOK = dict(
    kind="hook",
    id="on_end",
    version=1,
    source="kb",
    scope="demo",
    event="completed",
    workflow="finish",
    workflow_version=1,
    worker="w1",
    filters={"confirmed": True},
)
EVENT = dict(id="evt1", source="kb", scope="demo", kind="completed", fields={"confirmed": True})


class CatalogTest(TestCase):
    def setUp(self):
        self.catalog = Catalog()

    def install(self, *rows):
        for row in rows:
            self.catalog.register(row)
            self.catalog.activate(row["id"], row["version"])

    def test_strict_declarations_and_immutable_versions(self):
        for row in (
            SKILL | {"cost": True},
            SKILL | {"schema": 2},
            SKILL | {"shell": "blocked"},
            FLOW | {"steps": [STEP, STEP]},
            HOOK | {"team": "other"},
            HOOK | {"filters": {"hello": []}},
            SKILL | {"adapter": "unknown"},
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.catalog.register(row)
        self.install(SKILL, SKILL)
        self.catalog.definitions()[0]["rights"].clear()
        self.assertEqual(self.catalog.definitions(), [SKILL])
        with self.assertRaises(ValueError):
            self.catalog.register(SKILL | {"cost": 3})
        with self.assertRaises(ValueError):
            self.catalog.register(HOOK | {"id": "save", "version": 2})

    def test_bound_rights_and_cost(self):
        self.catalog.register(FLOW)
        with self.assertRaisesRegex(ValueError, "unapproved"):
            self.catalog.activate("finish", 1)
        self.install(SKILL)
        with self.assertRaisesRegex(ValueError, "rights"):
            self.install(FLOW | {"id": "less", "rights": []})
        with self.assertRaisesRegex(ValueError, "budget"):
            self.install(FLOW | {"id": "cheap", "budget": 1})
        self.install(FLOW, HOOK)
        with self.assertRaisesRegex(ValueError, "referenced"):
            self.catalog.deactivate("save")
        self.catalog.deactivate("on_end")
        self.assertFalse(self.catalog.match(EVENT))
        self.assertEqual(len(self.catalog.definitions()), 5)

    def test_probe_matrix_and_transitive_drift(self):
        args = dict(
            platform="fixture",
            provider="sim",
            source="help@fixture",
            handoff=True,
            effect=True,
            reply=True,
        )
        binding = dict(
            adapter="demo-cli",
            adapter_version="1.0",
            capability="save",
            platform="fixture",
            provider="sim",
        )
        self.catalog.register(SKILL | binding)
        for version, changes in (
            ("2.0", {}),
            ("1.0", {"reply": False}),
            ("1.0", {"provider": "other"}),
        ):
            self.catalog.record_probe("demo-cli", version, "save", **(args | changes))
            with self.assertRaisesRegex(ValueError, "probe"):
                self.catalog.activate("save", 1)
        self.catalog.record_probe("demo-cli", "1.0", "save", **args)
        self.catalog.activate("save", 1)
        self.install(FLOW, HOOK)
        self.assertEqual(self.catalog.affected("demo-cli"), ["finish", "on_end", "save"])
        self.assertEqual(self.catalog.affected("unknown"), [])
        self.assertEqual(self.catalog.match(EVENT)[0]["steps"][0]["adapter_version"], "1.0")
        self.catalog.record_probe("demo-cli", "1.0", "save", **(args | {"effect": False}))
        with self.assertRaisesRegex(ValueError, "probe"):
            self.catalog.match(EVENT)
        self.assertEqual(len(self.catalog.matrix()), 3)

    def test_match_filters_scope_and_dedup(self):
        self.install(SKILL, FLOW, HOOK, HOOK | {"id": "also", "priority": 2})
        self.assertFalse(self.catalog.match(EVENT | {"scope": "foreign"}))
        self.assertIsNone(self.catalog.status("on_end")["last"])
        self.assertFalse(self.catalog.match(EVENT | {"fields": {"confirmed": 1}}))
        self.assertEqual(self.catalog.status("on_end")["last"]["reason"], "filtered")
        self.assertEqual([p["hook"] for p in self.catalog.match(EVENT)], ["also"])
        self.assertEqual(self.catalog.status("on_end")["last"]["reason"], "duplicate")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.install(HOOK | {"id": "other", "worker": "w2"})

    def test_team_fanout(self):
        no_worker = {k: v for k, v in HOOK.items() if k != "worker"}
        self.install(SKILL, FLOW | {"steps": [STEP | {"target": "board/{worker}"}]})
        self.catalog.assign_team("demo", ["w1", "w2"])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.install(no_worker | {"team": "demo"})
        self.install(no_worker | {"team": "demo", "mode": "multiple", "version": 2})
        self.assertEqual(
            [p["steps"][0]["target"] for p in self.catalog.match(EVENT)], ["board/w1", "board/w2"]
        )
        with self.assertRaisesRegex(ValueError, "active team"):
            self.catalog.assign_team("demo", ["w3"])

    def test_precedence_conflict_and_cycle(self):
        self.install(SKILL, FLOW, HOOK)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.install(
                FLOW | {"id": "also_save"}, HOOK | {"id": "conflict", "workflow": "also_save"}
            )
        self.install(
            FLOW | {"id": "verify", "steps": [STEP | {"target": "other"}]},
            HOOK
            | {
                "id": "verify_hook",
                "workflow": "verify",
                "after": ["on_end"],
                "priority": 99,
                "filters": {},
            },
        )
        self.assertEqual([p["hook"] for p in self.catalog.match(EVENT)], ["on_end", "verify_hook"])
        self.assertEqual(self.catalog.match(EVENT | {"fields": {}}), [])
        with self.assertRaisesRegex(ValueError, "cyclic"):
            self.install(HOOK | {"version": 2, "after": ["verify_hook"]})

    def test_shadow_then_explicit_change_and_rollback(self):
        self.install(SKILL, FLOW, HOOK)
        self.catalog.register(HOOK | {"version": 2, "description": "equivalent"})
        with self.assertRaisesRegex(ValueError, "positive"):
            self.catalog.migrate("on_end", 2, [])
        self.catalog.migrate("on_end", 2, [EVENT, EVENT | {"fields": {}}])
        self.assertIsNone(self.catalog.status("on_end")["last"])
        self.assertEqual(self.catalog.status("on_end")["version"], 2)
        self.catalog.register(HOOK | {"version": 3, "worker": "w2"})
        with self.assertRaisesRegex(ValueError, "shadow"):
            self.catalog.migrate("on_end", 3, [EVENT])
        stale = self.catalog.preview("on_end", 3, [EVENT])
        self.catalog.register(SKILL | {"id": "new"})
        with self.assertRaisesRegex(ValueError, "review"):
            self.catalog.activate("on_end", 3, approval=stale["digest"])
        self.assertEqual(self.catalog.match(EVENT)[0]["worker"], "w1")
        current = self.catalog.preview("on_end", 3, [EVENT])
        self.catalog.activate("on_end", 3, approval=current["digest"])
        self.assertEqual(self.catalog.match(EVENT)[0]["worker"], "w2")
        self.catalog.rollback("on_end")
        self.assertEqual(self.catalog.match(EVENT)[0]["worker"], "w1")
        self.catalog.rollback("on_end")
        self.assertEqual(self.catalog.status("on_end")["version"], 1)

    def test_retirement_cannot_bypass_review(self):
        self.install(SKILL, FLOW, HOOK)
        self.catalog.deactivate("on_end")
        with self.assertRaisesRegex(ValueError, "review"):
            self.install(HOOK | {"version": 3, "worker": "w2"})
        self.catalog.activate("on_end", 1)
        self.assertEqual(self.catalog.match(EVENT)[0]["worker"], "w1")

    def test_cannot_repeat_an_effect_by_renaming_a_step(self):
        self.install(SKILL)
        with self.assertRaisesRegex(ValueError, "duplicate action"):
            self.install(FLOW | {"budget": 4, "steps": [STEP, STEP | {"id": "copy"}]})
