"""Bound a changed meter with an unknown common billing position."""

from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_shared_unknown_delta import AS_OF, background, profile, workload
from engine.comparison import compare_workloads
from engine.data import as_json

SUITE = "unknown-shared-meter-position"
PROTOCOL = "rsi/unknown-meter-position-protocol-v1.json"
HARNESS = "benchmarks/rsi_unknown_meter_position.py"
INPUTS = ("benchmarks/rsi_shared_unknown_delta.py",)


def rates(allowance, prices, block=None):
    rate = dict(unit="count", included=allowance, credit_eligible=False,
                tiers=[dict(up_to=limit, price=price) for limit, price in zip((4, 9, None), prices, strict=True)])
    if block is not None:
        rate["billing_increment"] = block
    return rate


def report(before, after, plans, shared, date=AS_OF):
    row = compare_workloads(before, after, {"plan": plans}, "demand", date, shared_usage=shared,
                            conditional_delta=True)["scenarios"]["expected"]
    limit = row["conditional_delta"]
    bounds = None if limit is None else [str(Decimal(limit[key]).normalize()) for key in ("low", "high")]
    return dict(bounds=None if bounds is None else [*bounds, limit["direction"]],
                totals=[None if row[side]["total"] is None else str(row[side]["total"])
                        for side in ("baseline", "candidate")],
                delta=None if row["delta"] is None else str(row["delta"]))


def fixture(name):
    before, after = workload(0, 0, 0), workload(0, 0, 1)
    plans, shared, date = profile(), background(None), AS_OF
    plans["meters"]["shared"] = dict(unit="count", included=1, billing_increment=10,
                                     tiers=[dict(up_to=None, price=4, per=10)])
    if name == "savings-overhang":
        before = workload(0, 5, 0)
    elif name == "tie-or-savings":
        before = workload(0, 4, 0)
    elif name == "always-increase":
        after = workload(0, 0, 10)
    elif name == "reduce-weight":
        before, after = after, before
    elif name == "same-local":
        before = workload(0, 2, 1)
    elif name == "already-paid":
        shared["usage"]["main/shared"]["value"] = 2
    elif name == "unsupported-finite-rate":
        plans["meters"]["shared"]["tiers"][0]["up_to"] = 1000
    elif name == "unsupported-credit":
        plans["credit"] = 5
        plans["meters"]["shared"]["credit_eligible"] = True
    elif name == "ineligible-with-credit":
        plans["credit"] = 5
        before, after = workload(7, 0, 0), workload(4, 0, 1)
    elif name == "unpriced-unknown":
        del plans["meters"]["shared"]
    elif name == "unmatched-local":
        after["terms"][2]["expression"] = "unobserved"
        after["variables"] = {"unobserved": dict(value=None, source="synthetic", evidence="inferred")}
    elif name == "no-common-position":
        shared = None
        after["terms"][2]["expression"] = "unobserved"
        after["variables"] = {"unobserved": dict(value=None, source="synthetic", evidence="inferred")}
    elif name == "two-meters":
        plans["meters"]["second"] = dict(plans["meters"]["shared"])
        shared["usage"]["main/second"] = dict(unit="count", value=None)
        for doc, amount in ((before, 1), (after, 0)):
            doc["terms"].append(dict(doc["terms"][2], meter="main/second", expression=str(amount)))
    elif name == "stale":
        date = "2027-12-02"
    return before, after, plans, shared, date


def enumerated(a, b, allowance, prices, block):
    def cost(value):
        excess = max(0, value - allowance)
        if block is not None:
            excess = block * ceil(excess / block)
        return (min(excess, 4) * prices[0] +
                min(max(0, excess - 4), 5) * prices[1] + max(0, excess - 9) * prices[2])

    # Every boundary and interior interval is represented on this half-unit
    # grid. The tail contains repeated whole patterns beyond finite tier edges.
    values = [cost(Fraction(n, 2) + b) - cost(Fraction(n, 2) + a) for n in range(101)]
    return min(values), max(values)


def generated(trials):
    rng = Random(79032)
    matched = determinate = unknown = 0
    targets = []
    for _ in range(trials):
        a, b = rng.sample(range(15), 2)
        offset = rng.randint(-8, 8)
        allowance = rng.randrange(7)
        prices = [rng.randrange(6) for _ in range(3)]
        block = rng.choice((None, 1, 2, 3, 5))
        plans = profile()
        plans["meters"]["shared"] = rates(allowance, prices, block)
        result = report(workload(0, max(0, -offset), a), workload(0, max(0, offset), b),
                        plans, background(None))
        low, high = (limit + offset for limit in enumerated(a, b, allowance, prices, block))
        direction = "lower" if high < 0 else "higher" if low > 0 else "same" if not low and not high else "undecided"
        targets.append([str(low), str(high), direction])
        bounds = result["bounds"]
        unknown += result["totals"] == [None, None] and result["delta"] is None
        if bounds is not None and (Fraction(bounds[0]), Fraction(bounds[1]), bounds[2]) == (low, high, direction):
            matched += 1
            determinate += direction != "undecided"
    return dict(cases=trials, matched=matched, determinate=determinate, unknown=unknown,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    rows = {name: report(*fixture(name)) for name in contract["expected"]}
    rows["generated"] = generated(contract["trials"])
    return rows


def compare(rows, baseline, contract):
    for name, target in contract["expected"].items():
        row, previous = rows[name], baseline[name]
        expected = None if target is None else [Decimal(target[0]), Decimal(target[1]), target[2]]
        bounds = row["bounds"]
        actual = None if bounds is None else [Decimal(bounds[0]), Decimal(bounds[1]), bounds[2]]
        before = previous["bounds"]
        preserved = (before is None if name in contract["new_bounds"] else before == bounds)
        if (actual != expected or not preserved or row["totals"] != previous["totals"]
                or row["delta"] != previous["delta"]):
            return False
    row, previous = rows["generated"], baseline["generated"]
    return (row["cases"] == row["unknown"] == row["matched"] == previous["unknown"] == contract["trials"]
            and row["targets"] == previous["targets"] and previous["matched"] == 0
            and contract["minimum_determinate"] <= row["determinate"] <= row["cases"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
