"""Validate marginal pricing across uncertain rounded billing blocks."""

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
from benchmarks.rsi_marginal_meter_price import AS_OF, fixture, oracle_cost
from engine.data import as_json
from engine.marginal import marginal_quote

SUITE = "rounded-marginal-meter-bounds"
PROTOCOL = "rsi/rounded-marginal-protocol-v1.json"
HARNESS = "benchmarks/rsi_rounded_marginal_price.py"
INPUTS = ("benchmarks/rsi_marginal_meter_price.py",)


def request(rate, low, high, quantity):
    profile = dict(currency="USD", sources=["synthetic pricing"], retrieved=AS_OF, meters={"reads": rate})
    document = dict(version=1, profile="fixture", meter="reads", unit="units",
                    current=dict(low=low, high=high), quantity=quantity)
    return document, {"fixture": profile}


def flat(low, high, quantity, *, allowance=0, block=10, price=2, ceiling=None):
    rate = dict(unit="units", included=allowance, billing_increment=block,
                tiers=[dict(up_to=ceiling, price=price, per=block)])
    return request(rate, low, high, quantity)


def scenario(name):
    if name.startswith("legacy-"):
        document, profiles, _ = fixture(name.removeprefix("legacy-"))
        return document, profiles
    if name == "block":
        return flat(10, 50, 1, allowance=10, block=100)
    if name == "monthly-operations":
        return flat(1000000, 1000001, 1, allowance=1000000, block=1000000, price="4.50")
    if name == "whole-block":
        return flat(6, 20, 8, allowance=5, block=4, price=3)
    if name == "both-sides":
        return flat(8, 12, 2, allowance=10)
    if name == "threshold":
        return flat(9, "9.01", 1)
    if name == "above-threshold":
        return flat("9.01", "9.02", 1)
    if name == "near-zero":
        return flat(0, ".01", ".1")
    if name == "free":
        return flat(3, 8, 2, allowance=10)
    if name == "finite":
        return flat(0, 20, 10, ceiling=30)
    if name == "past-finite":
        return flat(0, "20.01", 10, ceiling=30)
    if name == "finite-unbounded":
        return flat(0, None, 10, ceiling=30)
    if name == "wide":
        return flat(0, "1e30", "1e-30", block="1e-30", price=1)
    rate = dict(unit="units", billing_increment=10,
                tiers=[dict(up_to=12, price=1), dict(up_to=25, price=5), dict(up_to=None, price=1)])
    return request(rate, 0, None if name == "infinite" else 35,
                   "11.5" if name == "fractional-spike" else 10)


def sample(name):
    document, profiles = scenario(name)
    report = marginal_quote(document, profiles, AS_OF)
    gross = [None if value is None else format(value, "f") for value in
             (report["gross"]["low"], report["gross"]["high"])]
    return dict(gross=gross, reason=report["reason"], digest=sha256(as_json(report).encode()).hexdigest())


def quarter(value):
    return Decimal(value) / Decimal(4)


def generated(trials):
    random = Random(4634)
    targets, matched, unavailable = [], 0, 0
    for trial in range(trials):
        allowance, block, addition = (quarter(value) for value in
                                      (random.randrange(21), random.randrange(1, 17), random.randrange(1, 27)))
        cuts = sorted(random.sample(range(1, 85), 3))
        boundaries = [quarter(value) for value in cuts] + [None]
        prices = [random.randrange(10) for _ in boundaries]
        low, high = sorted(random.sample(range(145), 2))
        if trial % 9 == 0:
            high = low + 1
        rate = dict(unit="units", included=allowance, billing_increment=block,
                    tiers=[dict(up_to=limit, price=price) for limit, price in zip(boundaries, prices, strict=True)])
        document, profiles = request(rate, quarter(low), quarter(high), addition)
        a, b, d = map(Fraction, (allowance, block, addition))
        limits = [None if value is None else Fraction(value) for value in boundaries]

        def charged(usage):
            aligned = a + b * ceil(max(0, usage - a) / b)
            return oracle_cost(aligned, a, limits, prices)

        # Events lie on a quarter-unit grid. The eighth-unit grid also samples every open interval.
        differences = [charged(start + d) - charged(start)
                       for start in (Fraction(step, 8) for step in range(low * 2, high * 2 + 1))]
        target = (min(differences), max(differences))
        targets.append([str(value) for value in target])
        result = marginal_quote(document, profiles, AS_OF)
        lower, upper = (result["gross"][side] for side in ("low", "high"))
        if None in (lower, upper):
            unavailable += 1
        else:
            matched += (Fraction(lower), Fraction(upper)) == target
    return dict(cases=trials, matched=matched, unavailable=unavailable,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    rows = {name: sample(name) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = generated(contract["trials"])
    return rows


def compare(rows, baseline, contract):
    pair = all([rows[name]["gross"], rows[name]["reason"]] == expected
               for name, expected in contract["expected"].items())
    unchanged = all(rows[name] == baseline[name] for name in contract["unchanged"])
    row, old = rows["seeded"], baseline["seeded"]
    return (pair and unchanged and row["cases"] == row["matched"] == old["unavailable"] == contract["trials"]
            and row["targets"] == old["targets"] and row["unavailable"] == 0)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
