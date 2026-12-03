"""Verify budget reading choices under all mixtures of explicitly reviewed scenarios."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_budget_reading_value import fixtures, options, oracle as weighted_oracle, run_plan, status
from benchmarks.rsi_bounded_usage_quotes import DATE, METERS, PROFILES, document
from engine import usage_quotes
from engine.data import as_json

SUITE = "robust-budget-reading-order"
PROTOCOL = "rsi/robust-reading-order-protocol-v1.json"
HARNESS = "benchmarks/rsi_robust_reading_order.py"
INPUTS = ("benchmarks/rsi_budget_reading_value.py", "benchmarks/rsi_bounded_usage_quotes.py")


def cases():
    scenarios = fixtures()
    data, candidates, initial, changed = scenarios["shifted-demand"]
    scenarios["unseen-branch"] = data, candidates, [initial[-1]], changed
    return scenarios


def naive_order(data, candidates, training):
    first = min(candidates, key=lambda key: (candidates[key][2], key))
    if status(data) in {"within", "above"}:
        return dict(chosen=None, verified_orders=0, strict_paths=0)
    trials = {key: [run_plan(data, candidates, [(1, values)], key) for _, values in training]
              for key in sorted(candidates)}
    base = trials[first]
    approved = [key for key, outcomes in trials.items()
                if all(row["weighted_effort"] <= prior["weighted_effort"] and row["outcomes"] == prior["outcomes"]
                       for row, prior in zip(outcomes, base, strict=True))]
    def objective(key):
        return sum(weight * result["weighted_effort"] for (weight, _), result in zip(training, trials[key], strict=True))
    winner = min(approved, key=lambda key: (objective(key), key != first, candidates[key][2], key))
    strictly_better = sum(x["weighted_effort"] < y["weighted_effort"] for x, y in zip(trials[winner], base, strict=True))
    return dict(chosen=winner, verified_orders=len(approved), strict_paths=strictly_better)


def observed_calls(function, *args):
    calls = []
    original = usage_quotes.quote
    def tally(*values, **kwargs):
        calls.append(None)
        return original(*values, **kwargs)
    with patch.object(usage_quotes, "quote", tally):
        result = function(*args)
    return dict(plan=result, quotes=len(calls))


def case(data, candidates, training, evaluation, choose):
    oracle = observed_calls(naive_order, data, candidates, training)
    weighted = weighted_oracle(data, candidates, training)["chosen"]
    selected = oracle["plan"]["chosen"]
    cheapest = run_plan(data, candidates, evaluation, None)
    robust = run_plan(data, candidates, evaluation, selected)
    raw = run_plan(data, candidates, evaluation, weighted)
    proposed = observed_calls(choose, data, PROFILES, candidates, training, DATE) if choose else None
    return dict(cheapest=cheapest, robust=robust, weighted=raw, reference=oracle, proposed=proposed)


def generated(trials, choose):
    rng = Random(321122)
    exact = improved = worse = outcomes = predicted_harm = 0
    oracle_quotes = candidate_quotes = 0
    tested = []
    for _ in range(trials):
        costs = [rng.randrange(1, 8) for _ in METERS]
        domain = [(0, rng.randrange(8, 25)) for _ in METERS]
        candidates = options(domain, costs)
        data = document(domain, rng.randrange(10, 44))
        training = [(rng.randrange(1, 8), {meter: rng.randint(low, high) for meter, (low, high, _) in candidates.items()})
                    for _ in range(rng.randrange(3, 9))]
        reversed_weights = [weight for weight, _ in reversed(training)]
        evaluation = [(weight, values) for weight, (_, values) in zip(reversed_weights, training, strict=True)]
        row = case(data, candidates, training, evaluation, choose)
        cheapest, safe = row["cheapest"], row["robust"]
        improved += safe["weighted_effort"] < cheapest["weighted_effort"]
        worse += safe["weighted_effort"] > cheapest["weighted_effort"]
        outcomes += safe["outcomes"] == cheapest["outcomes"] == row["weighted"]["outcomes"]
        predicted_harm += row["weighted"]["weighted_effort"] > cheapest["weighted_effort"]
        tested.append([row["reference"]["plan"], safe, cheapest])
        oracle_quotes += row["reference"]["quotes"]
        if choose:
            exact += row["proposed"]["plan"] == row["reference"]["plan"]
            candidate_quotes += row["proposed"]["quotes"]
    return dict(cases=trials, matched=exact, improved=improved, worse=worse, same_outcome=outcomes,
                shifted_heuristic_harm=predicted_harm, oracle_quotes=oracle_quotes, candidate_quotes=candidate_quotes,
                targets=sha256(as_json(tested).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.robust_reading_order import choose_first
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.robust_reading_order":
            raise
        choose_first = None
    rows = {name: case(*work, choose_first) for name, work in cases().items()}
    rows["seeded"] = generated(contract["trials"], choose_first)
    return rows


def compare(rows, before, contract):
    for name in contract["named"]:
        row, old = rows[name], before[name]
        if not (row["proposed"]["plan"] == row["reference"]["plan"] and old["proposed"] is None
                and all(row[key] == old[key] for key in ("cheapest", "robust", "weighted", "reference"))
                and row["robust"]["outcomes"] == row["cheapest"]["outcomes"]):
            return False
    shift, unseen = rows["shifted-demand"], rows["unseen-branch"]
    seed, old = rows["seeded"], before["seeded"]
    return (
        shift["robust"]["weighted_effort"] == shift["cheapest"]["weighted_effort"] < shift["weighted"]["weighted_effort"]
        and unseen["robust"]["weighted_effort"] > unseen["cheapest"]["weighted_effort"]
        and seed["cases"] == seed["matched"] == seed["same_outcome"] == old["cases"] == contract["trials"]
        and all(seed[key] == old[key] for key in ("targets", "improved", "worse", "shifted_heuristic_harm", "oracle_quotes"))
        and seed["worse"] == 0 and seed["improved"] >= contract["minimum_improved"]
        and seed["candidate_quotes"] * 100 <= seed["oracle_quotes"] * contract["maximum_quote_percent"]
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
