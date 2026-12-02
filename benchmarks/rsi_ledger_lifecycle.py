"""Compare the complete local ledger lifecycle before and after statement grouping."""

from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from types import ModuleType
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import git, run
from benchmarks.rsi_batch_history import stores
from engine.data import as_json
from runtime.governor import Governor

SUITE = "batched-ledger-lifecycle-overhead"
PROTOCOL = "rsi/ledger-lifecycle-protocol-v1.json"
HARNESS = "benchmarks/rsi_ledger_lifecycle.py"
INPUTS = ("benchmarks/rsi_batch_history.py", "benchmarks/rsi_supabase_exact_count.py",
          "benchmarks/rsi_supabase_default_select.py")


def historical_runtime(contract):
    revision = contract["previous"]
    content = git(ROOT, "show", f"{revision}:runtime/governor.py")
    if sha256(content).hexdigest() != contract["previous_sha256"]:
        raise ValueError("historical governor does not match the reviewed baseline")
    module = ModuleType("frugal_history_lifecycle")
    sys.modules[module.__name__] = module
    exec(compile(content, f"governor.py at {revision}", "exec"), vars(module))
    return module.Governor


def instrument(base):
    class Instrumented(base):
        def __init__(self, settings):
            self.counts = Counter()
            super().__init__(**settings)

        @contextmanager
        def transaction(self):
            with super().transaction() as execute:
                self.counts["transactions"] += 1

                def counted(statement, arguments=()):
                    self.counts["statements"] += 1
                    self.counts["database_clocks"] += statement.startswith("SELECT floor(extract(epoch FROM clock_timestamp())")
                    return execute(statement, arguments)

                yield counted

    return Instrumented


def execute_lifecycle(worker, jobs, size, previous=None):
    if size == 1:
        decisions = [worker.admit(*item) for item in jobs]
    else:
        decisions = [decision for start in range(0, len(jobs), size) for decision in worker.admit_batch(jobs[start:start+size])]
    receipts = [item.receipt for item in decisions] if previous is None else previous
    work = [(receipt, {"units": 4}) for receipt in receipts]
    if size == 1:
        for item in work:
            worker.settle(*item)
    else:
        for start in range(0, len(work), size):
            worker.settle_batch(work[start:start+size])
    return dict(Counter(item.status for item in decisions)), receipts


def trial(governor, settings, mode, size, limit):
    config = dict(version=1, start=0, end=2**42, budget={"units": limit * 10}, reserve={"units": 0},
                  burst={"units": limit * 10}, operations={"job": {"run": {"cost": {"units": 10}, "priority": "essential"}}})
    worker = governor(dict(settings, config=config))
    jobs = [("job", f"local-{index}") for index in range(limit)]
    previous = execute_lifecycle(worker, jobs, size)[1] if mode == "replay" else None
    worker.counts.clear()
    started = perf_counter_ns()
    outcomes, receipts = execute_lifecycle(worker, jobs, size, previous)
    elapsed = perf_counter_ns() - started
    count = dict(worker.counts)
    with worker.transaction() as execute:
        stored, external, frozen = worker.state(execute)
        rows = execute("SELECT operation, action, reserved, actual FROM frugal_admissions ORDER BY key").fetchall()
    return dict(counts=count, outcomes=outcomes, receipts=len(set(receipts)), contents=[stored, external, frozen, len(rows)],
                settled=sum(item[-1] is not None for item in rows), digest=sha256(as_json(rows).encode()).hexdigest()), elapsed


def measure(contract):
    variants = {"prior": instrument(historical_runtime(contract)), "current": instrument(Governor)}
    result = {}
    with TemporaryDirectory() as directory:
        for backend in ("sqlite", "postgres"):
            with stores(backend, Path(directory)) as factory:
                for mode in ("fresh", "replay"):
                    for shape in ("single", "group"):
                        size = 1 if shape == "single" else contract["batch"]
                        stable, samples = {}, {key: [] for key in variants}
                        for index in range(contract["repetitions"]):
                            order = ("prior", "current") if index % 2 == 0 else ("current", "prior")
                            for label in order:
                                folder = factory(f"{mode}-{shape}-{label}-{index}")
                                measured, elapsed = trial(variants[label], folder, mode, size, contract["jobs"])
                                if stable.setdefault(label, measured) != measured:
                                    raise ValueError("ledger lifecycle results changed across identical runs")
                                samples[label].append(elapsed)
                        for label in variants:
                            result[f"{backend}-{mode}-{label}-{shape}"] = dict(stable[label], median_ns=median(samples[label]),
                                                                              observed_ns=samples[label])
    return result


def compare(rows, baseline, contract):
    size = contract["jobs"]
    for key, row in rows.items():
        backend, mode, era, shape = key.split("-")
        prior = baseline[key]
        count = row["counts"]
        clocks = size if backend == "postgres" and mode == "fresh" else 0
        control = rows[f"{backend}-{mode}-prior-single"]
        expected = contract["statements"][key]
        if not (all(row[field] == prior[field] for field in ("counts", "outcomes", "receipts", "contents", "settled", "digest"))
                and all(row[field] == control[field] for field in ("outcomes", "receipts", "contents", "settled", "digest"))
                and row["outcomes"] == {("admitted" if mode == "fresh" else "duplicate"): size}
                and row["settled"] == row["receipts"] == size
                and row["contents"] == [{"units": 4 * size}, {"units": 0}, False, size]
                and count == {"statements": expected, "transactions": 2 * (size if shape == "single" else size // contract["batch"]),
                              "database_clocks": clocks}
                and len(row["observed_ns"]) == contract["repetitions"] and row["median_ns"] > 0):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
