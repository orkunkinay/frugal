"""Verify grouped reservations against actual locks and per-action in-flight limits."""

from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_batch_history import ObservedGovernor, exercise, stores
from engine.data import as_json

SUITE = "grouped-admission-reservation-writes"
PROTOCOL = "rsi/grouped-reservation-writes-protocol-v1.json"
HARNESS = "benchmarks/rsi_grouped_admission_writes.py"
INPUTS = ("benchmarks/rsi_batch_history.py", "benchmarks/rsi_supabase_exact_count.py",
          "benchmarks/rsi_supabase_default_select.py")


class AdmissionProbe(ObservedGovernor):
    fail_cycle_write = False

    @contextmanager
    def transaction(self):
        with super().transaction() as execute:
            def observed(statement, params=()):
                if statement.startswith("SELECT COUNT(*) FROM frugal_admissions"):
                    self.stats["in_flight_reads"] += 1
                if self.fail_cycle_write and statement.startswith("UPDATE frugal_cycles SET total"):
                    self.stats["injected"] += 1
                    raise ValueError("fixture cycle update failure")
                return execute(statement, params)

            yield observed


def inspect(service):
    with service.transaction() as execute:
        total, external, frozen = service.state(execute)
        rows = execute("SELECT operation, action, reserved, actual FROM frugal_admissions ORDER BY key").fetchall()
    return [total, external, frozen, len(rows)], sha256(as_json(rows).encode()).hexdigest()


def special(name, factory):
    def rule(units, size, limit):
        return dict(cost={"units": units, "bytes": size}, priority="essential", max_in_flight=limit)

    config = dict(version=1, start=100, end=200, budget={"units": 320, "bytes": 3200},
                  reserve={"units": 0, "bytes": 0}, burst={"units": 320, "bytes": 3200},
                  operations={"view": {"render": rule(10, 20, 2), "reuse": rule(5, 1, 3)},
                              "job": {"publish": rule(4, 5, 1)}})
    settings = dict(factory(name), config=config, clock=lambda: 120)
    worker = AdmissionProbe(**settings)
    if name == "fallback-limits":
        requests = [("view", f"row-{i}") for i in range(6)] + [("job", "a"), ("job", "b"), ("view", "row-2")]
    else:
        requests = [("view", f"row-{i}") for i in range(4)]
        worker.fail_cycle_write = True
    worker.stats.clear()
    started = perf_counter_ns()
    error = None
    try:
        decisions = worker.admit_batch(requests)
    except ValueError as problem:
        decisions, error = [], str(problem)
    elapsed_ns = perf_counter_ns() - started
    stats = dict(worker.stats)
    restarted = AdmissionProbe(**settings)
    contents, digest = inspect(restarted)
    retry = None
    if name == "write-failure":
        retried = restarted.admit_batch(requests)
        retry = dict(statuses=[item.status for item in retried], contents=inspect(restarted)[0])
    return dict(stats=stats, error=error, elapsed_ns=elapsed_ns, contents=contents, state=digest, retry=retry,
                order=[[item.status, item.action] for item in decisions], outcomes=dict(Counter(item.status for item in decisions)),
                receipt_shape=all(bool(item.receipt) is (item.status == "admitted") for item in decisions))


def measure(contract):
    rows = {}
    with TemporaryDirectory() as location:
        for backend in ("sqlite", "postgres"):
            with stores(backend, Path(location)) as factory:
                for key in contract["cases"]:
                    rows[f"{backend}-{key}"] = special(key, factory) if key in contract["targeted"] else exercise(key, factory)
    return rows


def compare(rows, baseline, contract):
    for key, row in rows.items():
        prior = baseline[key]
        name = key.split("-", 1)[1]
        rules = contract["cases"][name]
        if not (all(row[field] == prior[field] for field in ("contents", "outcomes", "order", "error", "receipt_shape"))
                and row["receipt_shape"] is True and row["error"] == contract["errors"].get(name)
                and prior["stats"].get("writes", 0) == rules["before"] and row["stats"].get("writes", 0) == rules["after"]
                and all(row["stats"].get(metric, 0) == prior["stats"].get(metric, 0)
                        for metric in ("lookups", "reads", "transactions", "in_flight_reads", "injected"))):
            return False
        if name in contract["targeted"]:
            expected = contract["targeted"][name]
            if not (row["contents"] == expected["contents"] and row["order"] == expected["order"]
                    and row["state"] == prior["state"] and row["retry"] == prior["retry"] == expected.get("retry")):
                return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
