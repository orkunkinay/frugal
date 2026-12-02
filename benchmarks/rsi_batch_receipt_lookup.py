"""Compare grouped settlement receipt reads with exact state and rollback controls."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_batch_history import ObservedGovernor, stores
from engine.data import as_json

SUITE = "batched-settlement-receipt-lookup"
PROTOCOL = "rsi/batch-receipt-lookup-protocol-v1.json"
HARNESS = "benchmarks/rsi_batch_receipt_lookup.py"
INPUTS = ("benchmarks/rsi_batch_history.py", "benchmarks/rsi_supabase_exact_count.py",
          "benchmarks/rsi_supabase_default_select.py")


class SettlementGovernor(ObservedGovernor):
    @contextmanager
    def transaction(self):
        with super().transaction() as execute:
            def recorded(statement, params=()):
                if statement.startswith("SELECT ") and "FROM frugal_admissions WHERE cycle = ? AND token " in statement:
                    self.stats["receipt_reads"] += 1
                    self.stats["tokens"] = max(self.stats["tokens"], len(params) - 1)
                if statement.startswith("UPDATE frugal_admissions SET actual"):
                    self.stats["receipt_writes"] += 1
                if statement.startswith("UPDATE frugal_cycles SET total"):
                    self.stats["cycle_writes"] += 1
                return execute(statement, params)

            yield recorded


def exercise(name, factory):
    config = dict(version=1, start=100, end=200, budget={"units": 320}, reserve={"units": 0}, burst={"units": 320},
                  operations={"job": {"run": {"cost": {"units": 10}, "priority": "essential"}}})
    settings = dict(factory(name), config=config, clock=lambda: 140)
    workers = [SettlementGovernor(**settings)]
    service = workers[0]
    sizes = {"fresh": 32, "existing": 32, "same-batch": 5, "conflict": 3, "stored-conflict": 3,
             "outside": 1, "unknown": 2, "overrun-refund": 2, "concurrent": 8, "single": 1}
    receipts = [item.receipt for item in service.admit_batch([("job", str(i)) for i in range(sizes[name])])]
    work = [(receipt, {"units": 4}) for receipt in receipts]
    if name == "existing":
        service.settle_batch(work)
    elif name == "same-batch":
        work = [item for item in work for _ in range(2)]
    elif name == "conflict":
        work = [work[0], (receipts[0], {"units": 5}), work[2]]
    elif name == "stored-conflict":
        service.settle(*work[0])
        work = [work[1], (receipts[0], {"units": 5})]
    elif name == "outside":
        later = dict(settings, config=dict(config, start=200, end=300), clock=lambda: 240)
        workers = [SettlementGovernor(**later)]
        service = workers[0]
        new = service.admit("job", "future").receipt
        work = [(new, {"units": 4}), work[0]]
    elif name == "unknown":
        work = [work[0], ("0" * 64, {"units": 3})]
    elif name == "overrun-refund":
        work = [(receipts[0], {"units": 18}), (receipts[1], {"units": 0})]
    elif name == "concurrent":
        workers += [SettlementGovernor(**settings) for _ in range(2)]
    for worker in workers:
        worker.stats.clear()

    started = perf_counter_ns()
    error = None
    try:
        if name == "single":
            service.settle(*work[0])
            service.settle(*work[0])
        elif name == "concurrent":
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda i: workers[i % 3].settle_batch(work), range(4)))
        else:
            service.settle_batch(work)
    except ValueError as problem:
        error = str(problem)
    elapsed_ns = perf_counter_ns() - started
    stats = {key: sum(worker.stats[key] for worker in workers)
             for key in ("transactions", "reads", "receipt_reads", "receipt_writes", "cycle_writes")}
    stats["tokens"] = max(worker.stats["tokens"] for worker in workers)
    with service.transaction() as execute:
        total, external, frozen = service.state(execute)
        rows = execute("SELECT cycle, reserved, actual FROM frugal_admissions ORDER BY key").fetchall()
    current = sum(cycle == service.start for cycle, _, _ in rows)
    settled = sum(cycle == service.start and actual is not None for cycle, _, actual in rows)
    return dict(stats=stats, elapsed_ns=elapsed_ns, error=error,
                contents=[total, external, frozen, current, settled, len(rows) - current],
                state=sha256(as_json(rows).encode()).hexdigest())


def measure(contract):
    rows = {}
    with TemporaryDirectory() as directory:
        for backend in ("sqlite", "postgres"):
            with stores(backend, Path(directory)) as factory:
                for name in contract["cases"]:
                    rows[f"{backend}-{name}"] = exercise(name, factory)
    return rows


def compare(rows, baseline, contract):
    for key, row in rows.items():
        prior = baseline[key]
        name = key.split("-", 1)[1]
        rules = contract["cases"][name]
        expected = [{"units": rules["units"]}, {"units": 0}, rules["frozen"], *rules["counts"]]
        if not (row["contents"] == prior["contents"] == expected and row["state"] == prior["state"]
                and row["error"] == prior["error"] == contract["errors"].get(name)
                and prior["stats"]["receipt_reads"] == rules["before"] and row["stats"]["receipt_reads"] == rules["after"]
                and row["stats"]["tokens"] == rules["tokens"]
                and all(row["stats"][metric] == prior["stats"][metric] for metric in
                        ("transactions", "reads", "receipt_writes", "cycle_writes"))):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
