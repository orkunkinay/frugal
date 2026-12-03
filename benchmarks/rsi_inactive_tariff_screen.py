"""Skip meter-based sensitivity suggestions only when the tariff stays in one segment."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_interaction_screening import DATE, profile, rate, workload
from engine import model
from engine.data import as_json
from engine.interaction_screen import suggest_pairs

SUITE = "inactive-tariff-pair-pruning"
PROTOCOL = "rsi/inactive-tariff-screen-protocol-v1.json"
HARNESS = "benchmarks/rsi_inactive_tariff_screen.py"
INPUTS = ("benchmarks/rsi_interaction_screening.py",)


def fixture(name):
    overrides = {
        "below": 50, "above": 4, "crossing": 10, "at-top": 14, "at-bottom": 6,
        "nonlinear-term": 100, "missing-value": 50,
    }
    model_rate = rate(included=overrides.get(name, 0))
    expression = "left + right"
    variables = ["left", "right"]
    if name == "nonlinear-term":
        expression = "left * right"
    elif name == "missing-value":
        expression = "left + right + remaining"
        variables.append("remaining")
    elif name == "fixed-block":
        expression = "(left + right) / 10"
        model_rate["billing_increment"] = 2
    elif name == "crosses-blocks":
        expression = "(left + right) / 10"
        model_rate["billing_increment"] = 1
    elif name == "tier-boundary":
        model_rate["tiers"] = [dict(up_to=10, price=1), dict(up_to=None, price=2)]
    elif name == "credit-still-active":
        model_rate.update(included=6, credit_eligible=True)
    elif name == "denominator-gap":
        expression = "left / (right - 5)"
        model_rate["included"] = 100
    elif name == "repeating-quotient":
        expression = "(left + right) / 3"
        model_rate["included"] = 100
    book = {"team-price": profile(meters={"work": model_rate})}
    if name == "credit-still-active":
        book["team-price"]["credit"] = 4
    data = workload([("team/work", expression)], variables, {"team": "team-price"})
    if name == "missing-value":
        del data["variables"]["remaining"]["sensitivity"]
        data["variables"]["remaining"]["value"] = None
    return data, book


def views(data, book):
    original = suggest_pairs(data, book, DATE, limit=2)
    before = [entry["reasons"] for entry in original["pairs"]]
    if "prune_inactive" not in suggest_pairs.__kwdefaults__:
        return dict(original=before, pruned=None)
    calls = []
    def none(*args, **kwargs):
        calls.append(None)
        raise AssertionError("structural pass called the scenario price calculator")
    with patch.object(model, "quote", none):
        report = suggest_pairs(data, book, DATE, limit=2, prune_inactive=True)
    return dict(original=before, pruned=[entry["reasons"] for entry in report["pairs"]],
                inactive_meters=report["inactive_meters"], quote_calls=len(calls))


def generated(trials):
    rng = Random(491286)
    expected = []
    matched = removed = false_pruned = 0
    for _ in range(trials):
        lo, hi = rng.randrange(1, 7), rng.randrange(7, 13)
        data, book = fixture("crossing")
        for variable in data["variables"].values():
            variable["sensitivity"] = [lo, hi]
            variable["value"] = (lo + hi) // 2
        allowance = rng.randrange(2, 28)
        book["team-price"]["meters"]["work"]["included"] = allowance
        expected.append((lo, hi, allowance))
        crossing = 2 * lo < allowance < 2 * hi
        amount = lambda a, b: max(0, a + b - allowance)
        interaction = amount(hi, hi) - amount(hi, lo) - amount(lo, hi) + amount(lo, lo)
        report = views(data, book)
        if report["pruned"] is not None:
            keep = bool(report["pruned"])
            matched += keep == crossing and report["inactive_meters"] == int(not crossing)
            removed += not keep
            false_pruned += not keep and interaction != 0
    return dict(cases=trials, matches=matched, removed=removed, false_pruned=false_pruned,
                targets=sha256(as_json(expected).encode()).hexdigest())


def measure(contract):
    result = {name: views(*fixture(name)) for name in contract["expected"]}
    result["seeded"] = generated(contract["trials"])
    return result


def compare(rows, before, contract):
    if not all(rows[name] == dict(original=before[name]["original"], pruned=expected[0],
                                  inactive_meters=expected[1], quote_calls=0) and before[name]["pruned"] is None
               for name, expected in contract["expected"].items()):
        return False
    seed, old = rows["seeded"], before["seeded"]
    return (seed["cases"] == seed["matches"] == old["cases"] == contract["trials"]
            and seed["targets"] == old["targets"] and seed["false_pruned"] == 0
            and seed["removed"] >= contract["minimum_removed"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
