"""Test modeled object grouping with an independent time-step scheduler."""

from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "durable-object-io-placement"
PROTOCOL = "rsi/durable-placement-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_placement.py"

IO = [(name, 0, 1, 100, 1) for name in ("a", "b", "c", "d")]
FIXTURES = {
    "overlap": (IO, 3),
    "strict-overlap": (IO, 2),
    "cpu": ([(name, 0, 10, 0, 2) for name in ("a", "b", "c")], 24),
    "queueing": ([(name, 0, 10, 15, 10) for name in ("a", "b", "c")], 4),
    "staggered": ([(name, index * 100, 1, 10, 1) for index, name in enumerate(("a", "b", "c"))], 0),
    "one-object": ([("a", 0, 1, 10, 1), ("a", 1, 1, 10, 1)], 0),
}


def time_steps(jobs, shared):
    groups = {"pool" if shared else job[0] for job in jobs}
    ends = {}
    total = 0
    for group in groups:
        rows = {index: job for index, job in enumerate(jobs) if shared or job[0] == group}
        now = 0
        available = {index: (row[1], False) for index, row in rows.items()}
        active = set()
        while available:
            ready = [index for index, (time, _) in available.items() if time <= now]
            if not ready:
                now += 1
                continue
            index = min(ready, key=lambda key: (available[key][0], key))
            _, finishing = available.pop(index)
            _, _, pre, wait, post = rows[index]
            if not finishing and wait:
                active.add(index)
                for _ in range(pre):
                    total += bool(active)
                    now += 1
                available[index] = (now + wait, True)
            else:
                active.add(index)
                for _ in range(post if finishing else pre + post):
                    total += bool(active)
                    now += 1
                active.remove(index)
                ends[index] = now
            # Count idle time once if at least one pending request keeps the object active.
            while active and available and all(time > now for time, _ in available.values()):
                total += 1
                now += 1
    return dict(active_ms=total, latency_ms=[ends[index] - row[1] for index, row in enumerate(jobs)])


def oracle(jobs, bound):
    before, after = (time_steps(jobs, shared) for shared in (False, True))
    delay = max((a - b for b, a in zip(before["latency_ms"], after["latency_ms"], strict=True)), default=0)
    reduction = before["active_ms"] - after["active_ms"]
    return dict(baseline=before, grouped=after, delay_ms=delay, saved_active_ms=reduction,
                decision="grouped" if reduction > 0 and delay <= bound else "baseline")


def measure(contract):
    if not (ROOT / "benchmarks/fixtures/durable_placement.py").exists():
        return dict.fromkeys(contract["scenarios"])
    from benchmarks.fixtures.durable_placement import compare_placement

    rows = {name: compare_placement(jobs, bound) for name, (jobs, bound) in FIXTURES.items()}
    rng = Random(contract["seed"])
    matched = 0
    outcomes = dict.fromkeys(("grouped", "baseline"), 0)
    for _ in range(contract["trials"]):
        jobs = [(rng.choice("abcd"), rng.randrange(16), rng.randrange(1, 6), rng.randrange(12), rng.randrange(1, 6))
                for _ in range(rng.randrange(1, 9))]
        bound = rng.randrange(10)
        actual = compare_placement(jobs, bound)
        matched += actual == oracle(jobs, bound)
        outcomes[actual["decision"]] += 1
    rows["generated"] = dict(matched=matched, **outcomes)
    return rows


def compare(rows, reference, contract):
    generated = rows["generated"]
    return (all(row is None for row in reference.values())
            and all(rows[name] == expected for name, expected in contract["expected"].items())
            and generated["matched"] == contract["trials"] == generated["grouped"] + generated["baseline"]
            and min(generated["grouped"], generated["baseline"]) >= contract["minimum_each"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__,
        inputs=("engine/durable_duration.py",))
