"""Verify reporting-gap budget comparisons against exact synthetic tariffs."""

from fractions import Fraction
import hashlib
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_unreported_headroom import AS_OF, METER, fixture as usage_fixture
from engine import measurement
from engine.data import as_json

SUITE = "priced-reporting-gap-headroom"
PROTOCOL = "rsi/priced-headroom-protocol-v1.json"
HARNESS = "benchmarks/rsi_priced_headroom.py"
INPUTS = ("benchmarks/rsi_unreported_headroom.py",)


def fixture(name):
    doc, _ = usage_fixture("zero" if name in {"quiet", "zero-price"} else "rising")
    doc.update(currency="USD", coverage="complete", accounts={"site": "fixture"},
               billable_meters={METER: "count"}, budget=10, headroom_cost=True)
    prices = {"fixture": dict(currency="USD", retrieved=AS_OF, sources=["synthetic tariff"], fixed=5,
                              meters={"requests": dict(unit="count", included=550, tiers=[
                                  dict(up_to=50, price=".04"), dict(up_to=None, price=".08")])})}
    if name == "cycle-end":
        doc["headroom_at"] = doc["end"]
    elif name == "cutoff":
        doc["headroom_at"] = doc["points"][-1]["through"]
    elif name == "credit":
        prices["fixture"]["credit"] = 1
        prices["fixture"]["meters"]["requests"]["credit_eligible"] = True
    elif name == "no-budget":
        del doc["budget"]
    elif name == "stale":
        prices["fixture"]["retrieved"] = "2025-01-01"
    elif name == "partial":
        doc["coverage"] = "partial"
    elif name == "missing":
        doc["billable_meters"]["site/other"] = "count"
    elif name == "no-pricing":
        prices = None
    elif name == "tier-unavailable":
        prices["fixture"]["meters"]["requests"]["tiers"].pop()
    elif name == "zero-price":
        prices["fixture"]["fixed"] = 0
    elif name == "legacy":
        doc["headroom_cost"] = False
    elif name == "missing-date":
        del doc["headroom_at"]
    elif name == "bad-flag":
        doc["headroom_cost"] = "true"
    return doc, prices


def observe(price):
    rows = [price["at_reported_usage"], *(price["cases"][case] for case in ("low", "expected", "high"))]
    values = [[None if row[field] is None else str(Fraction(row[field])) for row in rows]
              for field in ("total", "remaining", "excess")]
    return [*values, [row["blockers"][0] if row["blockers"] else None for row in rows]]


def evaluate(name, expected):
    doc, prices = fixture(name)
    base = {key: value for key, value in doc.items() if key != "headroom_cost"}
    digest, target, error, correct = None, None, None, False
    with patch.object(measurement, "quote", wraps=measurement.quote) as calls:
        prior = measurement.forecast(base, prices, AS_OF)
        base_count = calls.call_count
        digest = hashlib.sha256(as_json(prior).encode()).hexdigest()
        calls.reset_mock()
        try:
            result = measurement.forecast(doc, prices, AS_OF)
        except ValueError as problem:
            error = str(problem)
        else:
            budget = result.get("headroom", {}).pop("cost", None)
            if budget is not None:
                target = observe(budget)
                correct = (target == expected and budget["currency"] == "USD" and budget["limit"] == doc.get("budget")
                           and budget["kind"] == "projected")
            else:
                correct = name == "legacy"
            correct &= result == prior
        counts = [base_count, calls.call_count]
    return dict(raw=digest, correct=correct, observed=target, error=error, quotes=counts)


def measure(contract):
    return {name: evaluate(name, contract["targets"].get(name)) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"] and row["quotes"][0] == baseline[key]["quotes"][0] and (
        row["error"] == contract["errors"][key] and row["quotes"][1] == 0 if key in contract["errors"] else
        row["correct"] is True and row["observed"] == contract["targets"].get(key)
        and row["quotes"][1] - row["quotes"][0] == contract["extra_quotes"][key]) for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
