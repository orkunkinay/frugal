"""Compare bounded ratios with independent exhaustive joint allocations."""

from fractions import Fraction
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_bounded_unit_policy import evaluate, fixture, inputs

SUITE = "bounded-positive-denominator-policy"
PROTOCOL = "rsi/bounded-ratio-policy-protocol-v1.json"
HARNESS = "benchmarks/rsi_bounded_ratio_policy.py"
INPUTS = ("benchmarks/rsi_bounded_unit_policy.py",)


def bounded(numerator, denominator, limit, op="max"):
    if isinstance(numerator, tuple):
        document, policy = inputs(*numerator, None, limit, op=op)
    else:
        document, policy = inputs(0, None, None, limit, op=op)
        document["usage"]["work"]["value"] = numerator
        document["usage_bounds"].pop("work")
    document["usage_bounds"]["arrivals"] = dict(low=denominator[0], high=denominator[1])
    return document, policy


def workload(name):
    if name == "both-bounded":
        return bounded((4, 6), (4, 8), "1.5")
    if name == "exact-numerator":
        return bounded(3, (4, 8), "0.75")
    if name == "unknown-denominator-high":
        return bounded(3, (4, None), "0.75")
    if name == "unknown-numerator-high":
        return bounded((5, None), (2, 5), "0.99")
    if name == "zero-possible":
        return bounded(0, (0, 9), 2)
    if name == "correlated-observations":
        return bounded((1, 40), (1, 40), 1)
    if name == "exact-zero":
        return bounded(0, (2, 9), 0)
    if name == "minimum-unknown-high":
        return bounded((10, None), (4, 5), 2, "min")
    if name == "denominator-unit":
        document, policy = bounded(3, (4, 8), 1)
        document["usage"]["arrivals"]["unit"] = "bytes"
        return document, policy
    return fixture(name)


def seeded(trials):
    rng = Random(730993)
    matched = known = possible = 0
    for _ in range(trials):
        low = rng.randint(0, 8)
        high = low + rng.randint(0, 12)
        few = rng.randint(1, 8)
        many = few + rng.randint(1, 12)
        limit = f"{rng.randint(0, 3)}.{rng.randint(0, 99):02d}"
        op = rng.choice(("max", "min"))
        exact = [Fraction(numerator, denominator) for numerator in range(low, high + 1)
                 for denominator in range(few, many + 1)]
        cap = Fraction(limit)
        outcome = [value <= cap if op == "max" else value >= cap for value in exact]
        expected = "pass" if all(outcome) else "unknown" if any(outcome) else "violation"
        actual = evaluate(*bounded((low, high), (few, many), limit, op))[0]
        possible += expected != "unknown"
        known += actual != "unknown"
        matched += actual == expected
    return dict(trials=trials, matched=matched, known=known, possible=possible)


def measure(contract):
    return {name: seeded(contract["trials"]) if name == "seeded" else evaluate(*workload(name))
            for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (all(rows[name] == expected for name, expected in contract["expected"].items())
            and all(rows[name] == baseline[name] for name in contract["unchanged"])
            and all(baseline[name] == ["unknown", None, None] for name in contract["new"])
            and rows["seeded"] == dict(baseline["seeded"], matched=contract["trials"], known=baseline["seeded"]["possible"])
            and baseline["seeded"]["known"] == 0 and rows["seeded"]["known"] >= contract["minimum_resolved"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
