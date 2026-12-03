"""Screen modeled assumption pairs before paying for cross-scenario evaluation."""

from hashlib import sha256
from itertools import combinations
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import model
from engine.data import as_json

SUITE = "structural-financial-pair-screening"
PROTOCOL = "rsi/interaction-screening-protocol-v1.json"
HARNESS = "benchmarks/rsi_interaction_screening.py"
DATE = "2026-12-03"


def rate(**details):
    return dict(unit="count", tiers=[dict(up_to=None, price=1)], **details)


def profile(**details):
    return dict(currency="USD", retrieved=DATE, fixed=0, sources=["Synthetic reference tariff"], **details)


TARIFFS = {
    "linear": profile(meters={"plain": rate()}),
    "tiered": profile(meters={"meter": rate(included=10)}),
    "pooled": profile(credit=10, meters={"one": rate(credit_eligible=True), "two": rate(credit_eligible=True)}),
}


def workload(expressions, names, profiles, *, fixed=()):
    return dict(version=1, scope="reviewed-workload", coverage="complete", currency="USD", accounts=profiles,
                variables={name: dict(value=5, source="Controlled input", evidence="assumed",
                                      sensitivity=[5, 5] if name in fixed else [3, 7]) for name in names},
                terms=[dict(meter=meter, unit="count", source="Controlled model", expression=expr)
                       for meter, expr in expressions])


def fixtures():
    return {
        "product": (workload([("team/plain", "scale * frequency"), ("other/plain", "alpha + beta")],
                             ("scale", "frequency", "alpha", "beta"), {"team": "linear", "other": "linear"}),
                    TARIFFS, DATE, 8),
        "sum-through-allowance": (workload([("team/meter", "left"), ("team/meter", "right")],
                                           ("left", "right"), {"team": "tiered"}), TARIFFS, DATE, 8),
        "separate-with-credit": (workload([("team/one", "left"), ("team/two", "right")],
                                          ("left", "right"), {"team": "pooled"}), TARIFFS, DATE, 8),
        "denominator": (workload([("team/plain", "100 / (left + right)")], ("left", "right"),
                                 {"team": "linear"}), TARIFFS, DATE, 8),
        "purely-additive": (workload([("team/plain", "left + right")], ("left", "right"),
                                     {"team": "linear"}), TARIFFS, DATE, 8),
        "allowance-inactive": (workload([("team/meter", "left + right")], ("left", "right"),
                                        {"team": "tiered"}),
                               dict(TARIFFS, tiered=profile(meters={"meter": rate(included=100)})), DATE, 8),
        "stale-pricing": (workload([("team/one", "left"), ("team/two", "right")],
                                    ("left", "right"), {"team": "pooled"}), TARIFFS, "2027-12-03", 8),
        "fixed-factor": (workload([("team/plain", "left * right")], ("left", "right"),
                                   {"team": "linear"}, fixed=("left",)), TARIFFS, DATE, 8),
        "bounded": (workload([("team/plain", "x * (a + b) + y * z")], ("a", "b", "x", "y", "z"),
                              {"team": "linear"}), TARIFFS, DATE, 1),
        "invalid-syntax": (workload([("team/plain", "sum(left, right)")], ("left", "right"),
                                     {"team": "linear"}), TARIFFS, DATE, 8),
    }


def summary(candidate, data, profiles, clock, limit):
    count = []
    original = model.quote

    def tally(*args, **kwargs):
        count.append(None)
        return original(*args, **kwargs)

    try:
        with patch.object(model, "quote", tally):
            report = candidate(data, profiles, clock, limit=limit)
    except ValueError:
        return "invalid"
    pairs = [(tuple(item["variables"]), tuple(item["reasons"])) for item in report["pairs"]]
    joint = None
    if pairs:
        proposed = dict(data, interaction_pairs=[list(names) for names, _ in pairs])
        interaction = model.simulate(proposed, profiles, clock)["interactions"][0]
        total = interaction["cost_interaction"]
        joint = None if total is None else (total > 0) - (total < 0)
    return [report["eligible_pairs"], report["omitted"], [[list(names), list(reasons)] for names, reasons in pairs],
            len(count), joint]


def generated(trials, suggest):
    rng = Random(805654)
    targets = []
    matches = naive_misses = 0
    for _ in range(trials):
        common = [f"a{index}" for index in range(rng.randrange(4, 15))]
        preferred = [f"z{index}" for index in range(2)]
        names = common + preferred
        left, right = preferred
        style = rng.randrange(3)
        tariff, terms, reason = (
            ("linear", [("team/plain", f"{left} * {right}")], "nonlinear-term") if style == 0 else
            ("tiered", [("team/meter", left), ("team/meter", right)], "meter-pricing") if style == 1 else
            ("pooled", [("team/one", left), ("team/two", right)], "account-credit"))
        rows = terms + [("other/plain", " + ".join(common))]
        expected = [1, 0, [[preferred, [reason]]], 0, 1]
        targets.append(expected)
        first_pair = list(next(combinations(sorted(names), 2)))
        naive_misses += first_pair != preferred
        if suggest:
            result = summary(suggest, workload(rows, names, {"team": tariff, "other": "linear"}), TARIFFS, DATE, 1)
            matches += result == expected
    return dict(cases=trials, matched=matches, lexical_misses=naive_misses,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from engine.interaction_screen import suggest_pairs
    except ModuleNotFoundError as error:
        if error.name != "engine.interaction_screen":
            raise
        suggest_pairs = None
    rows = {name: summary(suggest_pairs, *item) if suggest_pairs else None for name, item in fixtures().items()}
    rows["seeded"] = generated(contract["trials"], suggest_pairs)
    return rows


def compare(rows, baseline, contract):
    seed, old = rows["seeded"], baseline["seeded"]
    return (all(rows[name] == expected and baseline[name] is None for name, expected in contract["expected"].items())
            and seed["cases"] == seed["matched"] == contract["trials"] == old["cases"]
            and seed["lexical_misses"] == old["lexical_misses"] == contract["trials"] and seed["targets"] == old["targets"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
