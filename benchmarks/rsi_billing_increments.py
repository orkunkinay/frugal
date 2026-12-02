"""Verify discrete billable units without changing legacy usage or tiers."""

from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.cost import meter_charge, quote
from engine.data import as_json

SUITE = "rounded-monthly-billable-quantities"
PROTOCOL = "rsi/billing-increments-protocol-v1.json"
HARNESS = "benchmarks/rsi_billing_increments.py"


def tier(price=2, per=1, cap=None):
    return dict(up_to=cap, price=price, per=per)


def rate(*, included=10, increment=None, tiers=None, credit=False):
    result = dict(unit="count", included=included, tiers=tiers if tiers is not None else [tier()])
    if increment is not None:
        result["billing_increment"] = increment
    if credit:
        result["credit_eligible"] = True
    return result


EXAMPLES = {
    "legacy": (rate(), "12.1", 0),
    "unused": (rate(increment=1), "9.999", 0),
    "exact-allowance": (rate(increment=1), 10, 0),
    "fraction-over": (rate(increment=1), "10.1", 0),
    "whole-block": (rate(increment=1), 11, 0),
    "operations": (rate(included=1000000, increment=1000000, tiers=[tier("4.5", 1000000)]), 1000001, 0),
    "marginal": (rate(included=0, increment=3, tiers=[tier(1, cap=5), tier()]), "4.1", 0),
    "rounded-beyond-cap": (rate(included=0, increment=3, tiers=[tier(1, cap=5)]), "4.1", 0),
    "unavailable": (rate(increment=1), None, 0),
    "precise-excess": (rate(included=10**29, increment=1), str(10**29) + "." + "0" * 29 + "1", 0),
    "precise-increment": (rate(included=0, increment=".007"), ".021" + "0" * 26 + "1", 0),
    "precise-exact": (rate(included=0, increment=".007"), ".021", 0),
    "credit": (rate(increment=1, credit=True), "10.001", 1),
    "zero-increment": (rate(increment=0), "11", 0),
    "capped-free-only": (dict(unit="count", included=10, billing_increment=1), 11, 0),
}


def rendered(value):
    if value is None or isinstance(value, str):
        return value
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def quotation(pricing, value, credit):
    profile = dict(currency="USD", fixed=0, credit=credit, retrieved="2026-12-02",
                   sources=["https://example.invalid/fixture-pricing"], meters={"operations": pricing})
    return quote({"fixture": profile}, {"store": "fixture"}, {"store/operations": dict(unit="count", value=value)},
                 "USD", "2026-12-02")


def measure_case(pricing, value, credit):
    ordinary = quotation({key: item for key, item in pricing.items() if key != "billing_increment"}, value, credit)
    digest = sha256(as_json(ordinary).encode()).hexdigest()
    try:
        result = quotation(pricing, value, credit)
        direct = meter_charge(pricing, Decimal(value)) if value is not None else None
    except ValueError as error:
        return dict(error=str(error), legacy=digest)
    details = result["accounts"]["store"]
    line = details["meters"]["operations"]
    fields = tuple(rendered(line[name]) for name in ("cost", "allowance_remaining", "beyond_included"))
    return dict(error=None, legacy=digest, line=[*fields, rendered(line.get("billable_quantity", "absent")),
                                               rendered(result["modeled_total"]), rendered(details["credit_applied"])],
                direct=direct is None or tuple(map(rendered, direct)) == fields)


def measure(contract):
    result = {name: measure_case(*EXAMPLES[name]) for name in contract["scenarios"] if name != "seeded"}
    rng = Random(4918)
    tested = correct = 0
    for _ in range(contract["trials"]):
        usage, allowance, step = (Decimal(rng.randrange(1000)).scaleb(-2),
                                  Decimal(rng.randrange(1000)).scaleb(-2),
                                  Decimal(rng.randrange(1, 300)).scaleb(-2))
        row = measure_case(rate(included=allowance, increment=step), usage, 0)
        if "line" not in row or row["line"][3] == "absent":
            continue
        tested += 1
        actual = max(Fraction(), Fraction(usage) - Fraction(allowance))
        billed = ceil(actual / Fraction(step)) * Fraction(step)
        _, _, raw, report_units, total, _ = row["line"]
        correct += (Fraction(raw) == actual and Fraction(report_units) == billed and Fraction(total) == 2 * billed)
    result["seeded"] = dict(tested=tested, correct=correct, trials=contract["trials"])
    return result


def compare(rows, baseline, contract):
    seeded = rows["seeded"]
    return (baseline["seeded"]["tested"] == 0 and seeded["tested"] == seeded["correct"] == seeded["trials"] == contract["trials"]
            and all(row["error"] == contract["errors"].get(name) and row["legacy"] == baseline[name]["legacy"]
                    and (name in contract["errors"] or (row["line"] == contract["targets"][name] and row["direct"]))
                    for name, row in rows.items() if name != "seeded"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
