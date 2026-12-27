"""Isolated SQLite and callback fixtures. No host launches or external services."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from kiros.automator.runtime import Engine, NoEffect


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "journal.db"
        self.event = dict(id="E", scope="demo", source="fixture", kind="done")
        self.step = dict(id="post", action="record", target="thread", cost=2, rights=["write"])
        self.plan = dict(
            id="close",
            worker="a",
            version=1,
            steps=[self.step],
            rights=["write"],
            budget=4,
            alternates=["b"],
        )
        self.now = 0
        self.calls = []
        self.e = self.open()

    def open(self, **kwargs):
        def execute(step, key, worker):
            self.calls.append((step["id"], key, worker))
            return "checked-" + key

        e = Engine(self.path, execute, clock=lambda: self.now, **kwargs)
        self.addCleanup(e.close)
        return e

    def test_deadline_survives_restart_and_pause(self):
        rid = self.e.submit(self.event, self.plan | {"timeout": 5})
        self.e.pause(rid)
        self.now = 5
        second = self.open()
        second.resume(rid)
        with self.assertRaises(ValueError):
            second.takeover(rid, "b", 1, released=True)
        self.assertEqual(second.advance(rid)["log"][-1]["reason"], "deadline")
        self.assertFalse(self.calls)

    def test_submit_race_pinned_version_and_replay_conflict(self):
        engines = [self.e, self.open(), self.open()]
        with ThreadPoolExecutor() as pool:
            ids = list(pool.map(lambda engine: engine.submit(self.event, self.plan), engines))
        self.assertEqual(len(set(ids)), 1)
        self.e.advance(ids[0])
        replay = self.e.submit(self.event, self.plan | {"version": 2, "worker": "b"})
        self.assertEqual(ids[0], replay)
        self.assertEqual(self.e.advance(replay)["version"], 1)
        self.assertEqual(len(self.calls), 1)
        with self.assertRaises(ValueError):
            self.e.submit(self.event | {"kind": "changed"}, self.plan)
        with self.assertRaises(ValueError):
            self.e.submit(self.event, self.plan | {"steps": [self.step | {"target": "other"}]})
        self.assertNotEqual(ids[0], self.e.submit(self.event | {"scope": "other"}, self.plan))

    def test_atomic_fanout(self):
        other = self.step | {"target": "other", "id": "other"}
        with self.assertRaises(ValueError):
            self.e.submit_many(self.event, [self.plan, self.plan | {"steps": [other, self.step]}])
        runs = self.e.submit_many(
            self.event, [self.plan, self.plan | {"worker": "b"}, self.plan | {"steps": [other]}]
        )
        self.assertEqual(len(runs), 2)
        for run in runs:
            self.e.advance(run)
        self.assertEqual(len(self.calls), 2)

    def test_sequence_gap_and_loop(self):
        for parents in [["E"], ["P", "P"], [str(i) for i in range(16)]]:
            with self.assertRaises(ValueError):
                self.e.submit(self.event | {"parents": parents}, self.plan)
        late = self.e.submit(self.event | {"sequence": 2}, self.plan)
        self.assertEqual(self.e.advance(late)["state"], "waiting")
        with self.assertRaises(ValueError):
            self.e.submit(self.event | {"sequence": 2, "id": "collision"}, self.plan)
        first = self.e.submit(self.event | {"sequence": 1, "id": "earlier"}, self.plan)
        self.assertEqual(self.e.advance(late)["state"], "waiting")
        self.e.advance(first)
        self.assertEqual(self.e.advance(late)["state"], "completed")

    def test_restart_after_confirmed_checkpoint_and_transfer(self):
        self.plan["steps"].append(self.step | {"id": "read", "action": "verify"})
        run = self.e.submit(self.event, self.plan)
        self.e.advance(run)
        self.e.pause(run)
        self.e.close()
        e = self.open()
        self.assertEqual(e.advance(run)["state"], "paused")
        with self.assertRaises(ValueError):
            e.takeover(run, "b", 1)
        with self.assertRaises(ValueError):
            e.takeover(run, "x", 1, released=True)
        self.assertEqual(e.takeover(run, "b", 1, released=True)["generation"], 2)
        with self.assertRaises(ValueError):
            e.takeover(run, "b", 1, released=True)
        e.resume(run)
        result = e.advance(run)
        self.assertEqual(result["spent"], 4)
        self.assertEqual(len(result["receipts"]), 2)
        self.assertEqual([(i, w) for i, _, w in self.calls], [("post", "a"), ("read", "b")])

    def test_crash_after_effect(self):
        run = self.e.submit(self.event, self.plan)

        def crash(step, key, worker):
            self.calls.append(key)
            raise SystemExit

        self.e.execute = crash
        with self.assertRaises(SystemExit):
            self.e.advance(run)
        e = self.open()
        self.assertEqual(e.advance(run)["state"], "running")
        status = e.recover(run)
        self.assertEqual(status["reserved"], 2)
        self.assertEqual(e.resume(run)["state"], "unknown")
        with self.assertRaises(ValueError):
            e.takeover(run, "b", 1, released=True)
        with self.assertRaises(ValueError):
            e.reconcile(run, "wrong", receipt="done")
        final = e.reconcile(run, self.calls[0], receipt="done")
        self.assertEqual(final["spent"], 2)
        self.assertEqual(e.advance(run)["state"], "completed")
        self.assertEqual(len(self.calls), 1)

    def test_inflight_stop_and_single_claim(self):
        run = self.e.submit(self.event, self.plan)
        entered, release = Event(), Event()

        def wait(step, key, worker):
            entered.set()
            release.wait(5)
            return "done"

        self.e.execute = wait
        e = self.open()
        with ThreadPoolExecutor() as pool:
            pending = pool.submit(self.e.advance, run)
            self.assertTrue(entered.wait(5))
            self.assertEqual(e.advance(run)["state"], "running")
            self.assertEqual(e.stop(run)["state"], "stopping")
            release.set()
            self.assertEqual(pending.result()["state"], "stopped")
        self.assertFalse(self.calls)
        self.assertEqual(e.resume(run)["spent"], 2)

    def test_rights_and_budget_checked_again(self):
        self.plan["steps"].append(self.step | {"id": "next", "action": "verify"})
        run = self.e.submit(self.event, self.plan)
        self.e.advance(run)
        self.e.authorize = lambda step, worker: False
        self.assertEqual(self.e.advance(run)["log"][-1]["reason"], "rights")
        self.e.authorize = lambda step, worker: True
        self.e.limit("demo", 3)
        self.e.resume(run)
        self.assertEqual(self.e.advance(run)["log"][-1]["reason"], "budget")
        self.assertEqual(len(self.calls), 1)

    def test_unknown_holds_budget(self):
        self.e.limit("demo", 3)
        first = self.e.submit(self.event, self.plan)
        second = self.e.submit(self.event | {"id": "E2"}, self.plan)

        def unavailable(*_):
            raise RuntimeError("untrusted detail")

        self.e.execute = unavailable
        outcome = self.e.advance(first)
        self.assertNotIn("untrusted detail", str(outcome))
        self.assertEqual(self.e.advance(second)["state"], "blocked")
        self.e.stop(first)
        result = self.e.reconcile(first, outcome["key"], no_effect=True)
        self.assertEqual(result["state"], "stopped")
        self.assertEqual(result["reserved"], 0)

    def test_proven_no_effect_backoff_and_retry_limit(self):
        self.step["retryable"] = True
        run = self.e.submit(self.event, self.plan)

        def offline(step, key, worker):
            self.calls.append(key)
            raise NoEffect

        self.e.execute = offline
        self.assertEqual(self.e.advance(run)["due"], 10)
        self.e.pause(run)
        self.e.takeover(run, "b", 1, released=True)
        state = self.e.resume(run)
        self.assertEqual((state["state"], state["due"], state["attempt"]), ("retry", 10, 1))
        self.e.advance(run)
        self.assertEqual(len(self.calls), 1)
        self.now = 10
        self.assertEqual(self.e.advance(run)["due"], 70)
        self.now = 70
        self.assertEqual(self.e.advance(run)["state"], "failed")
        self.e.advance(run)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(len(set(self.calls)), 1)

    def test_no_retry_by_default(self):
        run = self.e.submit(self.event, self.plan)

        def no_effect(*_):
            raise NoEffect

        self.e.execute = no_effect
        self.assertEqual(self.e.advance(run)["state"], "failed")

    def test_no_unpriced_work(self):
        for value in [-1, False, 1.5, None]:
            with self.assertRaises(ValueError):
                self.e.submit(self.event, self.plan | {"steps": [self.step | {"cost": value}]})
        run = self.e.submit(self.event, self.plan | {"budget": 1})
        self.assertEqual(self.e.advance(run)["state"], "blocked")
        self.assertFalse(self.calls)

    def test_dependency_waits_for_all_fanout_receipts(self):
        def branch(name, target, after):
            return self.plan | {
                "hook": name,
                "steps": [self.step | {"target": target}],
                "after": after,
            }

        follow = branch("follow", "next", ["verify"])
        with self.assertRaises(ValueError):
            self.e.submit(self.event, follow)
        runs = self.e.submit_many(
            self.event, [branch("verify", "left", []), branch("verify", "right", []), follow]
        )
        self.e.advance(runs[0])
        self.assertEqual(self.e.advance(runs[2])["state"], "waiting")
        self.e.advance(runs[1])
        self.assertEqual(self.e.advance(runs[2])["state"], "completed")

    def test_causal_rule_target_loop_across_new_ids(self):
        self.e.submit(self.event, self.plan)
        self.e.submit(self.event | {"id": "second", "parents": ["E"]}, self.plan | {"id": "review"})
        with self.assertRaises(ValueError):
            self.e.submit(self.event | {"id": "third", "parents": ["second"]}, self.plan)

    def test_terminal_input_never_retried(self):
        self.step.update(action="terminal.input", retryable=True)
        run = self.e.submit(self.event, self.plan)

        def no_effect(*_):
            raise NoEffect

        self.e.execute = no_effect
        self.assertEqual(self.e.advance(run)["state"], "failed")

    def test_action_target_aliases_rollback_all_branches(self):
        alias = self.step | {"id": "alias"}
        with self.assertRaisesRegex(ValueError, "duplicate action"):
            self.e.submit(self.event, self.plan | {"steps": [self.step, alias]})
        with self.assertRaisesRegex(ValueError, "duplicate action"):
            self.e.submit_many(
                self.event, [self.plan, self.plan | {"steps": [alias], "worker": "b"}]
            )
        run = self.e.submit(self.event, self.plan)
        self.assertEqual(self.e.advance(run)["state"], "completed")
        self.assertEqual(self.e.submit_many(self.event, [self.plan, self.plan]), [run])
        with self.assertRaises(ValueError):
            self.e.submit(self.event, self.plan | {"steps": [alias], "version": 2})
        self.assertEqual(len(self.calls), 1)
