"""User journeys crossing the actual fixture registry, scheduler, adapter and card."""

import json
from http.client import HTTPConnection
from threading import Thread
from unittest import TestCase

from kiros.automator.__main__ import Server
from kiros.automator.card import Lab, event_for
from kiros.automator.fixtures import SPECS, candidates, completion


class Journeys(TestCase):
    def setUp(self):
        self.lab = Lab()
        self.addCleanup(self.lab.close)

    def call(self, action, name="finish", **kw):
        return self.lab.command(
            dict(action=action, template=name, version=self.lab.templates[name]["version"]) | kw
        )

    def activate(self, name="finish", **kw):
        for action in ("preview", "test", "activate"):
            self.call(action, name, **kw)

    def test_owner_results(self):
        for name in SPECS:
            with self.subTest(name=name):
                self.activate(name)
                run = self.call("trigger", name, event_id="original")["runs"][0]
                rid = run["id"]
                for i in range(len(run["steps"])):
                    state = self.call("advance", name, run=rid, expected_step=i)["runs"][0]
                self.assertEqual(state["state"], "completed")
                self.assertTrue(state["result"])
                self.assertEqual(state["spent"], len(run["steps"]))
                owner = self.lab.owners[rid]
                self.assertEqual(list(owner.receipts.values()), state["receipts"])
                self.assertEqual([x[0] for x in owner.effects], list(SPECS[name][-1]))
                if name == "finish":
                    self.assertEqual(owner.context["ack"], next(iter(owner.board)))
                    self.assertEqual(len(owner.board), 1)
                elif name == "vault":
                    self.assertEqual(owner.trash, {"duplicate", "revoked"})
                    self.assertEqual(len(owner.entries), 5)
                    self.assertFalse(candidates(owner.entries, retention=True))
                elif name == "prices":
                    diff = owner.context["diff"]
                    self.assertEqual(diff["review"]["status"], "held")
                    self.assertEqual(diff["retired"]["status"], "model_missing")
                    self.assertEqual(owner.previous["review"], 10)
                elif name == "cards":
                    self.assertTrue(owner.context["verified"])
                elif name == "checks":
                    self.assertEqual(owner.context["assignment"], ("Codex", "demo-head"))
                again = self.call("trigger", name, event_id="original")["runs"][0]
                self.assertEqual(again, state)
        self.assertEqual(len(self.lab.runs), 5)

    def test_draft_binding_and_hot_switch(self):
        self.call("preview")
        with self.assertRaises(ValueError):
            self.call("activate")
        self.call("test")
        with self.assertRaises(ValueError):
            self.call("activate", worker="Claude")
        self.call("activate")
        with self.assertRaises(ValueError):
            self.call("rollback", version=1)
        rid = self.call("trigger", event_id="a")["runs"][0]["id"]
        self.call("advance", run=rid, expected_step=0)
        with self.assertRaises(ValueError):
            self.call("advance", run=rid, expected_step=0)
        self.call("pause", run=rid)
        self.activate(worker="Claude")
        self.assertEqual(self.call("trigger", event_id="a")["runs"][0]["id"], rid)
        self.assertEqual(self.lab.engine.status(rid)["worker"], "Codex")
        self.call("resume", run=rid)
        self.call("advance", run=rid, expected_step=1)
        self.call("advance", run=rid, expected_step=2)
        self.assertEqual(self.call("trigger")["runs"][0]["worker"], "Claude")
        self.call("rollback")
        self.assertEqual(self.call("trigger")["runs"][0]["worker"], "Codex")
        self.call("rollback")
        with self.assertRaises(ValueError):
            self.call("trigger")

    def test_scope_and_loop_fences(self):
        self.activate()
        route = self.lab.routes["finish"]
        event = event_for(self.lab.templates["finish"], "abc")
        self.assertFalse(route.match(event | {"scope": "other"}))
        self.assertFalse(
            route.match(event | {"fields": {"role": "coordinator", "state": "completed"}})
        )
        self.lab.engine.submit_many(event, route.match(event))
        with self.assertRaises(ValueError):
            self.lab.engine.submit_many(
                event | {"parents": ["abc:1"], "id": "another"}, route.match(event)
            )
        with self.assertRaises(ValueError):
            self.call("preview", "vault", worker="Claude")

    def test_completion_contract(self):
        bound = dict(session_id="s", task_id="t", role="worker")
        payload = bound | dict(
            state="completed",
            outcome="success",
            event_seq=1,
            execution_outcome_unknown=False,
            summary="ignored",
        )
        self.assertNotIn("ignored", json.dumps(completion(payload, bound)))
        for patch in (
            dict(session_id="other"),
            dict(role="coordinator"),
            dict(state="unknown"),
            dict(execution_outcome_unknown=True),
            dict(event_seq=True),
        ):
            with self.assertRaises(ValueError):
                completion(payload | patch, bound)

    def test_stale_objects_fail_closed(self):
        for name in ("checks", "cards", "vault", "finish"):
            self.activate(name)
            rid = self.call("trigger", name)["runs"][0]["id"]
            self.call("advance", name, run=rid, expected_step=0)
            owner = self.lab.owners[rid]
            owner.head = "changed"
            owner.card = "changed"
            owner.entries.append({"id": "new"})
            if owner.board:
                next(iter(owner.board.values()))["thread_id"] = "other"
            for _ in range(2):
                run = self.call("advance", name, run=rid, expected_step=1)["runs"][0]
                self.assertEqual(run["state"], "unknown")
                self.assertEqual(len(owner.effects), 1)
                self.assertFalse(owner.trash)
                self.assertNotIn("ack", owner.context)

    def test_loopback_boundary(self):
        with Server() as server:
            thread = Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            try:
                for headers, status in (
                    ({}, 403),
                    ({"Origin": "http://elsewhere"}, 403),
                    ({"Origin": "http://" + server.address}, 200),
                ):
                    conn = HTTPConnection(server.address, timeout=3)
                    conn.request(
                        "POST",
                        "/api",
                        json.dumps({"action": "list"}),
                        {"Content-Type": "application/json"} | headers,
                    )
                    response = conn.getresponse()
                    self.assertEqual(response.status, status)
                    if status == 200:
                        self.assertEqual(json.load(response)["card"]["mode"], "fixture")
                    conn.close()
            finally:
                server.shutdown()
                thread.join()
