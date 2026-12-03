"""Certify price directions even when one tariff rounds quantities upward."""

from fractions import Fraction
from math import ceil
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_affine_bill_crossover import arm, direction, reference
from engine.affine_crossover import crossover

SUITE = "rounded-demand-crossover-bounds"
PROTOCOL = "rsi/rounded-crossover-protocol-v1.json"
HARNESS = "benchmarks/rsi_rounded_crossover_bounds.py"
INPUTS = ("benchmarks/rsi_affine_bill_crossover.py",)


def rounded_price(variant, point):
    rate = dict(variant["tariff"])
    block = rate.pop("billing_increment", None)
    if block is None:
        return reference(variant, point)
    size = Fraction(block)
    allowance = Fraction(rate.get("included", 0))
    quantity = Fraction(variant["offset"]) + Fraction(variant["slope"]) * point
    units = size * ceil(max(0, quantity - allowance) / size)
    return reference(dict(variant, tariff=rate, slope=0, offset=allowance + units), point)


def labels(before, after, first, last):
    return [direction(rounded_price(before, point), rounded_price(after, point)) for point in range(first, last + 1)]


def named():
    small, medium = arm(billing_increment=4), arm(billing_increment=6)
    base, candidate = arm(slope=2), arm(fixed=5, billing_increment=4)
    finite = arm((9, 1, 1), billing_increment=4)
    return {
        "recover-ties": (arm(), small, 0, 16, 32),
        "bounded-large": (base, candidate, 0, 10**12, 8),
        "analytic-only": (base, candidate, 0, 10**12, 0),
        "oscillation": (small, medium, 0, 100, 8),
        "credit-clipping": (arm(credit=3), arm(credit=3, billing_increment=4), 0, 8, 10),
        "capped-known": (arm(slope=0, fixed=4), finite, 0, 8, 10),
        "capped-unknown": (arm(slope=0, fixed=4), finite, 0, 9, 10),
        "identical": (small, small, 0, 10**12, 0),
    }


def seeded(seed, count):
    random = Random(seed)
    for _ in range(count):
        variants = []
        first, last = random.randrange(3), random.randrange(50, 105)
        for index in range(2):
            split = random.randrange(5, 60)
            tiers = ((split, random.randrange(6), random.randrange(1, 4)),
                     (None, random.randrange(6), random.randrange(1, 4)))
            slope = random.randrange(-3, 6)
            rounding = {"billing_increment": random.randrange(2, 12)} if index == 1 or random.randrange(2) else {}
            variants.append(arm(*tiers, included=random.randrange(18), slope=slope,
                                offset=max(0, -slope * last) + random.randrange(11), fixed=random.randrange(12),
                                credit=random.randrange(12), **rounding))
        yield *variants, first, last


def band_labels(bands):
    return [label for first, last, label in bands for _ in range(first, last + 1)]


def measure(contract):
    candidate = None
    if (ROOT / "benchmarks/fixtures/rounded_crossover_bounds.py").is_file():
        from benchmarks.fixtures.rounded_crossover_bounds import certified_ranges as candidate

    result = {}
    for name, (before, after, first, last, budget) in named().items():
        original = crossover(before, after, first, last)
        if candidate is None:
            result[name] = dict(previous=original["bands"], candidate=None, budget=budget)
            continue
        proposed = candidate(before, after, first, last, budget)
        result[name] = dict(previous=original["bands"], candidate=proposed, budget=budget)
    tested = points = proved = incorrect = exact = analytic = 0
    for before, after, first, last in seeded(contract["seed"], contract["trials"]):
        actual = labels(before, after, first, last)
        tested += 1
        points += len(actual)
        if candidate is None:
            continue
        outcome = candidate(before, after, first, last, contract["refinement_limit"])
        predicted = band_labels(outcome["bands"])
        for claim, observed in zip(predicted, actual, strict=True):
            proved += claim != "unknown"
            incorrect += claim != "unknown" and claim != observed
        exact += outcome["exact_evaluations"]
        analytic += outcome["analytic_evaluations"]
    result["seeded"] = dict(tested=tested, points=points, proved=proved, incorrect=incorrect,
                            exact_evaluations=exact, analytic_evaluations=analytic)
    return result


def compare(rows, prior, contract):
    for name, bands in contract["expected"].items():
        row = rows[name]
        result = row["candidate"]
        if (prior[name]["candidate"] is not None or row["previous"] != prior[name]["previous"]
                or row["budget"] != prior[name]["budget"] or result["bands"] != bands
                or result["exact_evaluations"] > row["budget"]
                or result["unresolved_points"] != sum(last - first + 1 for first, last, label in bands if label == "unknown")):
            return False
    checked, baseline = rows["seeded"], prior["seeded"]
    return (checked["tested"] == baseline["tested"] == contract["trials"] and checked["points"] == baseline["points"]
            and checked["incorrect"] == 0 and 100 * checked["proved"] >= contract["minimum_percent"] * checked["points"]
            and checked["exact_evaluations"] <= checked["tested"] * contract["refinement_limit"]
            and rows["bounded-large"]["candidate"]["analytic_evaluations"] <= contract["analytic_limit"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
