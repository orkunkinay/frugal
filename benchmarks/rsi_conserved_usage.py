"""Compare independent usage ranges with an exact conserved-total allocation."""

from fractions import Fraction
from itertools import product
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "conserved-linear-usage-charges"
PROTOCOL = "rsi/conserved-usage-protocol-v1.json"
HARNESS = "benchmarks/rsi_conserved_usage.py"


def inputs(name):
    if name == "within":
        yield [(0, 60, 1), (0, 60, 4)], 60, 20, 250
    elif name == "above":
        yield [(0, 60, 1), (0, 60, 4)], 60, 20, 30
    elif name == "different-caps":
        yield [(1, 6, 3), (3, 5, 9), (0, 8, 2)], 12, 5, 75
    elif name == "same-price":
        yield [(0, 9, 3)] * 3, 12, 2, 34
    elif name == "credit-covers":
        yield [(0, 8, 2), (0, 8, 3)], 8, 30, 0
    elif name == "repeating-rate":
        yield [(0, 3, "1/3"), (0, 3, "2/3")], 1, 0, "2/3"
    elif name == "impossible":
        yield [(3, 6, 1), (2, 5, 2)], 4, 0, 10
    elif name == "large-total":
        yield [(0, 10**12, 2), (0, 10**12, 3), (0, 10**12, 6)], 10**12, 10, 6 * 10**12 - 10
    else:
        random = Random(856051)
        for _ in range(100):
            bins = []
            for _ in range(random.randint(2, 6)):
                low = random.randint(0, 4)
                bins.append((low, low + random.randint(0, 5), random.randint(0, 8)))
            total = random.randint(sum(row[0] for row in bins), sum(row[1] for row in bins))
            yield bins, total, random.randint(0, 30), random.randint(0, 90)


def expected(bins, total, credit, name):
    if name == "large-total":
        return 2 * total - credit, 6 * total - credit
    rates = [Fraction(rate) for _, _, rate in bins]
    costs = []
    for allocation in product(*(range(low, high + 1) for low, high, _ in bins)):
        if sum(allocation) == total:
            costs.append(max(0, sum(value * rate for value, rate in zip(allocation, rates, strict=True)) - credit))
    return (min(costs), max(costs)) if costs else None


def independent(bins, credit):
    return tuple(max(0, sum(row[index] * Fraction(row[2]) for row in bins) - credit) for index in range(2))


def decision(result, budget):
    if result is None:
        return "invalid"
    low, high = result
    return "above" if low > budget else "within" if high <= budget else "uncertain"


def show(result, budget):
    return None if result is None else [str(result[0]), str(result[1]), decision(result, budget)]


def evaluate(name, bins, total, credit, budget):
    target = expected(bins, total, credit, name)
    box = independent(bins, credit)
    budget = Fraction(budget)
    try:
        from benchmarks.fixtures.conserved_usage import cost_bounds
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.conserved_usage":
            raise
        actual = None
    else:
        try:
            actual = show(cost_bounds(bins, total, credit), budget)
        except ValueError:
            actual = "invalid"
    target = "invalid" if target is None else show(target, budget)
    return dict(box=show(box, budget), target=target, actual=actual)


def measure(contract):
    return {name: [evaluate(name, *case) for case in inputs(name)] for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, cases in rows.items():
        if len(cases) != len(baseline[name]) or not all(
            row["actual"] == row["target"] and dict(row, actual=None) == old
            for row, old in zip(cases, baseline[name], strict=True)
        ):
            return False
    seeded = rows["seeded"]
    return (len(seeded) == contract["trials"] and all(rows[name][0]["actual"] == target
            for name, target in contract["expected"].items()) and sum(
                row["box"][2] == "uncertain" and row["actual"][2] != "uncertain" for row in seeded
            ) >= contract["minimum_resolved"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
