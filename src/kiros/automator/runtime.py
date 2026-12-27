"""Transactional fixture scheduler. No polling, subprocesses or production hooks.

The executor returns a non-secret, independently checked receipt reference or raises
NoEffect when *both* effect and charge were ruled out. Everything else is unknown.
"""

import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager
from threading import RLock


class NoEffect(Exception):
    """The owner proved no mutation and no charge. Only safe actions may retry."""


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _key(*parts):
    return hashlib.sha256(_encode(parts).encode()).hexdigest()


def _name(value):
    return isinstance(value, str) and bool(value.strip())


def _names(values):
    return isinstance(values, list) and all(map(_name, values))


def _amount(value):
    return type(value) is int and 0 <= value <= 2**53


def _validate(plan):
    steps = plan.get("steps")
    if not (
        _name(plan.get("id"))
        and type(plan.get("version")) is int
        and plan["version"] > 0
        and _name(plan.get("worker"))
        and _names(plan.get("alternates", []))
        and _names(plan.get("after", []))
        and _name(plan.get("hook", plan["id"]))
        and _names(plan.get("rights"))
        and _amount(plan.get("budget"))
        and _amount(plan.get("timeout", 900))
        and plan.get("timeout", 900) > 0
        and isinstance(steps, list)
        and 0 < len(steps) <= 64
    ):
        raise ValueError("invalid or unbounded plan")
    seen = set()
    for step in steps:
        if not (
            all(_name(step.get(field)) for field in ("id", "action", "target"))
            and _amount(step.get("cost"))
            and _names(step.get("rights"))
            and step["id"] not in seen
        ):
            raise ValueError("invalid or repeated step")
        seen.add(step["id"])


