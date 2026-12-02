"""Check when an unknown shared charge still allows a bounded architecture delta."""

from decimal import Decimal
from hashlib import sha256
from inspect import signature
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.comparison import compare_workloads
from engine.data import as_json

SUITE = "conditional-shared-usage-delta"
PROTOCOL = "rsi/shared-unknown-delta-protocol-v1.json"
HARNESS = "benchmarks/rsi_shared_unknown_delta.py"
AS_OF = "2026-12-02"


def profile(credit=0, *, shared_eligible=True):
    meters = {key: dict(unit="count", credit_eligible=eligible, tiers=[dict(up_to=None, price=1)])
              for key, eligible in {"work": True, "independent": False, "shared": shared_eligible}.items()}
    return dict(currency="USD", fixed=2, credit=credit, retrieved=AS_OF, sources=["synthetic"], meters=meters)


def workload(work, independent=0, shared=0):
    terms = [dict(meter=f"main/{key}", unit="count", source="synthetic", expression=str(value))
             for key, value in {"work": work, "independent": independent, "shared": shared}.items()]
    return dict(version=1, workload="matched", scope="one-month", currency="USD", accounts={"main": "plan"},
                coverage="complete", terms=terms, metrics={"demand": dict(unit="count", expression="200")})


def background(value):
    return dict(version=1, scope="one-month", evidence="assumed", source="reviewed common context",
                usage={"main/shared": dict(unit="count", value=value)})


def fixture(name):
    before, after = workload(8, 1, 2), workload(2, 4, 2)
    plans, shared, date = {"plan": profile(10)}, background(None), AS_OF
    if name == "no-credit":
        plans["plan"]["credit"] = 0
    elif name == "credit-insensitive":
        before, after = workload(18, 1), workload(12, 4)
    elif name == "strict-savings":
        before, after = workload(8, 7), workload(2, 4)
    elif name == "tie":
        after = workload(8, 1, 2)
    elif name == "ineligible-common":
        plans["plan"]["meters"]["shared"]["credit_eligible"] = False
    elif name == "unpriced-common":
        del plans["plan"]["meters"]["shared"]
    elif name == "changed-shared-meter":
        after = workload(2, 4, 3)
    elif name == "unknown-local-meter":
        after["terms"][2]["expression"] = "unobserved"
        after["variables"] = {"unobserved": dict(value=None, source="synthetic", evidence="inferred")}
    elif name == "unshared-unpriced":
        del plans["plan"]["meters"]["work"]
    elif name == "different-plan":
        shared = None
        after["accounts"]["main"] = "other"
        plans["other"] = profile(10)
        del plans["other"]["fixed"]
    elif name == "unknown-fixed":
        shared = None
        del plans["plan"]["fixed"]
    elif name == "known-bill":
        shared["usage"]["main/shared"]["value"] = 15
    elif name == "partial":
        after["coverage"] = "partial"
    elif name == "stale":
        date = "2027-12-02"
    elif name == "cross-account":
        for doc, work, independent in ((before, 1, 2), (after, 4, 2)):
            doc["accounts"]["secondary"] = "other"
            doc["terms"].extend(dict(item, meter=item["meter"].replace("main/", "secondary/"))
                                for item in workload(work, independent)["terms"])
        plans["other"] = profile(6)
        shared["usage"]["secondary/shared"] = dict(unit="count", value=None)
    elif name == "fractional-charge":
        plans["plan"]["credit"] = 0
        plans["plan"]["meters"]["work"]["tiers"][0]["per"] = 3
        before, after = workload(2), workload(1)
    elif name == "demand-mismatch":
        after["metrics"]["demand"]["expression"] = "201"
    return before, after, plans, shared, date


def sample(inputs, enabled):
    before, after, plans, shared, date = inputs
    try:
        base = compare_workloads(before, after, plans, "demand", date, shared_usage=shared)["scenarios"]["expected"]
    except ValueError as error:
        return dict(ordinary=str(error), conditional=None, preserved=True)
    limits = None
    preserved = True
    if enabled:
        row = compare_workloads(before, after, plans, "demand", date, shared_usage=shared,
                                conditional_delta=True)["scenarios"]["expected"]
        limits = row.pop("conditional_delta")
        preserved = row == base
        if limits is not None:
            limits = [*map(str, (limits["low"].normalize(), limits["high"].normalize())), limits["direction"]]
            if inputs[2]["plan"]["meters"].get("work", {}).get("tiers", [{}])[0].get("per") == 3:
                row = compare_workloads(before, after, plans, "demand", date, shared_usage=shared,
                                        conditional_delta=True)["scenarios"]["expected"]["conditional_delta"]
                limits = [format(row["low"], "f"), format(row["high"], "f"), row["direction"]]
    ordinary = [None if value is None else format(value.normalize(), "f") for value in
                (base["baseline"]["total"], base["candidate"]["total"], base["delta"])]
    return dict(ordinary=ordinary, conditional=limits, preserved=preserved)


def generated(trials, enabled):
    rng = Random(28455)
    matched = determinate = baseline_unknown = 0
    expected = []
    for _ in range(trials):
        credit, a, b, x, y = (rng.randrange(21) for _ in range(5))
        eligible = rng.choice((True, False))
        plans = {"plan": profile(credit, shared_eligible=eligible)}
        context = background(None)
        inputs = workload(a, x), workload(b, y), plans, context, AS_OF
        values = []
        for other in range(credit + 2):
            spent = other if eligible else 0
            left = 2 + a + x + other - min(credit, a + spent)
            right = 2 + b + y + other - min(credit, b + spent)
            values.append(right - left)
        low, high = min(values), max(values)
        direction = "lower" if high < 0 else "higher" if low > 0 else "same" if not low and not high else "undecided"
        target = [low, high, direction]
        expected.append(target)
        row = sample(inputs, enabled)
        baseline_unknown += row["ordinary"] == [None, None, None] and row["preserved"]
        actual = row["conditional"]
        if actual:
            found = [Decimal(actual[0]), Decimal(actual[1]), actual[2]]
            matched += found == target
            determinate += found == target and direction != "undecided"
    return dict(cases=trials, matched=matched, determinate=determinate, baseline_unknown=baseline_unknown,
                digest=sha256(as_json(expected).encode()).hexdigest())


def measure(contract):
    enabled = "conditional_delta" in signature(compare_workloads).parameters
    rows = {name: sample(fixture(name), enabled) for name in contract["expected"]}
    rows["generated"] = generated(contract["trials"], enabled)
    return rows


def compare(rows, baseline, contract):
    for name, target in contract["expected"].items():
        before, after = baseline[name], rows[name]
        reported = after["conditional"]
        if reported is not None:
            reported = [Decimal(reported[0]), Decimal(reported[1]), reported[2]]
        if target is not None:
            target = [Decimal(target[0]), Decimal(target[1]), target[2]]
        if before["conditional"] is not None or after["ordinary"] != before["ordinary"] or not after["preserved"]:
            return False
        if reported != target:
            return False
    after, before = rows["generated"], baseline["generated"]
    return (after["cases"] == after["matched"] == after["baseline_unknown"] == before["baseline_unknown"]
            == contract["trials"] and after["digest"] == before["digest"] and not before["matched"]
            and after["determinate"] >= contract["minimum_determinate"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
