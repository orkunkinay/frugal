"""Check that repeated external budget observations preserve state without extra writes."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from runtime.governor import Governor

SUITE = "repeat-external-budget-checkpoint"
PROTOCOL = "rsi/external-checkpoint-protocol-v1.json"
HARNESS = "benchmarks/rsi_external_checkpoint.py"


class CountedGovernor(Governor):
    def __init__(self, *args, **kwargs):
        self.transactions = self.writes = 0
        super().__init__(*args, **kwargs)

    @contextmanager
    def transaction(self):
        with super().transaction() as execute:
            self.transactions += 1

            def track(statement, params=()):
                self.writes += statement.startswith("UPDATE frugal_cycles SET external = ")
                return execute(statement, params)

            yield track


def meter(calls, transfer=0):
    return dict(calls=calls, transfer=transfer)


def config(start=0, end=100, external=0):
    return dict(version=1, start=start, end=end, budget=meter(100, 1000), reserve=meter(0), burst=meter(100, 1000),
                external=meter(external), operations={"read": {"only": {"cost": meter(5, 2), "priority": "essential"}}})


def stored(engine):
    with engine.transaction() as execute:
        return list(engine.state(execute))


def serial(engine, values):
    rejected = 0
    for value in values:
        try:
            engine.update_external(value)
        except ValueError:
            rejected += 1
    return rejected


def measure_one(name, path):
    current = config(external=10 if name == "concurrent" else 0)
    guard = CountedGovernor(path, current, clock=lambda: 1)
    engines = [guard]
    output = {}
    if name == "zero-repeats":
        output["rejected"] = serial(guard, [meter(0)] * 40)
    elif name == "repeated":
        output["rejected"] = serial(guard, [meter(1)] * 80)
    elif name == "fresh":
        output["rejected"] = serial(guard, [meter(index) for index in range(1, 33)])
    elif name == "mixed":
        output["rejected"] = serial(guard, [meter(5), meter(5), meter(5, 2), meter(4, 3), meter(6, 4), meter(6, 4)])
    elif name == "freeze":
        first = guard.admit("read", "first-key")
        guard.update_external(meter(96))
        guard.update_external(meter(96))
        restarted = CountedGovernor(path, current, clock=lambda: 2)
        engines.append(restarted)
        output["decisions"] = [first.status, restarted.admit("read", "first-key").status,
                               restarted.admit("read", "next-key").status]
    elif name == "settled-overrun":
        first = guard.admit("read", "first-key")
        guard.settle(first.receipt, meter(6, 2))
        guard.update_external(meter(0))
        output["decisions"] = [first.status, guard.admit("read", "next-key").status]
    elif name == "new-cycle":
        guard.update_external(meter(10))
        guard.update_external(meter(10))
        next_cycle = CountedGovernor(path, config(start=100, end=200), clock=lambda: 110)
        engines.append(next_cycle)
        next_cycle.update_external(meter(0))
        output["new_cycle"] = stored(next_cycle)
    elif name == "concurrent":
        def run_operation(index):
            if index % 2:
                guard.update_external(meter(10))
                return "observation"
            return guard.admit("read", f"work-{index}").status

        with ThreadPoolExecutor(max_workers=8) as tasks:
            output["decisions"] = dict(Counter(tasks.map(run_operation, range(60))))
    output["ledger"] = stored(guard)
    return dict(quality=output, writes=sum(engine.writes for engine in engines),
                transactions=sum(engine.transactions for engine in engines))


def measure(contract):
    result = {}
    with TemporaryDirectory() as location:
        for name in contract["scenarios"]:
            started = perf_counter_ns()
            row = measure_one(name, Path(location) / (name + ".sqlite"))
            result[name] = dict(row, elapsed_ms=round((perf_counter_ns() - started) / 1e6, 2))
    return result


def compare(rows, baseline, contract):
    return (all(row["quality"] == baseline[name]["quality"] and row["transactions"] == baseline[name]["transactions"]
                and row["writes"] == contract["writes"][name] and baseline[name]["writes"] == contract["baseline_writes"][name]
                for name, row in rows.items())
            and rows["concurrent"]["quality"]["decisions"] == {"admitted": 18, "deferred": 12, "observation": 30}
            and rows["freeze"]["quality"]["decisions"] == ["admitted", "duplicate", "frozen"]
            and rows["mixed"]["quality"]["rejected"] == 1)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