class Engine:
    """One local journal per fixture workspace. A callback runs outside the lock."""

    def __init__(self, path, execute, *, authorize=None, clock=time.time):
        self.execute = execute
        self.authorize = authorize
        self.clock = clock
        self._lock = RLock()
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                origin TEXT PRIMARY KEY, digest TEXT, stream TEXT, seq INTEGER,
                UNIQUE (stream, seq)
            );
            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY, origin TEXT, plan TEXT, snapshot TEXT
            );
            CREATE TABLE IF NOT EXISTS effects (key TEXT PRIMARY KEY, run TEXT);
            CREATE TABLE IF NOT EXISTS ledger (scope TEXT PRIMARY KEY, cap INTEGER);
        """)

    def close(self):
        self._db.close()

    @contextmanager
    def _transaction(self):
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            with self._db:
                yield self._db

    def limit(self, scope, amount):
        """Set a shared fixture cap, including outstanding reservations."""
        if not _name(scope) or not _amount(amount):
            raise ValueError("invalid limit")
        with self._transaction() as db:
            db.execute("INSERT OR REPLACE INTO ledger VALUES (?,?)", (scope, amount))

    def submit(self, event, plan):
        return self.submit_many(event, [plan])[0]

    def submit_many(self, event, plans):
        """Register all branches atomically. Replays can only see original effects."""
        parents = event.get("parents", [])
        seq = event.get("sequence")
        if not (
            all(_name(event.get(k)) for k in ("scope", "source", "id", "kind"))
            and (seq is None or (_amount(seq) and seq > 0))
            and _names(parents)
            and len(set(parents)) == len(parents) < 16
            and event["id"] not in parents
            and 0 < len(plans) <= 64
        ):
            raise ValueError("invalid event, cycle or depth")
        stream = _key(event["scope"], event["source"], event.get("stream", ""))
        origin = _key(event["scope"], event["source"], event["id"])
        result = []
        with self._transaction() as db:
            row = db.execute("SELECT digest FROM events WHERE origin=?", (origin,)).fetchone()
            if row:
                if row[0] != _key(event):
                    raise ValueError("conflicting event contents")
            else:
                try:
                    db.execute(
                        "INSERT INTO events VALUES (?,?,?,?)", (origin, _key(event), stream, seq)
                    )
                except sqlite3.IntegrityError as exc:
                    raise ValueError("sequence collision") from exc
            ancestors = set()
            for parent in parents:
                snapshots = db.execute(
                    """
                    SELECT snapshot FROM runs WHERE json_extract(snapshot,'$.scope')=?
                    AND json_extract(snapshot,'$.event')=?
                """,
                    (event["scope"], parent),
                )
                for (raw,) in snapshots:
                    ancestors.update(json.loads(raw).get("visited", []))
            hooks = {}
            for plan in plans:
                _validate(plan)
                keys = [_key(origin, s["action"], s["target"], s["id"]) for s in plan["steps"]]
                run = _key(keys)
                prior = db.execute("SELECT 1 FROM runs WHERE id=?", (run,)).fetchone()
                if not prior:
                    if row:
                        raise ValueError("cannot add effects on replay")
                    visited = {
                        _key(plan.get("hook", plan["id"]), step["target"]) for step in plan["steps"]
                    }
                    if visited & ancestors or len(ancestors | visited) > 256:
                        raise ValueError("rule/target revisited or action limit exceeded")
                    if not set(plan.get("after", [])).issubset(hooks):
                        raise ValueError("missing or unordered prerequisite")
                    requires = sorted({r for h in plan.get("after", []) for r in hooks[h]})
                    # Keep pinned step keys for exact replay. A second semantic
                    # claim also excludes aliases within one workflow or fan-out.
                    effects = [
                        (_key(origin, step["action"], step["target"]), run)
                        for step in plan["steps"]
                    ]
                    try:
                        db.executemany("INSERT INTO effects VALUES (?,?)", effects)
                    except sqlite3.IntegrityError as exc:
                        raise ValueError("duplicate action and target") from exc
                    state = dict(
                        id=run,
                        worker=plan["worker"],
                        hook=plan.get("hook", plan["id"]),
                        hook_version=plan.get("hook_version", plan["version"]),
                        requires=requires,
                        visited=sorted(ancestors | visited),
                        step=0,
                        state="ready",
                        generation=1,
                        scope=event["scope"],
                        event=event["id"],
                        plan=plan["id"],
                        version=plan["version"],
                        keys=keys,
                        receipts=[],
                        spent=0,
                        reserved=0,
                        attempt=0,
                        key=None,
                        log=[],
                        request=None,
                        due=0,
                        deadline=self.clock() + plan.get("timeout", 900),
                        stream=stream,
                        sequence=seq,
                    )
                    db.execute(
                        "INSERT INTO runs VALUES (?,?,?,?)", (run, origin, _encode(plan), "")
                    )
                    self._save(state, "accepted")
                hooks.setdefault(plan.get("hook", plan["id"]), set()).add(run)
                if run not in result:
                    result.append(run)
        return result

    def _load(self, run):
        row = self._db.execute("SELECT snapshot,plan FROM runs WHERE id=?", (run,)).fetchone()
        if not row:
            raise KeyError(run)
        return json.loads(row[0]), json.loads(row[1])

    def _save(self, s, reason):
        record = {k: s[k] for k in ("state", "step", "worker", "generation", "key", "attempt")}
        s["log"].append(dict(record, at=self.clock(), reason=reason))
        self._db.execute("UPDATE runs SET snapshot=? WHERE id=?", (_encode(s), s["id"]))
        return s

    def status(self, run):
        with self._lock:
            return self._load(run)[0]

    def _allowed(self, plan, step, worker):
        if not set(step["rights"]).issubset(plan["rights"]):
            return False
        if self.authorize is None:
            return True
        try:
            return self.authorize(json.loads(_encode(step)), worker) is True
        except Exception:
            return False

    def _funded(self, s, plan, cost):
        if s["spent"] + cost > plan["budget"]:
            return False
        row = self._db.execute("SELECT cap FROM ledger WHERE scope=?", (s["scope"],)).fetchone()
        if not row:
            return True
        usage = self._db.execute(
            """
            SELECT COALESCE(SUM(json_extract(snapshot,'$.spent')+
                json_extract(snapshot,'$.reserved')),0)
            FROM runs WHERE json_extract(snapshot,'$.scope')=?
        """,
            (s["scope"],),
        ).fetchone()[0]
        return usage + cost <= row[0]

    def _ordered(self, s):
        if s["sequence"] is None:
            return True
        count, unfinished = self._db.execute(
            """
            SELECT COUNT(DISTINCT seq),
                SUM(json_extract(snapshot,'$.state') NOT IN ('completed','stopped'))
            FROM events JOIN runs USING(origin) WHERE stream=? AND seq<?
        """,
            (s["stream"], s["sequence"]),
        ).fetchone()
        return count == s["sequence"] - 1 and not unfinished

    def advance(self, run):
        """Claim at most one step. A concurrent caller can never claim it again."""
        with self._transaction():
            s, plan = self._load(run)
            if s["state"] not in {"ready", "retry", "waiting"} or self.clock() < s["due"]:
                return s
            if self.clock() >= s["deadline"]:
                s["state"] = "failed"
                return self._save(s, "deadline")
            waiting = any(
                self._load(parent)[0]["state"] != "completed" for parent in s.get("requires", [])
            )
            if waiting or not self._ordered(s):
                if s["state"] == "waiting":
                    return s
                s["state"] = "waiting"
                return self._save(s, "prerequisite" if waiting else "sequence gap")
            step = plan["steps"][s["step"]]
            if not self._allowed(plan, step, s["worker"]):
                s["state"] = "blocked"
                return self._save(s, "rights")
            if not self._funded(s, plan, step["cost"]):
                s["state"] = "blocked"
                return self._save(s, "budget")
            key = s["keys"][s["step"]]
            s.update(state="running", key=key, reserved=step["cost"], attempt=s["attempt"] + 1)
            token = (s["generation"], s["step"], s["attempt"])
            self._save(s, "claimed")
        try:
            receipt = self.execute(step, key, s["worker"])
            outcome = "receipt" if _name(receipt) else "unknown"
        except NoEffect:
            receipt, outcome = None, "no_effect"
        except Exception:
            receipt, outcome = None, "unknown"
        with self._transaction():
            s, plan = self._load(run)
            if s["state"] not in {"running", "stopping"} or token != (
                s["generation"],
                s["step"],
                s["attempt"],
            ):
                return s
            return self._finish(s, plan, receipt, outcome)

    def _finish(self, s, plan, receipt, outcome):
        if outcome == "unknown":
            s["state"] = "unknown"
            return self._save(s, "owner verification needed")
        request = s["request"]
        s["request"] = None
        if outcome == "receipt":
            s["receipts"].append(receipt)
            s["spent"] += s["reserved"]
            s["step"] += 1
            s.update(
                state="completed" if s["step"] == len(plan["steps"]) else "ready", attempt=0, due=0
            )
        else:
            step = plan["steps"][s["step"]]
            direct = step["action"].startswith(("terminal.", "chat.", "session."))
            if direct or s["attempt"] >= 3 or step.get("retryable") is not True:
                s["state"] = "failed"
            else:
                s.update(state="retry", due=self.clock() + (10 if s["attempt"] == 1 else 60))
        s["reserved"] = 0
        if request == "stop":
            s["state"] = "stopped"
        elif request == "pause" and s["state"] in {"ready", "retry"}:
            s["state"] = "paused"
        return self._save(s, outcome)

    def _control(self, run, command):
        with self._transaction():
            s, _ = self._load(run)
            if s["state"] in {"completed", "stopped", "stopping", "failed"}:
                return s
            if command == "resume":
                if s["state"] not in {"paused", "blocked"}:
                    return s
                # Pausing or changing worker cannot reset a pending retry.
                s["state"] = "retry" if s["attempt"] else "ready"
            elif s["state"] in {"running", "unknown"}:
                if s["request"] == "stop":
                    return s
                s["request"] = command
                if command == "stop" and s["state"] == "running":
                    s["state"] = "stopping"
            else:
                s["state"] = "paused" if command == "pause" else "stopped"
            return self._save(s, command)

    def pause(self, run):
        return self._control(run, "pause")

    def resume(self, run):
        return self._control(run, "resume")

    def stop(self, run):
        return self._control(run, "stop")

    def recover(self, run):
        """Quarantine an orphaned claim. Time alone never permits another attempt."""
        with self._transaction():
            s, _ = self._load(run)
            if s["state"] in {"running", "stopping"}:
                s["state"] = "unknown"
                return self._save(s, "orphaned reservation")
            return s

    def reconcile(self, run, key, *, receipt=None, no_effect=False):
        """Caller is the fixture owner, responsible for resolving the *original* key."""
        with self._transaction():
            s, plan = self._load(run)
            if s["state"] != "unknown" or key != s["key"]:
                raise ValueError("not the pending effect")
            if no_effect is True and receipt is None:
                return self._finish(s, plan, None, "no_effect")
            if no_effect is False and _name(receipt):
                return self._finish(s, plan, receipt, "receipt")
            raise ValueError("owner evidence required")

    def takeover(self, run, worker, generation, *, released=False):
        """Transfer only at a settled boundary after release by the previous owner."""
        with self._transaction():
            s, plan = self._load(run)
            if (
                released is not True
                or self.clock() >= s["deadline"]
                or generation != s["generation"]
                or s["state"] not in {"paused", "ready", "retry", "blocked", "waiting"}
                or worker not in plan.get("alternates", [])
                or worker == s["worker"]
            ):
                raise ValueError("unconfirmed or stale transfer")
            step = plan["steps"][s["step"]]
            if not self._allowed(plan, step, worker) or not self._funded(s, plan, step["cost"]):
                raise ValueError("replacement unavailable")
            s.update(worker=worker, generation=generation + 1)
            return self._save(s, "checkpoint transferred")
