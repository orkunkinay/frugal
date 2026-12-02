"""Test reviewed usage ranges against tariff edges and incomplete prices."""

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
from benchmarks.rsi_unknown_meter_position import fixture, rates
from engine.comparison import compare_workloads
from engine.data import as_json

SUITE = "reviewed-shared-meter-ranges"
PROTOCOL = "rsi/reviewed-meter-ranges-protocol-v1.json"
HARNESS = "benchmarks/rsi_reviewed_meter_ranges.py"
INPUTS = ("benchmarks/rsi_shared_unknown_delta.py", "benchmarks/rsi_unknown_meter_position.py")
KEY = "main/shared"


def with_range(context, low, high, key=KEY):
    context["usage_bounds"] = {key: dict(low=low, high=high)}
    return context


def reviewed_fixture(name):
    case = "unsupported-finite-rate" if name.startswith("finite-") else "increase"
    before, after, plans, context, date = fixture(case)
    low, high = 3, 7
    if name == "known-crossing":
        low, high = 11, 11
    elif name == "through-crossing":
        low, high = 10, 11
    elif name == "closed-exact":
        low = high = 10
    elif name == "closed-just-above":
        low = high = "10.000000000000000000000000000001"
        before = workload(0, 0, 1)
        after = workload(0, 0, 2)
    elif name == "open-lower-floor":
        plans["meters"]["shared"] = dict(unit="count", included=5, tiers=[dict(up_to=None, price=2)])
        low, high = 10, None
    elif name == "finite-too-wide":
        low, high = 1, 1001
    elif name == "finite-maximum":
        low = high = 991
    elif name == "explicit-credit":
        plans["credit"] = 3
        plans["meters"]["shared"]["credit_eligible"] = True
    elif name == "stale":
        date = "2027-12-02"
    elif name == "partial":
        before["coverage"] = "partial"
    elif name == "reverse-range":
        low, high = 5, 4
    elif name == "negative":
        low = -1
    elif name == "missing-meter":
        return before, after, plans, with_range(context, low, high, "main/undeclared"), date
    elif name == "known-meter":
        context["usage"][KEY]["value"] = 7
    elif name == "bad-shape":
        return before, after, plans, dict(context, usage_bounds={KEY: {"low": 1}}), date
    return before, after, plans, with_range(context, low, high), date


def output(inputs, *, conditional=True):
    before, after, plan, context, date = inputs
    try:
        result = compare_workloads(before, after, {"plan": plan}, "demand", date, shared_usage=context,
                                   conditional_delta=conditional)
    except ValueError as error:
        return {"error": str(error)}
    row = result["scenarios"]["expected"]
    interval = row.get("conditional_delta")
    output_bounds = None if interval is None else [str(interval["low"]), str(interval["high"]), interval["direction"]]
    return dict(bounds=output_bounds,
                totals=[None if row[side]["total"] is None else str(row[side]["total"])
                        for side in ("baseline", "candidate")],
                delta=None if row["delta"] is None else str(row["delta"]),
                echoed="usage_bounds" in result["shared_usage"],
                conditional_key="conditional_delta" in row)


def verdict(low, high):
    return "lower" if high < 0 else "higher" if low > 0 else "same" if not low and not high else "undecided"


def exhaustive(a, b, low, high, allowance, prices, block):
    def cost(usage):
        excess = max(0, usage - allowance)
        if block is not None:
            excess = ceil(excess / block) * block
        return (prices[0] * min(excess, 4) + prices[1] * min(5, max(0, excess - 4))
                + prices[2] * max(0, excess - 9))

    points = (Fraction(n, 4) for n in range(low * 4, high * 4 + 1))
    candidates = [cost(point + b) - cost(point + a) for point in points]
    return min(candidates), max(candidates)


def generated(trials):
    rng = Random(698386)
    matched = narrowed = new_decision = controlled = 0
    targets = []
    for _ in range(trials):
        a, b = rng.sample(range(9), 2)
        low = rng.randrange(20)
        high = low + rng.randrange(9)
        allowance = rng.randrange(6)
        prices = [rng.randrange(1, 7) for _ in range(3)]
        block = rng.choice((None, 1, 2, 3, 5))
        plan = profile()
        plan["meters"]["shared"] = rates(allowance, prices, block)
        local = dict(before=workload(0, 0, a), after=workload(0, 0, b))
        case = local["before"], local["after"], plan, with_range(background(None), low, high), AS_OF
        default = output(case, conditional=False)
        result = output(case)
        unbounded = output((*case[:3], background(None), AS_OF))
        left, right = exhaustive(a, b, low, high, allowance, prices, block)
        direction = verdict(left, right)
        targets.append([str(left), str(right), direction])
        bounds = result["bounds"]
        old = [Fraction(value) for value in unbounded["bounds"][:2]]
        controlled += (result["totals"] == default["totals"] == [None, None] and result["delta"] is None
                       and not default["conditional_key"] and default["delta"] is None)
        if bounds is not None:
            current = (Fraction(bounds[0]), Fraction(bounds[1]), bounds[2])
            matched += current == (left, right, direction)
            narrowed += (current[:2] != tuple(old) and old[0] <= current[0] <= current[1] <= old[1])
            new_decision += direction != "undecided" and current[2] == direction and unbounded["bounds"][2] == "undecided"
    return dict(cases=trials, matched=matched, narrowed=narrowed, new_decision=new_decision, controlled=controlled,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    rows = {key: output(reviewed_fixture(key)) for key in contract["expected"]}
    rows["generated"] = generated(contract["trials"])
    return rows


def compare(rows, baseline, contract):
    for key, expected in contract["expected"].items():
        actual = rows[key]
        if "error" in expected:
            if actual != expected or "error" in baseline[key]:
                return False
            continue
        bound = actual["bounds"]
        parsed = None if bound is None else [Decimal(bound[0]), Decimal(bound[1]), bound[2]]
        want = expected["bounds"]
        target = None if want is None else [Decimal(want[0]), Decimal(want[1]), want[2]]
        if (parsed != target or actual["echoed"] is not True or baseline[key]["echoed"] is not False
                or actual["totals"] != baseline[key]["totals"] or actual["delta"] != baseline[key]["delta"]):
            return False
    row, before = rows["generated"], baseline["generated"]
    return (row["cases"] == row["matched"] == row["controlled"] == before["controlled"] == contract["trials"]
            and contract["minimum_narrowed"] <= row["narrowed"] <= row["cases"] and before["narrowed"] == 0
            and contract["minimum_new_decisions"] <= row["new_decision"] <= row["narrowed"]
            and row["targets"] == before["targets"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
