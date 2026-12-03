"""Check whether a reviewed partition can establish a measured outcome ratio."""

from fractions import Fraction
from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "conserved-outcome-ratio-bounds"
PROTOCOL = "rsi/conserved-outcome-ratio-protocol-v1.json"
HARNESS = "benchmarks/rsi_conserved_outcome_ratios.py"


def cases(name):
    if name == "forces-positive":
        yield [(0, 8), (0, 8), (0, 2)], 11, 8
    elif name == "narrows-rate":
        yield [(0, 9), (2, 10), (4, 5)], 10, 2
    elif name == "proves-breach":
        yield [(2, 8), (1, 8), (5, 5)], 13, "0.3"
    elif name == "still-possible-zero":
        yield [(0, 8), (0, 8)], 8, 1
    elif name == "unavailable-ceilings":
        yield [(0, 10), (0, None), (0, None)], 12, 1
    elif name == "invalid":
        yield [(3, 10), (2, 10)], 4, 1
    elif name == "large":
        yield [(10**12 - 2, 10**12 - 1), (0, 10**12)], 10**12, 10**12 - 1
    else:
        random = Random(626499)
        for _ in range(100):
            actual = [random.randint(0, 6) for _ in range(random.randint(2, 5))]
            limits = [(random.randint(0, value), value + random.randint(0, 3)) for value in actual]
            yield limits, sum(actual), f"{random.randint(0, 3)}.{random.randint(0, 9)}"


def bound_ratio(limits):
    numerator, denominator = limits[:2]
    if denominator[0] == 0:
        return None
    low = Fraction(0) if denominator[1] is None else Fraction(numerator[0], denominator[1])
    high = None if numerator[1] is None else Fraction(numerator[1], denominator[0])
    return low, high


def oracle(limits, total, name):
    if name == "large":
        return Fraction(10**12 - 2, 2), Fraction(10**12 - 1)
    alternatives = []
    for split in product(*(range(low, min(total, high) + 1 if high is not None else total + 1) for low, high in limits)):
        if sum(split) == total:
            alternatives.append(split)
    if not alternatives:
        return "invalid"
    if any(not split[1] for split in alternatives):
        return None
    ratios = [Fraction(numerator, denominator) for numerator, denominator, *_ in alternatives]
    return min(ratios), max(ratios)


def summary(result, limit):
    if result in (None, "invalid"):
        return result
    low, high = result
    status = "above" if low > limit else "within" if high is not None and high <= limit else "uncertain"
    return [str(low), None if high is None else str(high), status]


def verdict(result):
    return "uncertain" if result is None else result if result == "invalid" else result[2]


def evaluate(name, limits, total, limit):
    limit = Fraction(limit)
    baseline = summary(bound_ratio(limits), limit)
    target = summary(oracle(limits, total, name), limit)
    try:
        from benchmarks.fixtures.conserved_outcome_ratios import refine_bounds
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.conserved_outcome_ratios":
            raise
        actual = None
    else:
        try:
            actual = summary(bound_ratio(refine_bounds(limits, total)), limit)
        except ValueError:
            actual = "invalid"
    return baseline, target, actual


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        compared = [evaluate(name, *case) for case in cases(name)]
        if name == "seeded":
            oracle_digests = sha256(as_json([target for _, target, _ in compared]).encode()).hexdigest()
            resolved = sum(verdict(original) == "uncertain" and verdict(target) in {"above", "within"}
                           for original, target, _ in compared)
            rows[name] = dict(cases=len(compared), targets=oracle_digests, resolved=resolved,
                              checked=sum(actual == target for _, target, actual in compared))
        else:
            rows[name] = list(compared[0])
    return rows


def compare(rows, baseline, contract):
    return (all(rows[name] == [baseline[name][0], expected, expected] and baseline[name][1:] == [expected, None]
                for name, expected in contract["expected"].items())
            and rows["seeded"] == dict(baseline["seeded"], checked=contract["trials"])
            and rows["seeded"]["cases"] == contract["trials"]
            and rows["seeded"]["resolved"] >= contract["minimum_resolved"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
