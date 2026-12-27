"""Simulated CLI release and contract change. All source references are synthetic."""

from unittest import TestCase

from kiros.automator.catalog import Catalog
from kiros.automator.maintenance import Maintenance

EVENT = dict(id="sample", source="demo", scope="lab", kind="done")
CONTRACT = dict(provider="model", platform="sim")
PROBE = dict(**CONTRACT, source="fixture://cli/answer", handoff=True, effect=True, reply=True)
UPDATE = dict(
    **CONTRACT,
    documentation="fixture://official/cli/v2",
    help_ref="fixture://help/v2",
    capabilities={"reply": "reply.v2"},
)


class MaintenanceTest(TestCase):
    def setUp(self):
        self.c = Catalog()
        self.m = Maintenance(self.c)
        self.c.record_probe("cli", "1", "reply", **PROBE)
        rows = [
            dict(
                kind="skill",
                id="reply",
                action="answer",
                adapter="cli",
                adapter_version="1",
                capability="reply",
                rights=["send"],
                cost=1,
                **CONTRACT,
            ),
            dict(
                kind="workflow",
                id="work",
                steps=[dict(id="answer", skill="reply", version=1, target="lab")],
                budget=1,
                rights=["send"],
            ),
            dict(
                kind="hook",
                id="rule",
                event="done",
                source="demo",
                scope="lab",
                workflow="work",
                workflow_version=1,
                worker="demo",
            ),
        ]
        for row in rows:
            self.c.register(row | {"version": 1})
            self.c.activate(row["id"], 1)

    def test_version_change_and_fallback(self):
        self.c.record_probe("cli", "2", "reply.v2", **PROBE)
        draft = self.m.propose_update("cli", "2", **UPDATE)
        self.assertEqual([r["id"] for r in draft["definitions"]], ["reply", "work", "rule"])
        review = self.m.review(draft, [EVENT])
        self.assertEqual(self.c.match(EVENT)[0]["version"], 1)
        self.m.apply(review["digest"])
        self.assertEqual(self.c.match(EVENT)[0]["steps"][0]["capability"], "reply.v2")
        self.c.record_probe("cli", "2", "reply.v2", **(PROBE | {"reply": False}))
        with self.assertRaisesRegex(ValueError, "probe"):
            self.c.match(EVENT)
        self.m.rollback()
        self.assertEqual(self.c.match(EVENT)[0]["steps"][0]["adapter_version"], "1")

    def test_no_escalation_or_incomplete_contract(self):
        missing = self.m.propose_update("cli", "2", **(UPDATE | {"capabilities": {}}))
        with self.assertRaisesRegex(ValueError, "missing capability"):
            self.m.review(missing, [EVENT])
        draft = self.m.propose_update("cli", "2", **UPDATE)
        with self.assertRaisesRegex(ValueError, "probe"):
            self.m.review(draft, [EVENT])
        draft["definitions"][0]["rights"].append("write")
        with self.assertRaisesRegex(ValueError, "unrecognized"):
            self.m.review(draft, [EVENT])
        self.assertEqual(self.c.match(EVENT)[0]["version"], 1)

    def test_repeat_detection_and_pause_review(self):
        self.assertIsNone(self.m.observe(EVENT, "rule"))
        for key in ("1", "2", "2"):
            self.assertIsNone(self.m.observe(EVENT | {"id": key}, "rule", failed=True))
        draft = self.m.observe(EVENT | {"id": "3"}, "rule", failed=True)
        self.assertEqual(len(self.c.match(EVENT)), 1)
        self.m.apply(self.m.review(draft, [EVENT])["digest"])
        self.assertFalse(self.c.match(EVENT))
        self.m.restore("rule")
        self.assertEqual(len(self.c.match(EVENT)), 1)

    def test_manual_repeat_generates_inactive_draft(self):
        self.m.retire("rule")
        for key in ("1", "2", "3"):
            draft = self.m.observe(EVENT | {"id": key}, "rule")
        self.assertEqual(draft["reason"], "repeated")
        review = self.m.review(draft, [EVENT])
        self.assertFalse(self.c.match(EVENT))
        self.m.apply(review["digest"])
        self.assertEqual(len(self.c.match(EVENT)), 1)
        self.m.rollback()
        self.assertFalse(self.c.match(EVENT))

    def test_suggestions_do_not_inherit_unapproved_assignment(self):
        self.m.retire("rule")
        original = self.c.definitions()[-1]
        self.c.register(original | {"worker": "unapproved", "version": 2})
        for key in ("1", "2", "3"):
            draft = self.m.observe(EVENT | {"id": key}, "rule")
        self.assertEqual(draft["definitions"][0]["worker"], "demo")
        self.assertIsNone(self.m.observe(EVENT | {"id": "3"}, "rule"))
