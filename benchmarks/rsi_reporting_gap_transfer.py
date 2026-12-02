"""Evaluate budget alerts on held-out traffic across delayed reporting windows."""

from collections import Counter
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path
from random import Random
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.measurement import forecast

SUITE = "reporting-gap-high-band-transfer"
PROTOCOL = "rsi/reporting-gap-transfer-protocol-v1.json"
HARNESS = "benchmarks/rsi_reporting_gap_transfer.py"
METER = "site/requests"
START = date(2026, 12, 1)
END = date(2026, 12, 31)
PRICED_ON = "2026-12-12"
METHODS = ("reported", "expected", "high")
CONTROLS = {
    "stable-crossing": ([100] * 5, [100, 100], 9),
    "slowdown": ([100, 100, 200, 200, 300], [10, 10], 17),
    "unannounced-promotion": ([100] * 5, [300, 300], 11),
    "variable": ([100, 250, 100, 150, 200], [200, 240], 18),
    "unknown-price": ([100] * 5, [100, 100], 9),
}
SEEDS = {"steady-holdouts": 504, "growth-holdouts": 1311, "slowdown-holdouts": 492, "burst-holdouts": 901}


def price(requests):
    return 5 + max(0, requests - 500) / Fraction(50)


def inputs(history, gap, cap):
    date_at = START + timedelta(days=len(history) + gap)
    points = [dict(through=(START + timedelta(days=i)).isoformat(), usage={
        METER: {"unit": "count", "value": sum(history[:i])}}) for i in range(1, len(history) + 1)]
    return dict(version=1, start=START.isoformat(), end=END.isoformat(), scope="fixed-catalog", source="synthetic history",
                points=points, accounts={"site": "fixture"}, billable_meters={METER: "count"}, coverage="complete",
                currency="USD", budget=cap, headroom_at=date_at.isoformat(), headroom_cost=True)


def fixtures(case, count):
    if case in CONTROLS:
        yield CONTROLS[case]
        return
    random = Random(SEEDS[case])
    for _ in range(count):
        rate = random.randrange(120, 280)
        gap = random.randrange(1, 5)
        history = [rate + random.randrange(-20, 21) for _ in range(6)]
        threshold_rate = rate * random.choice((1, 2, 4, 6, 9, 12)) // 4
        cap = price(sum(history) + threshold_rate * gap)
        holdout = [rate + random.randrange(-25, 26) for _ in range(gap)]
        if case == "growth-holdouts":
            holdout = [units * 2 for units in holdout]
        elif case == "slowdown-holdouts":
            holdout = [units // 4 for units in holdout]
        elif case == "burst-holdouts":
            holdout[random.randrange(gap)] *= 4
        # Tariff amounts have at most two decimals. Keep the configured cap exact.
        yield history, holdout, f"{int(cap * 100) // 100}.{int(cap * 100) % 100:02}"


def classify(predicted, actual, cap):
    if predicted is None:
        return "unknown"
    if actual >= cap:
        return "caught-crossing" if predicted >= cap else "missed-crossing"
    return "false-alert" if predicted >= cap else "correctly-clear"


def evaluate(history, withheld, cap, stale):
    dates = "2025-12-12" if stale else PRICED_ON
    rates = {"fixture": dict(currency="USD", retrieved=dates, sources=["synthetic tariff"], fixed=5,
                             meters={"requests": dict(unit="count", included=500,
                                                     tiers=[dict(up_to=None, price=".02")])})}
    report = forecast(inputs(history, len(withheld), cap), rates, PRICED_ON)["headroom"]["cost"]
    values = [report["at_reported_usage"]["total"], *(report["cases"][name]["total"] for name in METHODS[1:])]
    # Release withheld traffic only after running the predictor.
    actual = price(sum(history) + sum(withheld))
    reported = sum(history)
    expected_rate = median(map(Fraction, history))
    oracle = None if stale else [price(usage) for usage in (reported, reported + expected_rate * len(withheld),
                                                           reported + max(history) * len(withheld))]
    predictions = [None if amount is None else Fraction(amount) for amount in values]
    identity = predictions == (oracle if oracle is not None else [None] * len(METHODS))
    return dict(values=[str(actual), *(None if value is None else str(value) for value in predictions)],
                outcomes={name: classify(prediction, actual, Fraction(cap))
                          for name, prediction in zip(METHODS, predictions, strict=True)}, correct=identity)


def measure(contract):
    report = {}
    for name in contract["scenarios"]:
        cases = [evaluate(history, hidden, cap, name == "unknown-price")
                 for history, hidden, cap in fixtures(name, contract["holdouts_per_regime"])]
        report[name] = dict(count=len(cases), correct=all(case["correct"] for case in cases),
                            observed=cases[0]["values"] if len(cases) == 1 else None,
                            results={method: dict(Counter(case["outcomes"][method] for case in cases)) for method in METHODS})
    return report


def compare(rows, baseline, contract):
    return (rows == baseline and all(row["correct"] is True and row["observed"] == contract["controls"].get(name)
                                     and row["count"] == (1 if name in contract["controls"] else contract["holdouts_per_regime"])
                                     for name, row in rows.items())
            and all(row["results"]["high"].get("missed-crossing", 0) == 0 for row in rows.values())
            and any(row["results"]["high"].get("caught-crossing", 0) > row["results"]["reported"].get("caught-crossing", 0)
                    for row in rows.values()) and rows["unknown-price"]["results"]["high"] == {"unknown": 1})


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
