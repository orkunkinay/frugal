"""Measure grouped settlement statements and verify atomic recovery."""

from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_batch_history import stores
from benchmarks.rsi_batch_receipt_lookup import SettlementGovernor, exercise
from engine.data import as_json

SUITE = "grouped-settlement-receipt-writes"
PROTOCOL = "rsi/grouped-receipt-writes-protocol-v1.json"
HARNESS = "benchmarks/rsi_grouped_receipt_writes.py"
INPUTS = ("benchmarks/rsi_batch_receipt_lookup.py", "benchmarks/rsi_batch_history.py",
          "benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py")


class FailingGovernor(SettlementGovernor):
    fail_cycle_update = False

    @contextmanager
    def transaction(self):
        with super().transaction() as execute:
            def recorded(statement, params=()):
                if statement.startswith("UPDATE frugal_admissions SET actual"):
                    self.stats["parameters"] = max(self.stats["parameters"], len(params))
                if self.fail_cycle_update and statement.startswith("UPDATE frugal_cycles SET total"):
                    self.stats["injected"] += 1
                    raise ValueError("fixture cycle update failure")
                return execute(statement, params)

            yield recorded


def targeted(name, store):
    config = dict(version=1, start=100, end=200, budget={"units": 320, "bytes": 3200},
                  reserve={"units": 0, "bytes": 0}, burst={"units": 320, "bytes": 3200},
                  operations={"job": {"run": {"cost": {"units": 10, "bytes": 100}, "priority": "essential"}}})
    settings = dict(store(name), config=config, clock=lambda: 150)
    worker = FailingGovernor(**settings)
    results = worker.admit_batch([("job", str(index)) for index in range(6)])
    work = [(item.receipt, {"units": 4 + index, "bytes": 7 * (index + 1)}) for index, item in enumerate(results)]
    if name == "mixed":
        worker.settle_batch([work[0], work[2]])
    else:
        worker.fail_cycle_update = True
    worker.stats.clear()
    started = perf_counter_ns()
    error = None
    try:
        worker.settle_batch(work)
    except ValueError as problem:
        error = str(problem)
    elapsed = perf_counter_ns() - started
    stats = dict(worker.stats)
    # A new governor reads the durable result after the first transaction closes.
    observer = SettlementGovernor(**settings)
    with observer.transaction() as execute:
        total, external, frozen = observer.state(execute)
        outcome = execute("SELECT cycle, reserved, actual FROM frugal_admissions ORDER BY key").fetchall()
    return dict(stats=stats, elapsed_ns=elapsed, error=error,
                contents=[total, external, frozen, len(outcome), sum(item[2] is not None for item in outcome)],
                state=sha256(as_json(outcome).encode()).hexdigest())


def measure(contract):
    rows = {}
    with TemporaryDirectory() as directory:
        for backend in ("sqlite", "postgres"):
            with stores(backend, Path(directory)) as store:
                for key in contract["cases"]:
                    rows[f"{backend}-{key}"] = targeted(key, store) if key in contract["targeted"] else exercise(key, store)
    return rows


def compare(rows, baseline, contract):
    for key, row in rows.items():
        prior = baseline[key]
        name = key.split("-", 1)[1]
        rules = contract["cases"][name]
        if not (row["contents"] == prior["contents"] and row["state"] == prior["state"]
                and row["error"] == prior["error"] == contract["errors"].get(name)
                and prior["stats"].get("receipt_writes", 0) == rules["before"]
                and row["stats"].get("receipt_writes", 0) == rules["after"]
                and all(row["stats"].get(metric, 0) == prior["stats"].get(metric, 0)
                        for metric in ("receipt_reads", "reads", "cycle_writes", "transactions", "injected"))
                and (name not in contract["targeted"] or row["contents"] == contract["targeted"][name])):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
