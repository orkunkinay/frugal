"""Test whether an offline cache split transfers to unseen traffic and storage prices."""

from fractions import Fraction
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.cache_replay import replay_cache

SUITE = "transferable-cache-scope-allocation"
PROTOCOL = "rsi/cache-allocation-transfer-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_allocation_transfer.py"
TOTAL = 6
EQUAL = (3, 3)


def traces(case):
    a, b = [(1, 2), (2, 2)] * 6, [(1, 2)] * 12
    if case == "scope-shift":
        a, b = [(1, 2)] * 12, [(1, 2), (2, 1)] * 6
    if case == "new-keys":
        a = [(i, 2) for i in range(12)]
    steady = dict(version=1, strategy="lru", capacity_unit="bytes", ttl_seconds=60,
                  capacities=list(range(TOTAL + 1)), residency_end_seconds=36)
    result = [dict(steady, requests=[[key, size, i, size] for i, (key, size) in enumerate(entries)])
              for entries in (a, b)]
    if case == "invalidation":
        result[0]["invalidations"] = [[4, 1]]
    return result


def cost_curve(documents, residency_price):
    reports = [replay_cache(doc) for doc in documents]
    matched = sum(report["requests"] for report in reports) == 24
    estimates = {}
    for left in range(TOTAL + 1):
        split = left, TOTAL - left
        rows = [report["capacities"][capacity] for report, capacity in zip(reports, split, strict=True)]
        origin = sum(row["origin_requests"] for row in rows)
        residency = sum(row["residency"]["eager_expiry_byte_seconds"] for row in rows)
        estimates[split] = None if residency_price is None else Fraction(origin) + residency * residency_price
    return estimates, matched


def best(costs):
    known = [split for split, cost in costs.items() if cost is not None]
    return min(known, key=lambda split: (costs[split], abs(split[0] - split[1]), split)) if known else None


def evaluate(case, expected, calibrated):
    price = None if case == "unpriced-storage" else Fraction(1, 4) if case == "storage-repriced" else 0
    results, matched = cost_curve(traces(case), price)
    oracle = best(results)
    equal_cost, optimized_cost = results[EQUAL], results[calibrated]
    oracle_cost = None if oracle is None else results[oracle]
    numbers = [None if n is None else str(n) for n in (equal_cost, optimized_cost, oracle_cost)]
    observed = [list(calibrated), None if oracle is None else list(oracle), *numbers]
    direction = ("unknown" if equal_cost is None else "same" if equal_cost == optimized_cost else
                 "lower" if optimized_cost < equal_cost else "higher")
    return dict(observed=observed, direction=direction, correct=matched and observed == expected)


def measure(contract):
    calibration, _ = cost_curve(traces("calibration"), 0)
    selected = best(calibration)
    return {case: evaluate(case, contract["expected"][case], selected) for case in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (rows == baseline and all(row["correct"] and row["observed"] == contract["expected"][key]
                                     for key, row in rows.items())
            and all(row["direction"] in {"lower", "same"} for key, row in rows.items() if key != "unpriced-storage")
            and any(row["direction"] == "lower" for row in rows.values())
            and rows["unpriced-storage"]["direction"] == "unknown")


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
