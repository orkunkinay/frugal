"""Compare incremental charges when other meters share the same monthly credit."""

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
from benchmarks.rsi_marginal_meter_price import AS_OF, oracle_cost, schedule
from engine.data import as_json
from engine.marginal import marginal_quote

SUITE = "position-aware-marginal-credit-bounds"
PROTOCOL = "rsi/marginal-credit-protocol-v1.json"
HARNESS = "benchmarks/rsi_marginal_credit_bounds.py"
INPUTS = ("benchmarks/rsi_marginal_meter_price.py",)


def request(rate, low, high, quantity, credit):
    document = dict(version=1, profile="eligible-plan", meter="reads", unit="units",
                    current=dict(low=low, high=high), quantity=quantity)
    profile = dict(currency="USD", credit=credit, retrieved=AS_OF, sources=["fixture"],
                   meters={"reads": rate})
    return document, {"eligible-plan": profile}


def setup(name):
    rate = dict(schedule([2], [None]), credit_eligible=name != "ineligible")
    document, profiles = request(rate, 4, 4, 2, 10)
    if name == "after-credit":
        document["current"] = dict(low=10, high=10)
        document["quantity"] = 1
    elif name == "other-exact":
        document["other_eligible_gross"] = dict(low=0, high=0)
    elif name == "other-range":
        document["other_eligible_gross"] = dict(low=0, high=3)
    elif name == "other-funds-used":
        document["current"] = dict(low=0, high=0)
        document["other_eligible_gross"] = dict(low=10, high=None)
    elif name == "covered":
        document["current"] = dict(low=1, high=2)
        document["quantity"] = 1
        document["other_eligible_gross"] = dict(low=0, high=1)
    elif name == "ineligible":
        document["other_eligible_gross"] = dict(low=0, high=1)
    elif name == "reverse":
        document["other_eligible_gross"] = dict(low=7, high=2)
    elif name == "bad-keys":
        document["other_eligible_gross"] = dict(low=7)
    elif name == "spike":
        rate.update(schedule([1, 3, 1], [4, 8, None]))
        document, profiles = request(rate, 0, 10, 2, 12)
        document["other_eligible_gross"] = dict(low=0, high=0)
    elif name == "rounded":
        rate["billing_increment"] = 10
        document, profiles = request(rate, 0, 1, 1, 12)
        document["other_eligible_gross"] = dict(low=0, high=0)
    return document, profiles


def values(report, field):
    return [None if value is None else format(value, "f")
            for value in (report[field]["low"], report[field]["high"])]


def sample(name):
    document, profiles = setup(name)
    try:
        result = marginal_quote(document, profiles, AS_OF)
    except ValueError as error:
        return dict(gross=None, net=None, error=str(error))
    return dict(gross=values(result, "gross"), net=values(result, "net"), error=None)


def amount(value):
    return Decimal(value) / Decimal(4)


def generated(trials):
    rng = Random(12713)
    net_matches, gross_matches, tightens, targets = 0, 0, 0, []
    for trial in range(trials):
        allowance, quantity, credit = [amount(rng.randrange(1, limit)) for limit in (13, 17, 50)]
        boundaries = [*map(amount, sorted(rng.sample(range(1, 45), 3))), None]
        prices = [rng.choice((0, 1, 2, 4)) for _ in boundaries]
        start, stop = sorted(rng.sample(range(52), 2))
        left, right = sorted(rng.sample(range(29), 2))
        rate = dict(schedule(prices, boundaries), included=allowance, credit_eligible=True)
        block = amount(rng.randrange(1, 12)) if trial % 2 else None
        if block is not None:
            rate["billing_increment"] = block
        document, profiles = request(rate, amount(start), amount(stop), quantity, credit)
        document["other_eligible_gross"] = dict(low=amount(left), high=amount(right))
        report = marginal_quote(document, profiles, AS_OF)
        allowance, addition, credit = map(Fraction, (allowance, quantity, credit))
        other = (Fraction(left, 4), Fraction(right, 4))
        boundaries = [None if value is None else Fraction(value) for value in boundaries]
        increment = Fraction(block) if block is not None else None

        def cost(usage):
            if increment is not None:
                usage = allowance + increment * ceil(max(0, usage - allowance) / increment)
            return oracle_cost(usage, allowance, boundaries, prices)

        def after_credit(gross, outside):
            return max(0, gross + outside - credit)

        gross_differences, net_differences = [], []
        # These rates place all linear crossings on the 1/16 grid.
        # Rounded changes occur on the quarter grid, so this also samples the open intervals.
        for n in range(4 * start, 4 * stop + 1):
            usage = Fraction(n, 16)
            before, after = cost(usage), cost(usage + addition)
            gross_differences.append(after - before)
            net_differences.extend(after_credit(after, outside) - after_credit(before, outside) for outside in other)
        gross = [min(gross_differences), max(gross_differences)]
        net = [min(net_differences), max(net_differences)]
        targets.append([str(value) for value in (*gross, *net)])
        gross_matches += [Fraction(value) for value in values(report, "gross")] == gross
        net_matches += [Fraction(value) for value in values(report, "net")] == net
        tightens += net != [max(0, gross[0] - credit), gross[1]]
    return dict(cases=trials, gross_matches=gross_matches, net_matches=net_matches, tightens=tightens,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    rows = {name: sample(name) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = generated(contract["trials"])
    return rows


def compare(rows, baseline, contract):
    if not all([rows[name]["net"], rows[name]["error"]] == expected
               and (rows[name]["error"] is not None or rows[name]["gross"] == baseline[name]["gross"])
               for name, expected in contract["expected"].items()):
        return False
    row, old = rows["seeded"], baseline["seeded"]
    return (row["cases"] == row["gross_matches"] == row["net_matches"] == contract["trials"]
            and row["targets"] == old["targets"] and old["gross_matches"] == row["gross_matches"]
            and old["net_matches"] < row["net_matches"] and row["tightens"] >= contract["minimum_tighter"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
