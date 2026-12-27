"""Loopback worker protocol. The only execution endpoint is a synthetic fixture owner."""

from copy import deepcopy

from .fixtures import WORKERS, Sandbox


class FixtureWorker:
    def __init__(self, worker, owner):
        if worker not in WORKERS or not isinstance(owner, Sandbox):
            raise ValueError("fixture worker and owner required")
        self.worker = worker
        self.owner = owner
        self.trace = []

    def accept(self, job):
        if job["worker"] != self.worker or job["scope"] != "demo-project":
            raise ValueError("worker binding mismatch")
        key = job["key"]
        self.trace.append((key, "accepted"))
        self.trace.append((key, "started"))
        receipt = self.owner.execute(deepcopy(job["step"]), key, self.worker)
        self.trace.append((key, "finished"))
        return dict(key=key, worker=self.worker, receipt=receipt)

    def dispatch(self, step, key, worker):
        job = dict(key=key, step=step, worker=worker, scope="demo-project")
        answer = self.accept(job)
        if (
            answer.get("worker") != worker
            or answer.get("key") != key
            or not answer.get("receipt")
            or self.owner.receipts.get(key) != answer["receipt"]
        ):
            raise RuntimeError("unconfirmed reply")
        self.trace.append((key, "reply_verified"))
        return answer["receipt"]


def observe(catalog, endpoint, step, version="fixture-1"):
    """Drive one synthetic handoff and inspect evidence independently of the response."""
    key = f"trial-{step['id']}"
    owner = endpoint.owner
    if key in owner.receipts:
        raise ValueError("probe requires a fresh effect")
    worker = endpoint.worker
    result = None
    try:
        result = endpoint.dispatch(step, key, worker)
    except (ValueError, RuntimeError):
        pass
    return catalog.record_probe(
        worker,
        version,
        step["action"],
        platform="lab",
        provider="fixture",
        source="fixture://local/worker",
        handoff=(key, "accepted") in endpoint.trace,
        effect=key in owner.receipts and owner.effects[-1] == (step["action"], worker),
        reply=bool(result) and result == owner.receipts.get(key),
    )
