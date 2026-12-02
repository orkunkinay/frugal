"""Compare endpoint estimates with marginal prices across uncertain meter usage."""

from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.cost import meter_charge
from engine.data import as_json

SUITE = "continuous-marginal-meter-bounds"
PROTOCOL = "rsi/marginal-meter-protocol-v1.json"
HARNESS = "benchmarks/rsi_marginal_meter_price.py"
AS_OF = "2026-12-02"


def schedule(prices, boundaries):
    return {"unit": "units", "tiers": [dict(up_to=limit, price=price)
                                       for limit, price in zip(boundaries, prices, strict=True)]}


def fixture(name):
    rate = schedule([1, 5, 1], [10, 20, None])
    low, high, quantity, credit, retrieved = 0, 25, 3, 0, AS_OF
    unit = "units"
    if name == "trough":
        rate = schedule([5, 1, 5], [10, 20, None])
    elif name == "exact":
        low = high = 9
    elif name in {"allowance", "allowance-only", "above-allowance"}:
        rate = {"unit": unit, "included": 10}
        high = 7 if name == "allowance-only" else 12
        if name == "allowance":
            rate.update(schedule([2], [None]))
            quantity = 2
    elif name == "unbounded":
        high = None
    elif name == "unpriced":
        rate = schedule([1], [18])
    elif name in {"round-start", "round-inside", "round-unknown"}:
        rate = dict(unit=unit, included=10, billing_increment=100, tiers=[dict(up_to=None, price=2, per=100)])
        low, high, quantity = ((10, 10, 1) if name == "round-start" else
                              (11, 11, 1) if name == "round-inside" else (10, 50, 1))
    elif name == "stale":
        retrieved = "2026-01-01"
    elif name == "credit":
        rate.update(credit_eligible=True)
        credit = 2
    elif name == "rational":
        rate = dict(unit=unit, tiers=[dict(up_to=None, price=1, per=7)])
        low, high, quantity = 0, 0, 1
    elif name == "wrong-unit":
        unit = "different"
    elif name == "reversed":
        low, high = 5, 1
    elif name == "none":
        rate = None
    elif name == "zero":
        rate, quantity = None, 0
    profile = dict(currency="USD", sources=["synthetic rates"], retrieved=retrieved,
                   fixed=None, credit=credit, meters={} if rate is None else {"reads": rate})
    request = dict(version=1, profile="fixture", meter="reads", unit=unit,
                   current=dict(low=low, high=high), quantity=quantity)
    return request, {"fixture": profile}, rate


def endpoint_rate(rate, current, additional):
    if rate is None or current is None:
        return None
    start, end = Decimal(current), Decimal(current) + Decimal(additional)
    first, second = (meter_charge(rate, amount)[0] for amount in (start, end))
    return None if first is None or second is None else str(second - first)


def sample(name, candidate):
    request, profiles, rate = fixture(name)
    current, quantity = request["current"], request["quantity"]
    endpoints = [endpoint_rate(rate, current[side], quantity) for side in ("low", "high")]
    if candidate is None:
        return dict(endpoint=endpoints, candidate=None)
    try:
        result = candidate(request, profiles, AS_OF)
        values = [result["status"]]
        values.extend(None if value is None else format(value, "f")
                      for basis in ("gross", "net") for value in (result[basis]["low"], result[basis]["high"]))
        return dict(endpoint=endpoints, candidate=values, reason=result["reason"])
    except ValueError as error:
        return dict(endpoint=endpoints, candidate=None, reason=str(error))


def oracle_cost(current, allowance, boundaries, prices):
    total, previous = Fraction(0), allowance
    for boundary, price in zip(boundaries, prices, strict=True):
        end = current if boundary is None else min(current, allowance + boundary)
        total += max(0, end - previous) * price
        previous = end
    return total


def generated(trials, candidate):
    random = Random(4224)
    matched, endpoint_misses, extremes = 0, 0, []
    for _ in range(trials):
        allowance = random.randrange(8)
        boundaries = [*sorted(random.sample(range(1, 25), 4)), None]
        prices = [random.randrange(10) for _ in boundaries]
        low, high = sorted(random.sample(range(31), 2))
        quantity = random.randrange(1, 9)
        candidates = (Fraction(step, 2) for step in range(2 * low, 2 * high + 1))
        expected = [oracle_cost(start + quantity, allowance, boundaries, prices)
                    - oracle_cost(start, allowance, boundaries, prices) for start in candidates]
        target = [min(expected), max(expected)]
        endpoints = [min(expected[0], expected[-1]), max(expected[0], expected[-1])]
        endpoint_misses += endpoints != target
        extremes.append(list(map(str, target)))
        if candidate:
            rate = dict(schedule(prices, boundaries), included=allowance)
            profile = dict(currency="USD", sources=["synthetic rate"], retrieved=AS_OF, meters={"reads": rate})
            request = dict(version=1, profile="fixture", meter="reads", unit="units",
                           current=dict(low=low, high=high), quantity=quantity)
            outcome = candidate(request, {"fixture": profile}, AS_OF)
            matched += [Fraction(outcome["gross"][side]) for side in ("low", "high")] == target
    return dict(cases=trials, extremes=sha256(as_json(extremes).encode()).hexdigest(),
                endpoint_misses=endpoint_misses, matched=matched if candidate else None)


def measure(contract):
    try:
        from engine.marginal import marginal_quote
    except ModuleNotFoundError as error:
        if error.name != "engine.marginal":
            raise
        marginal_quote = None
    rows = {name: sample(name, marginal_quote) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = generated(contract["trials"], marginal_quote)
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        row, old = rows[name], baseline[name]
        if (old["candidate"] is not None or row["endpoint"] != old["endpoint"]
                or [row["candidate"], row["reason"]] != expected):
            return False
    row, old = rows["seeded"], baseline["seeded"]
    return (row["cases"] == row["matched"] == contract["trials"] and row["extremes"] == old["extremes"]
            and row["endpoint_misses"] == old["endpoint_misses"] >= contract["minimum_endpoint_misses"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
