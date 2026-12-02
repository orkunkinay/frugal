"""Check drain consolidation against total cost at matched destinations."""

from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import read_git, run
from engine.cost import prices
from engine.data import as_json, decode_json

SUITE = "supabase-drain-fanout-total-cost"
PROTOCOL = "rsi/supabase-drain-fanout-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_drain_fanout.py"
PRICE = "0a6882a:pricing/catalog.json"
AS_OF = "2026-12-02"


def fixture(name):
    document = dict(hours=730, events=600000, one_copy_gb=2, relay_fee=40,
                    extra_egress=250, as_of=AS_OF)
    if name == "expensive":
        document["relay_fee"] = 70
    elif name == "break-even":
        document["relay_fee"] = "60.026"
    elif name == "within-egress-inclusion":
        document["extra_egress"] = 0
    elif name == "unknown-egress-position":
        document["extra_egress"] = None
    elif name == "unknown-relay":
        document["relay_fee"] = None
    elif name == "one-hour":
        document.update(hours=1, events=100, one_copy_gb=0, relay_fee=1)
    elif name == "stale":
        document["as_of"] = "2027-12-02"
    elif name == "changed-destinations":
        document["alternate_deliveries"] = 599999
    return document


def show(value):
    if isinstance(value, Fraction):
        value = Decimal(value.numerator) / Decimal(value.denominator)
    return None if value is None else format(Decimal(value).normalize(), "f")


def sample(name, compare, tariffs):
    document = fixture(name)
    result = None
    if compare is not None:
        try:
            row = compare(document, tariffs)["scenarios"]["expected"]
        except ValueError as error:
            result = str(error)
        else:
            bounds = row["conditional_delta"]
            result = [show(row["baseline"]["total"]), show(row["candidate"]["total"]),
                      show(row["delta"]), row["direction"],
                      None if bounds is None else [show(bounds["low"]), show(bounds["high"]), bounds["direction"]]]
    return dict(drain_only=show(-drain_cost(document)), combined=result)


def drain_cost(document):
    return ceil(Fraction(document["hours"])) * Fraction(".0822") + (
        ceil(Fraction(document["events"], 1000000)) * Fraction(".20"))


def oracle(document):
    cost = drain_cost(document)
    single = document["one_copy_gb"]
    other = document["extra_egress"]
    def egress(value):
        return max(0, value - 250) * Fraction(".09")

    left = 25 + 2 * cost + egress(other + 2 * single)
    right = 25 + cost + egress(other + single) + Fraction(document["relay_fee"]) + 2 * single * Fraction(".09")
    return left, right


def generated(trials, compare, tariffs):
    rng = Random(341556)
    exact = lost = 0
    targets = []
    for _ in range(trials):
        document = fixture("cheap")
        document.update(hours=rng.randrange(1, 730), events=rng.randrange(1, 2700000),
                        one_copy_gb=rng.randrange(18), relay_fee=rng.randrange(75),
                        extra_egress=rng.randrange(225, 275))
        left, right = oracle(document)
        targets.append([str(left), str(right)])
        lost += right >= left
        if compare is not None:
            quote = compare(document, tariffs)["scenarios"]["expected"]
            exact += (Fraction(quote["baseline"]["total"]) == left
                      and Fraction(quote["candidate"]["total"]) == right
                      and Fraction(quote["delta"]) == right - left)
    return dict(cases=trials, matched=exact, reversals=lost,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.drain_fanout_counterfactual import compare_fanout
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.drain_fanout_counterfactual":
            raise
        compare_fanout = None
    tariffs = prices(decode_json(read_git(ROOT, "show", PRICE)))
    rows = {name: sample(name, compare_fanout, tariffs) for name in contract["expected"]}
    rows["seeded"] = generated(contract["trials"], compare_fanout, tariffs)
    return rows


def compare(rows, baseline, contract):
    row, old = rows["seeded"], baseline["seeded"]
    return (all(rows[name]["combined"] == expected and baseline[name]["combined"] is None
                and rows[name]["drain_only"] == baseline[name]["drain_only"]
                for name, expected in contract["expected"].items())
            and row["cases"] == row["matched"] == contract["trials"] and row["targets"] == old["targets"]
            and row["reversals"] == old["reversals"] >= contract["minimum_reversals"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
