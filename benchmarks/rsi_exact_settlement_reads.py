"""Compare exact-settlement read counts and persisted state across local ledgers."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks import rsi_unchanged_cycle_writes as ledger
from benchmarks.frozen_checked import run

SUITE = "skip-exact-settlement-cycle-reads"
PROTOCOL = "rsi/exact-settlement-reads-protocol-v1.json"
HARNESS = "benchmarks/rsi_exact_settlement_reads.py"
INPUTS = ("benchmarks/rsi_unchanged_cycle_writes.py", *ledger.INPUTS)


class ReadProbe(ledger.Probe):
    @contextmanager
    def transaction(self):
        with super().transaction() as execute:
            def record(statement, parameters=()):
                if statement.startswith("SELECT total, external, frozen"):
                    self.writes["cycle_reads"] += 1
                return execute(statement, parameters)
            yield record


def extended(name, store):
    settings = dict(store(name), config=ledger.CONFIG, clock=lambda: 150)
    ready = ReadProbe(**settings)
    job, other = ready.admit_batch([("job", "first"), ("job", "second")])
    ready.writes.clear()
    if name == "exact-before-refund":
        ready.settle_batch([(job.receipt, ledger.EXACT), (other.receipt, ledger.ZERO)])
        writes = ready.writes
    else:
        workers = [ready, ReadProbe(**settings)]
        barrier = Barrier(2)

        def settle(worker):
            worker.writes.clear()
            barrier.wait(timeout=5)
            worker.settle(job.receipt, ledger.EXACT)

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(settle, workers))
        writes = sum((worker.writes for worker in workers), Counter())
    return dict(writes=dict(writes), **ledger.snapshot(settings))


def measure(contract):
    rows = {}
    with TemporaryDirectory() as directory, patch.object(ledger, "Probe", ReadProbe):
        for backend in ("sqlite", "postgres"):
            with ledger.stores(backend, Path(directory)) as store:
                for name in contract["cases"]:
                    evaluate = extended if name in {"exact-before-refund", "exact-concurrent"} else ledger.exercise
                    rows[f"{backend}-{name}"] = evaluate(name, store)
    return rows


def compare(rows, baseline, contract):
    for key, row in rows.items():
        name = key.partition("-")[2]
        current = dict(row, writes=dict(row["writes"]))
        old = dict(baseline[key], writes=dict(baseline[key]["writes"]))
        change = [value["writes"].pop("cycle_reads", 0) for value in (old, current)]
        expected = contract["cases"][name]
        if current != old or change != expected["reads"]:
            return False
        if any(current.get(field) != value for field, value in expected.items() if field != "reads"):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
