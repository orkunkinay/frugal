"""Compare the first measurement suggested by threshold-driven and cheapest-first plans."""

from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_bounded_usage_quotes import DATE, METERS, PROFILES, document
from engine.data import as_json
from engine.usage_quotes import quote_usage_bounds

SUITE = "budget-reading-value-order"
PROTOCOL = "rsi/budget-reading-value-protocol-v1.json"
HARNESS = "benchmarks/rsi_budget_reading_value.py"
INPUTS = ("benchmarks/rsi_bounded_usage_quotes.py",)
A, B, LOGS = METERS
DECISIVE = {"above", "within"}


def observe(payload, key, value):
    usage = dict(payload["usage"])
    usage[key] = dict(usage[key], value=value)
    bounds = {meter: interval for meter, interval in payload["usage_bounds"].items() if meter != key}
    return dict(payload, usage=usage, usage_bounds=bounds)


def status(payload):
    return quote_usage_bounds(payload, PROFILES, DATE)["budget"]["status"]


def options(domain, effort):
    return {meter: (low, high, cost) for meter, (low, high), cost in zip(METERS, domain, effort)}


def fixtures():
    irrelevant = options([(0, 3), (0, 25)], [2, 6])
    alternatives = options([(3, 9), (0, 20)], [2, 5])
    simpler = [(1, {A: 0, B: 0}), (1, {A: 3, B: 25})]
    a_first = [(8, {A: 9, B: 0}), (1, {A: 3, B: 20})]
    b_first = [(1, {A: 9, B: 0}), (8, {A: 3, B: 20})]
    ordinary = document(((3, 9), (0, 20), 2))
    return {
        "irrelevant-cheap": (document(((0, 3), (0, 25), 2)), irrelevant, simpler, simpler),
        "cheap-resolves-common": (ordinary, alternatives, a_first, a_first),
        "shifted-demand": (ordinary, alternatives, b_first, a_first),
        "no-single-reading": (document(((3, 9), (0, 20), 2), 1000, "partial"), alternatives, a_first, a_first),
        "already-decided": (document(((3, 9), (0, 20), 2), 5), alternatives, a_first, a_first),
    }


def oracle(doc, candidates, training):
    if status(doc) in DECISIVE:
        return dict(chosen=None, scores={})
    scores = {key: sum(weight for weight, values in training if status(observe(doc, key, values[key])) in DECISIVE)
              for key in sorted(candidates)}
    chosen = min(scores, key=lambda key: (-Fraction(scores[key], candidates[key][2]), candidates[key][2], key))
    return dict(chosen=chosen if scores[chosen] else None, scores=scores)


def run_plan(doc, candidates, evaluation, first):
    total_effort = 0
    outcomes = []
    order = sorted(candidates, key=lambda key: (candidates[key][2], key))
    if first is not None:
        order.remove(first)
        order.insert(0, first)
    for weight, actual in evaluation:
        scope = doc
        paid = 0
        observed = status(scope)
        for key in order:
            if observed in DECISIVE:
                break
            scope = observe(scope, key, actual[key])
            observed = status(scope)
            paid += candidates[key][2]
        outcomes.append(observed)
        total_effort += weight * paid
    return dict(weighted_effort=total_effort, outcomes=outcomes)


def sample(data, candidates, training, evaluation, select):
    expected = oracle(data, candidates, training)
    truth = run_plan(data, candidates, evaluation, None)
    reference = run_plan(data, candidates, evaluation, expected["chosen"])
    proposed = select(data, PROFILES, candidates, training, DATE) if select else None
    return dict(cheapest=truth, ranked=reference, reference=expected, proposed=proposed)


def generated(trials, select, *, shifted=False):
    rng = Random(321122)
    lower = higher = any_resolved = paired = exact = 0
    cost_before = cost_after = 0
    references = []
    for _ in range(trials):
        costs = [rng.randrange(1, 8) for _ in METERS]
        domain = [(0, rng.randrange(8, 25)) for _ in METERS]
        candidates = options(domain, costs)
        data = document(domain, rng.randrange(10, 44))
        actual = [(rng.randrange(1, 8), {meter: rng.randint(low, high) for meter, (low, high, _) in candidates.items()})
                  for _ in range(rng.randrange(3, 9))]
        evaluation = actual
        if shifted:
            weights = [weight for weight, _ in actual]
            evaluation = [(changed, values) for changed, (_, values) in zip(reversed(weights), actual, strict=True)]
        row = sample(data, candidates, actual, evaluation, select)
        before, after = row["cheapest"], row["ranked"]
        references.append([row["reference"], before, after])
        lower += after["weighted_effort"] < before["weighted_effort"]
        higher += after["weighted_effort"] > before["weighted_effort"]
        any_resolved += row["reference"]["chosen"] is not None
        paired += before["outcomes"] == after["outcomes"]
        cost_before += before["weighted_effort"]
        cost_after += after["weighted_effort"]
        if select:
            exact += row["proposed"] == row["reference"]
    return dict(cases=trials, matched=exact, cheaper=lower, dearer=higher, actionable=any_resolved,
                outcome_match=paired, baseline_effort=cost_before, ranked_effort=cost_after,
                targets=sha256(as_json(references).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.budget_reading_value import next_reading
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.budget_reading_value":
            raise
        next_reading = None
    rows = {name: sample(*case, next_reading) for name, case in fixtures().items()}
    rows["seeded"] = generated(contract["trials"], next_reading)
    rows["shifted"] = generated(contract["trials"], next_reading, shifted=True)
    return rows


def compare(rows, baseline, contract):
    if not all(rows[name]["proposed"] == rows[name]["reference"] == baseline[name]["reference"]
               and baseline[name]["proposed"] is None
               and all(rows[name][key] == baseline[name][key] for key in ("cheapest", "ranked"))
               and rows[name]["ranked"]["outcomes"] == rows[name]["cheapest"]["outcomes"]
               for name in contract["named"]):
        return False
    for name in ("seeded", "shifted"):
        row, old = rows[name], baseline[name]
        if not (row["cases"] == row["outcome_match"] == row["matched"] == old["cases"] == contract["trials"]
                and all(row[key] == old[key] for key in ("cheaper", "dearer", "actionable", "outcome_match",
                                                        "baseline_effort", "ranked_effort", "targets"))):
            return False
    seed, shift = rows["seeded"], rows["shifted"]
    return (
        rows["irrelevant-cheap"]["proposed"]["chosen"] == B
        and rows["shifted-demand"]["ranked"]["weighted_effort"] > rows["shifted-demand"]["cheapest"]["weighted_effort"]
        and rows["no-single-reading"]["proposed"]["chosen"] is None
        and seed["cheaper"] >= contract["minimum_cheaper"]
        and shift["dearer"] >= contract["minimum_dearer"]
        and seed["ranked_effort"] < seed["baseline_effort"]
    )



if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
