"""Verify locally that unchanged cycle totals need no database update."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_batch_history import stores
from engine.data import as_json
from runtime.governor import Governor

SUITE = "skip-unchanged-cycle-writes"
PROTOCOL = "rsi/unchanged-cycle-writes-protocol-v1.json"
HARNESS = "benchmarks/rsi_unchanged_cycle_writes.py"
INPUTS = ("benchmarks/rsi_batch_history.py", "benchmarks/rsi_supabase_exact_count.py",
          "benchmarks/rsi_supabase_default_select.py")
ZERO = {"bytes": 0, "units": 0}
EXACT = {"units": 3, "bytes": 4}
CONFIG = dict(version=1, start=100, end=200, budget={"units": 128, "bytes": 128},
              reserve={"units": 0, "bytes": 0}, burst={"units": 128, "bytes": 128},
              operations=dict(cache=dict(reuse=dict(cost=ZERO, priority="essential", max_in_flight=2)),
                              job=dict(run=dict(cost=EXACT, priority="essential", max_in_flight=4))))


class Probe(Governor):
    failure = None

    def __init__(self, **kwargs):
        self.writes = Counter()
        super().__init__(**kwargs)

    @contextmanager
    def transaction(self):
        with super().transaction() as execute:
            def record(statement, parameters=()):
                for key, prefix in (("cycles", "UPDATE frugal_cycles SET total"), ("reservations", "INSERT INTO frugal_admissions"),
                                    ("receipts", "UPDATE frugal_admissions SET actual")):
                    if statement.startswith(prefix):
                        self.writes[key] += 1
                        if self.failure == key:
                            raise ValueError("injected " + key)
                return execute(statement, parameters)
            yield record


def snapshot(settings):
    service = Probe(**settings)
    with service.transaction() as execute:
        total, external, frozen = service.state(execute)
        rows = execute("SELECT cycle, operation, action, reserved, actual FROM frugal_admissions ORDER BY key").fetchall()
    return dict(total=total, external=external, frozen=frozen, reservations=len(rows),
                settled=sum(row[-1] is not None for row in rows), state=sha256(as_json(rows).encode()).hexdigest())


def status(item):
    return [item.status, item.action, item.receipt is not None]


def concurrent(settings):
    workers = [Probe(**settings), Probe(**settings)]
    start = Barrier(2)

    def admit(worker):
        worker.writes.clear()
        start.wait(timeout=5)
        return worker.admit("cache", "same")

    with ThreadPoolExecutor(max_workers=2) as batch:
        results = sorted(status(item) for item in batch.map(admit, workers))
    totals = sum((worker.writes for worker in workers), Counter())
    return dict(decisions=results, writes=dict(totals), **snapshot(settings))


def exercise(name, store):
    settings = dict(store(name), config=CONFIG, clock=lambda: 150)
    worker = Probe(**settings)
    if name == "concurrent-zero":
        return concurrent(settings)
    error, decisions = None, []
    worker.writes.clear()
    if name in {"zero-only", "zero-limit", "positive-mixed", "zero-insert-error"}:
        requests = [("cache", "a")] if name == "zero-only" else [("cache", key) for key in ("a", "b", "c")]
        if name == "positive-mixed":
            requests.insert(1, ("job", "paid"))
        if name == "zero-insert-error":
            worker.failure = "reservations"
        try:
            decisions = [status(i) for i in worker.admit_batch(requests)]
        except ValueError as problem:
            error = str(problem)
    else:
        work = [("cache" if name == "zero-exact" else "job", key) for key in ("a", "b")]
        a, b = worker.admit_batch(work)
        amounts = {
            "exact": (EXACT, EXACT), "zero-exact": (ZERO, ZERO), "refund": (ZERO, EXACT),
            "offset-overrun": ({"units": 4, "bytes": 4}, {"units": 2, "bytes": 4}),
            "byte-overrun": ({"units": 3, "bytes": 5}, EXACT),
            "exact-failure": (EXACT, EXACT), "refund-cycle-failure": (ZERO, EXACT),
            "frozen-exact": ({"units": 4, "bytes": 4}, EXACT),
            "duplicate-exact": (EXACT, EXACT),
        }[name]
        settlements = [(a.receipt, amounts[0]), (b.receipt, amounts[1])]
        if name in {"frozen-exact", "duplicate-exact"}:
            worker.settle(*settlements.pop(0))
        if name == "duplicate-exact":
            worker.settle(*settlements[0])
        if name == "exact-failure":
            worker.failure = "receipts"
        if name == "refund-cycle-failure":
            worker.failure = "cycles"
        worker.writes.clear()
        try:
            worker.settle_batch(settlements)
        except ValueError as problem:
            error = str(problem)
    recorded = dict(worker.writes)
    before_restart = snapshot(settings)
    if name in {"exact", "zero-exact", "offset-overrun", "frozen-exact"}:
        new = Probe(**settings)
        decisions = [status(new.admit("cache" if name == "zero-exact" else "job", "after-restart"))]
    return dict(writes=recorded, error=error, decisions=decisions, **before_restart)


def measure(contract):
    rows = {}
    with TemporaryDirectory() as directory:
        for backend in ("sqlite", "postgres"):
            with stores(backend, Path(directory)) as store:
                for name in contract["cases"]:
                    rows[f"{backend}-{name}"] = exercise(name, store)
    return rows


def compare(rows, baseline, contract):
    for key, line in rows.items():
        old = baseline[key]
        name = key.partition("-")[2]
        expected = contract["cases"][name]
        original, new = (data["writes"].get("cycles", 0) for data in (old, line))
        if [original, new] != expected["cycles"]:
            return False
        if dict(line, writes=old["writes"]) != old:
            return False
        if any(line["writes"].get(field, 0) != old["writes"].get(field, 0) for field in ("receipts", "reservations")):
            return False
        if any(line.get(field) != value for field, value in expected.items() if field != "cycles"):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
