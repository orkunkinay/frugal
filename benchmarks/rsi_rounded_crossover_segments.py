"""Refine unresolved price ranges at billing-block changes rather than every point."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.rounded_crossover_bounds import certified_ranges
from benchmarks.frozen_checked import run
from benchmarks.rsi_affine_bill_crossover import arm
from benchmarks.rsi_rounded_crossover_bounds import band_labels, labels, seeded
from engine.data import load

SUITE = "rounded-crossover-boundary-refinement"
PROTOCOL = "rsi/rounded-crossover-segments-protocol-v1.json"
HARNESS = "benchmarks/rsi_rounded_crossover_segments.py"
INPUTS = ("benchmarks/rsi_affine_bill_crossover.py", "benchmarks/rsi_rounded_crossover_bounds.py",
          "benchmarks/fixtures/rounded_crossover_bounds.py")


def named():
    rate = load(ROOT / "pricing/catalog.json")["profiles"]["cloudflare-r2"]["meters"]["standard_class_a"]
    rounded = dict(arm(offset=1000000, fixed=1), tariff=rate)
    expensive = dict(arm(offset=1000000, slope=2), tariff=rate)
    continuous = dict(expensive, fixed=1, tariff={key: value for key, value in rate.items() if key != "billing_increment"})
    regular = dict(rounded, fixed=0)
    declining = (arm(offset=40, slope=-2), arm(offset=20, slope=-1, fixed=5, billing_increment=4))
    oscillation = arm(billing_increment=4), arm(billing_increment=6)
    return {
        "r2-blocks": (expensive, rounded, 0, 10**12, 16, False),
        "million-wide": (continuous, regular, 0, 10**12, 8, False),
        "declining": (*declining, 0, 20, 16, True),
        "fractional-blocks": (arm(offset="5.5", slope="-0.5", billing_increment="2.5"),
                              arm(offset="1.25", slope="0.25", billing_increment="0.75"), 0, 10, 16, True),
        "sparse-oscillation": (*oscillation, 0, 30, 16, True),
        "dense-oscillation": (*oscillation, 0, 10**12, 8, False),
        "bounded-walk": (*oscillation, 0, 30, 1, True),
        "capped": (arm(), arm((9, 1, 1), billing_increment=4), 0, 9, 10, False),
    }


def score(predicted, actual):
    known = wrong = 0
    for claim, observed in zip(band_labels(predicted), actual, strict=True):
        known += claim != "unknown"
        wrong += claim != "unknown" and claim != observed
    return known, wrong


def measure(contract):
    refine = None
    if (ROOT / "benchmarks/fixtures/rounded_crossover_segments.py").is_file():
        from benchmarks.fixtures.rounded_crossover_segments import refine_boundaries as refine

    data = {}
    for name, (before, after, first, last, budget, check) in named().items():
        old = certified_ranges(before, after, first, last, budget)
        result = refine(before, after, first, last, budget) if refine is not None else None
        oracle = score(result["bands"], labels(before, after, first, last)) if check and result is not None else None
        data[name] = dict(previous=old, candidate=result, oracle=None if oracle is None else list(oracle), budget=budget)
    seeded_rows = dict(cases=0, points=0, previous_known=0, known=0, incorrect=0, segments=0, evaluations=0)
    budget = contract["segment_budget"]
    for before, after, first, last in seeded(contract["seed"], contract["trials"]):
        actual = labels(before, after, first, last)
        seeded_rows["cases"] += 1
        seeded_rows["points"] += len(actual)
        old = certified_ranges(before, after, first, last, budget)
        seeded_rows["previous_known"] += score(old["bands"], actual)[0]
        if refine is not None:
            new = refine(before, after, first, last, budget)
            correct, incorrect = score(new["bands"], actual)
            seeded_rows["known"] += correct
            seeded_rows["incorrect"] += incorrect
            seeded_rows["segments"] += new["segments"]
            seeded_rows["evaluations"] += new["analytic_evaluations"] + new["refinement_evaluations"]
    data["seeded"] = seeded_rows
    return data


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        row, prior = rows[name], baseline[name]
        result = row["candidate"]
        if (row["previous"] != prior["previous"] or row["budget"] != prior["budget"] or prior["candidate"] is not None
                or not 0 <= result["segments"] <= row["budget"]
                or result["unresolved_points"] != expected["unresolved"]
                or ("bands" in expected and result["bands"] != expected["bands"])
                or ("oracle" in expected and row["oracle"] != expected["oracle"])
                or ("saved" in expected and prior["previous"]["unresolved_points"] < expected["saved"])):
            return False
    seed, old = rows["seeded"], baseline["seeded"]
    return (seed["cases"] == old["cases"] == contract["trials"] and seed["points"] == old["points"]
            and seed["previous_known"] == old["previous_known"] <= seed["known"]
            and seed["incorrect"] == 0 and seed["segments"] <= seed["cases"] * contract["segment_budget"]
            and rows["r2-blocks"]["candidate"]["refinement_evaluations"] <= contract["r2_evaluation_limit"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
