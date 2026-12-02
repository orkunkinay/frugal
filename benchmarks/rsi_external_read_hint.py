"""Test whether a read-only checkpoint hint lowers SQLite write-lock work safely."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_external_checkpoint import CountedGovernor, config, meter, serial, stored
from runtime.governor import vector

SUITE = "external-checkpoint-read-hint"
PROTOCOL = "rsi/external-read-hint-protocol-v1.json"
HARNESS = "benchmarks/rsi_external_read_hint.py"
INPUTS = ("benchmarks/rsi_external_checkpoint.py",)


class CheckpointHintPrototype(CountedGovernor):
    def __init__(self, path, *args, **kwargs):
        super().__init__(path, *args, **kwargs)
        self.snapshot_uri = Path(path).resolve().as_uri() + "?mode=ro"
        self.acknowledged = None
        self.probes = self.shortcuts = 0

    def checkpoint(self):
        with closing(sqlite3.connect(self.snapshot_uri, uri=True, timeout=self.timeout, isolation_level=None)) as sql:
            return self.state(sql.execute)

    def update_external(self, actual):
        if actual == self.acknowledged:
            usage = vector(actual, self.dims)
            self.probes += 1
            try:
                total, observed, frozen = self.checkpoint()
            except sqlite3.Error:
                pass
            else:
                within_budget = all(total[key] + usage[key] <= self.dims[key] for key in self.dims)
                if observed == usage and (frozen or within_budget):
                    # The database snapshot is the linearization point for a confirmed no-op.
                    self.shortcuts += 1
                    return
        super().update_external(actual)
        self.acknowledged = dict(actual)


def simulate(kind, path, name):
    policy = config()
    guard = kind(path, policy, clock=lambda: 1)
    engines = [guard]
    details = {}
    if name == "fresh":
        details["rejected"] = serial(guard, [meter(i) for i in range(1, 33)])
    elif name == "repeated":
        details["rejected"] = serial(guard, [meter(8)] * 80)
    elif name == "mixed":
        details["rejected"] = serial(guard, [meter(i) for i in range(1, 16) for _ in range(4)])
    elif name == "stale":
        guard.update_external(meter(1))
        other = CountedGovernor(path, policy, clock=lambda: 2)
        engines.append(other)
        other.update_external(meter(2))
        details["rejected"] = serial(guard, [meter(1)])
    elif name == "freeze":
        decision = guard.admit("read", "first")
        guard.update_external(meter(96))
        guard.update_external(meter(96))
        details["decisions"] = [decision.status, guard.admit("read", "next").status]
    elif name == "restart":
        guard.update_external(meter(8))
        restarted = kind(path, policy, clock=lambda: 2)
        engines.append(restarted)
        restarted.update_external(meter(8))
        details["restart"] = list(stored(restarted))
    elif name == "read-error":
        guard.update_external(meter(8))

        def broken_snapshot():
            raise sqlite3.OperationalError("controlled read failure")

        guard.checkpoint = broken_snapshot
        guard.update_external(meter(8))
    elif name == "concurrent":
        guard.update_external(meter(10))

        def operation(index):
            if index % 2:
                guard.update_external(meter(10))
                return "observation"
            return guard.admit("read", f"job-{index}").status

        with ThreadPoolExecutor(max_workers=8) as pool:
            details["decisions"] = dict(Counter(pool.map(operation, range(60))))
    details["ledger"] = list(stored(guard))
    return dict(outcome=details, writes=sum(item.writes for item in engines),
                locks=sum(item.transactions for item in engines), probes=sum(getattr(item, "probes", 0) for item in engines),
                shortcuts=sum(getattr(item, "shortcuts", 0) for item in engines))


def measure(contract):
    cases = {}
    kinds = {"control": CountedGovernor, "prototype": CheckpointHintPrototype}
    with TemporaryDirectory() as directory:
        root = Path(directory)
        for case in contract["scenarios"]:
            tracked = {label: {} for label in kinds}
            times = {label: [] for label in kinds}
            stable = True
            for trial in range(7):
                order = kinds if trial % 2 else reversed(kinds)
                for label in order:
                    path = root / f"{case}-{label}-{trial}.sqlite"
                    started = perf_counter_ns()
                    row = simulate(kinds[label], path, case)
                    times[label].append((perf_counter_ns() - started) // 1000)
                    stable &= row == tracked[label].setdefault("result", row)
            cases[case] = dict(stable=stable, **{label: dict(tracked[label]["result"], median_us=int(median(times[label])))
                                                for label in kinds})
    return cases


def compare(rows, baseline, contract):
    fields = ("outcome", "writes", "locks", "probes", "shortcuts")
    for case, row in rows.items():
        old, trial = row["control"], row["prototype"]
        if (not row["stable"] or any(old[field] != baseline[case]["control"][field] for field in fields)
                or trial["outcome"] != old["outcome"] or trial["writes"] != old["writes"]
                or trial["probes"] != contract["probes"][case] or trial["shortcuts"] != contract["shortcuts"][case]
                or old["locks"] - trial["locks"] != trial["shortcuts"]):
            return False
    return (all(rows[case]["prototype"]["median_us"] * 100 <= contract["median_ratio_percent"] *
                rows[case]["control"]["median_us"] for case in contract["timed"])
            and rows["stale"]["prototype"]["outcome"]["rejected"] == 1
            and rows["concurrent"]["prototype"]["outcome"]["decisions"] ==
                {"admitted": 18, "deferred": 12, "observation": 30})


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
