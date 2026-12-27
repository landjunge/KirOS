"""Probe observed handoff, owner effect and reply independently on fixture adapters."""

from unittest import TestCase

from kiros.automator.card import Lab, draft, event_for
from kiros.automator.catalog import Catalog
from kiros.automator.fixtures import Sandbox, spec
from kiros.automator.runtime import Engine
from kiros.automator.worker import FixtureWorker, observe


class WrongReply(FixtureWorker):
    def accept(self, job):
        return super().accept(job) | {"worker": "other"}


class WorkerTests(TestCase):
    def test_cli_probe_requires_bound_reply(self):
        catalog = Catalog()
        step = spec("finish")["steps"][0]
        for cli in ("Codex", "Claude", "Grok Build", "Qwen", "OpenCode", "KirOS"):
            with self.subTest(cli=cli):
                endpoint = FixtureWorker(cli, Sandbox())
                self.assertTrue(observe(catalog, endpoint, step))
                self.assertFalse(observe(catalog, WrongReply(cli, Sandbox()), step, "fixture-2"))
                old, new = catalog.matrix()[-2:]
                self.assertTrue(old["passed"])
                self.assertTrue(new["handoff"] and new["effect"])
                self.assertFalse(new["reply"] or new["passed"])

    def test_reconcile_original_after_bad_reply(self):
        owner = Sandbox()
        worker = WrongReply("Codex", owner)
        t = spec("finish") | {"version": 1}
        cat = draft(t, "Codex", [s["id"] for s in t["steps"]])
        event = event_for(t, "task1")
        engine = Engine(":memory:", worker.dispatch)
        self.addCleanup(engine.close)
        rid = engine.submit_many(event, cat.match(event))[0]
        state = engine.advance(rid)
        self.assertEqual(state["state"], "unknown")
        key = state["key"]
        self.assertEqual(engine.advance(rid), state)
        self.assertEqual(list(owner.board), [key])
        engine.reconcile(rid, key, receipt=owner.receipts[key])
        engine.execute = FixtureWorker("Codex", owner).dispatch
        engine.advance(rid)
        self.assertEqual(engine.advance(rid)["state"], "completed")
        self.assertEqual(owner.context["ack"], key)
        self.assertEqual(len(owner.board), 1)

    def test_card_reports_proof(self):
        lab = Lab()
        self.addCleanup(lab.close)
        for action in ("preview", "test", "activate"):
            data = lab.command(dict(action=action, version=1, template="finish"))
        self.assertEqual(len(data["compatibility"]), 3)
        self.assertTrue(all(p["passed"] for p in data["compatibility"]))
        self.assertEqual(data["runs"], [])
