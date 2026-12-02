"""Replay multiple meter increases against a shared account credit."""

from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "joint-increment-shared-credit"
PROTOCOL = "rsi/joint-credit-protocol-v1.json"
HARNESS = "benchmarks/rsi_joint_marginal_credit.py"


def fixture(name):
    options = [[(0, 8)], [(0, 8)]]
    eligible, other, credit, paired = [True, True], (0, 0), 10, None
    if name == "covered":
        options = [[(0, 3), (2, 5)], [(0, 2), (0, 3)]]
    elif name == "mixed":
        options = [[(0, 9)], [(5, 7)]]
        eligible, credit = [True, False], 5
    elif name == "loose-upper":
        options = [[(0, 9), (7, 12), (20, 21)], [(0, 1)]]
    elif name == "unbounded-other":
        options = [[(3, 7)], [(2, 4)]]
        other = (0, None)
    elif name == "correlated":
        options = [[(0, 2), (0, 9)], [(0, 2), (0, 9)]]
        paired = [(0, 1), (1, 0)]
    elif name == "no-credit":
        options = [[(0, 1), (5, 9)], [(0, 2), (4, 7)]]
        credit = 0
    elif name == "no-addition":
        options, credit = [[(10, 10)], [(0, 4)]], 8
    elif name == "finite-other":
        options, other = [[(0, 4)], [(2, 8)]], (1, 3)
    return options, eligible, other, credit, paired


def extreme(values):
    return [min(values), max(values)]


def oracle(options, eligible, other, credit, paired):
    increases, sum_individuals = [], []
    indexes = paired or product(*(range(len(values)) for values in options))
    for choices in indexes:
        before = after = excluded = 0
        increments = []
        for ix, selected in enumerate(choices):
            start, end = options[ix][selected]
            if eligible[ix]:
                before += start
                after += end
                increments.append(end - start)
            else:
                excluded += end - start
        maximum = max(credit, other[0]) if other[1] is None else other[1]
        for outside in set((other[0], maximum)):
            net = max(0, outside + after - credit) - max(0, outside + before - credit)
            individual = sum(max(0, outside + before + delta - credit)
                             - max(0, outside + before - credit) for delta in increments)
            increases.append(excluded + net)
            sum_individuals.append(excluded + individual)
    return extreme(increases), extreme(sum_individuals)


def compare_charge(config, bound):
    options, eligible, other, credit, paired = config
    actual, naive = oracle(*config)
    ranges = [(flag, extreme([after - before for before, after in states]),
               extreme([after for _, after in states])) for flag, states in zip(eligible, options, strict=True)]
    bounds = bound(ranges, other, credit) if bound else None
    return dict(actual=actual, naive=naive, bounds=bounds)


def generated(cases, bound):
    rng = Random(9613)
    exact_min = safe = exact_max = naive_misses = 0
    measurements = []
    for index in range(cases):
        size = rng.randint(2, 4)
        options = []
        eligible = [rng.randrange(4) != 0 for _ in range(size)]
        for _ in range(size):
            starts = sorted(rng.randrange(21) for _ in range(rng.randint(1, 4)))
            ends = sorted(start + rng.randrange(1, 13) for start in starts)
            options.append(list(zip(starts, ends, strict=True)))
        other = (rng.randrange(3), rng.randrange(3, 13)) if index % 3 else (0, None)
        credit = rng.randrange(8, 66)
        row = compare_charge((options, eligible, other, credit, None), bound)
        actual, naive, found = row["actual"], row["naive"], row["bounds"]
        measurements.append([actual, naive])
        naive_misses += naive[1] < actual[1]
        if found:
            exact_min += found[0] == actual[0]
            exact_max += found[1] == actual[1]
            safe += found[0] <= actual[0] <= actual[1] <= found[1]
    return dict(cases=cases, exact_min=exact_min, exact_max=exact_max, safe=safe,
                naive_misses=naive_misses, oracle=sha256(as_json(measurements).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.joint_credit_envelope import incremental_bounds
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.joint_credit_envelope":
            raise
        incremental_bounds = None
    rows = {name: compare_charge(fixture(name), incremental_bounds)
            for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = generated(contract["trials"], incremental_bounds)
    return rows


def compare(rows, baseline, contract):
    for key, (actual, bounds) in contract["expected"].items():
        before, after = baseline[key], rows[key]
        if (before["bounds"] is not None or after["actual"] != actual or after["bounds"] != bounds
                or any(after[field] != before[field] for field in ("actual", "naive"))):
            return False
    row, old = rows["seeded"], baseline["seeded"]
    return (rows["shared"]["naive"] == [0, 0] and row["cases"] == row["exact_min"] == row["safe"] == contract["trials"]
            and row["oracle"] == old["oracle"] and row["naive_misses"] == old["naive_misses"] >= contract["naive_misses"]
            and contract["minimum_exact_upper"] <= row["exact_max"] < row["cases"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
