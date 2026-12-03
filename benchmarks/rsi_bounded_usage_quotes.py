"""Price matched usage intervals with shared credits and unknown coverage."""

from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "monotone-usage-charge-bounds"
PROTOCOL = "rsi/bounded-usage-quotes-protocol-v1.json"
HARNESS = "benchmarks/rsi_bounded_usage_quotes.py"
DATE = "2026-12-03"
METERS = ("team/a", "team/b", "team/logs")
PROFILES = {"scope": {
    "currency": "USD", "fixed": 10, "credit": 5, "retrieved": DATE, "valid_days": 60,
    "sources": ["Synthetic fixture, deterministic tariff"],
    "meters": {
        "a": {"unit": "count", "included": 3, "credit_eligible": True,
              "tiers": [{"up_to": 3, "price": 2}, {"up_to": None, "price": 4}]},
        "b": {"unit": "count", "credit_eligible": True, "billing_increment": 2,
              "tiers": [{"up_to": None, "price": 1}]},
        "logs": {"unit": "count", "included": 2, "tiers": [{"up_to": None, "price": 1}]},
        "unknown_rate": {"unit": "count"},
    },
}}


def document(values, budget=20, coverage="complete"):
    raw = dict(version=1, kind="measured", source="Synthetic reviewed usage bounds", scope="team-month",
               currency="USD", accounts={"team": "scope"}, coverage=coverage, budget=budget,
               usage={}, usage_bounds={})
    for meter, value in zip(METERS, values, strict=True):
        raw["usage"][meter] = dict(unit="count", value=None if isinstance(value, tuple) else value)
        if isinstance(value, tuple):
            raw["usage_bounds"][meter] = dict(zip(("low", "high"), value, strict=True))
    return raw


def cases():
    scope = PROFILES["scope"]
    missing_fee = dict(PROFILES, scope=dict(scope, fixed=None))
    bad_unit = document((4, 3, 2))
    bad_unit["usage"][METERS[1]]["unit"] = "GB"
    disjoint = document(((4, 6), (2, 4), (2, 7)))
    unknown_price = document((9, 3, 2))
    unknown_price["usage"]["team/unknown_rate"] = dict(unit="count", value=1)
    bad_coverage = document((3, 1, 2), coverage="unspecified")
    thirds = dict(PROFILES, scope=dict(scope, fixed=0, credit=0,
                   meters=dict(scope["meters"], a={"unit": "count", "tiers": [{"up_to": None, "price": 1, "per": 3}]})))
    one_third = document((1, 0, 0), "0." + "3" * 30)
    return {
        "exact-budget": (document((3, 4, 2), 10), PROFILES, DATE),
        "bounded-complete": (disjoint, PROFILES, DATE),
        "exceeds-with-missing": (document(((9, None), None, 5)), PROFILES, DATE),
        "partial-cannot-clear": (document((3, 4, 2), coverage="partial"), PROFILES, DATE),
        "missing-rate": (unknown_price, PROFILES, DATE),
        "missing-fee": (document((9, 3, 2)), missing_fee, DATE),
        "unknown-vs-zero": (document((None, 0, 0), 10), PROFILES, DATE),
        "stale": (disjoint, PROFILES, "2027-12-03"),
        "bad-unit": (bad_unit, PROFILES, DATE),
        "bad-coverage": (bad_coverage, PROFILES, DATE),
        "third-of-a-dollar": (one_third, thirds, DATE),
    }


def charge(a, b, logs):
    beyond = max(0, a - 3)
    a_cost = 2 * min(3, beyond) + 4 * max(0, beyond - 3)
    b_cost = 2 * ((b + 1) // 2)
    eligible = a_cost + b_cost
    return 10 + max(0, eligible - 5) + max(0, logs - 2)


def expected_status(low, high, budget):
    return "above" if low > budget else "within" if high is not None and high <= budget else "uncertain"


def show(value):
    if value is None:
        return None
    displayed = format(Decimal(value), "f")
    return displayed.rstrip("0").rstrip(".") if "." in displayed else displayed


def result(pricer, data, tariffs, as_of):
    if pricer is None:
        return None
    from engine import usage_quotes

    calls = []
    original = usage_quotes.quote

    def observed_quote(*args, **kwargs):
        calls.append(None)
        return original(*args, **kwargs)

    try:
        with patch.object(usage_quotes, "quote", observed_quote):
            report = pricer(data, tariffs, as_of)
    except ValueError:
        return "invalid"
    return [show(report["charges"]["low"]), show(report["charges"]["high"]), report["budget"]["status"],
            report["pricing_stale"], len(calls)]


def generated(trials, pricer):
    rng = Random(467414)
    targets = []
    matched = confirmed_above = confirmed_within = 0
    for _ in range(trials):
        lower = [rng.randrange(12) for _ in METERS]
        upper = [value + rng.randrange(6) for value in lower]
        budget = rng.randrange(8, 49)
        feasible = [charge(a, b, log) for a in range(lower[0], upper[0] + 1)
                    for b in range(lower[1], upper[1] + 1) for log in range(lower[2], upper[2] + 1)]
        expected = min(feasible), max(feasible), expected_status(min(feasible), max(feasible), budget)
        targets.append(expected)
        confirmed_above += expected[2] == "above"
        confirmed_within += expected[2] == "within"
        if pricer:
            p = result(pricer, document(list(zip(lower, upper)), budget), PROFILES, DATE)
            matched += p == [show(expected[0]), show(expected[1]), expected[2], False, 1]
    return dict(cases=trials, matched=matched, above=confirmed_above, within=confirmed_within,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from engine.usage_quotes import quote_usage_bounds
    except ModuleNotFoundError as error:
        if error.name != "engine.usage_quotes":
            raise
        quote_usage_bounds = None
    rows = {name: result(quote_usage_bounds, *case) for name, case in cases().items()}
    rows["seeded"] = generated(contract["trials"], quote_usage_bounds)
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        if rows[name] != expected or baseline[name] is not None:
            return False
    new, old = rows["seeded"], baseline["seeded"]
    return (new["cases"] == new["matched"] == old["cases"] == contract["trials"]
            and all(new[key] == old[key] for key in ("above", "within", "targets"))
            and new["above"] >= contract["minimum_above"]
            and new["within"] >= contract["minimum_within"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
