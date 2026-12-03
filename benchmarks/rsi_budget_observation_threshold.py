"""Identify a missing meter's useful budget thresholds without scanning every value."""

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

SUITE = "budget-observation-threshold-search"
PROTOCOL = "rsi/budget-observation-threshold-protocol-v1.json"
HARNESS = "benchmarks/rsi_budget_observation_threshold.py"
INPUTS = ("benchmarks/rsi_bounded_usage_quotes.py",)
TARGET = METERS[1]


def inputs():
    account = PROFILES["scope"]
    limited = dict(account["meters"]["b"], tiers=[dict(up_to=10, price=1)])
    finite = dict(PROFILES, scope=dict(account, meters=dict(account["meters"], b=limited)))
    return {
        "both-thresholds": (document((3, None, 2)), PROFILES, DATE, 0, 50),
        "partial-can-prove-above": (document((3, None, 2), coverage="partial"), PROFILES, DATE, 0, 50),
        "other-unknown": (document((None, None, 2)), PROFILES, DATE, 0, 50),
        "already-over": (document((9, None, 5)), PROFILES, DATE, 0, 50),
        "already-within": (document((3, (4, 8), 2)), PROFILES, DATE, 4, 8),
        "finite-price-tail": (document((3, None, 2)), finite, DATE, 0, 50),
        "uncertain-credit": (document(((3, 8), None, 2)), PROFILES, DATE, 0, 40),
        "stale": (document((3, None, 2)), PROFILES, "2027-12-03", 0, 50),
        "large": (document((3, None, 2)), PROFILES, DATE, 0, 10**12),
    }


def observed(doc, quantity):
    entries = dict(doc["usage"])
    entries[TARGET] = dict(entries[TARGET], value=quantity)
    limits = {key: item for key, item in doc.get("usage_bounds", {}).items() if key != TARGET}
    return dict(doc, usage=entries, usage_bounds=limits)


def brute(doc, tariffs, day, first, last):
    if last - first > 100:
        # This case uses the same fixed $10, $5 pooled credit and $2 blocks as both-thresholds.
        return dict(within_through=14, above_from=15), None
    statuses = {amount: quote_usage_bounds(observed(doc, amount), tariffs, day)["budget"]["status"]
                for amount in range(first, last + 1)}
    return dict(within_through=max((key for key, status in statuses.items() if status == "within"), default=None),
                above_from=min((key for key, status in statuses.items() if status == "above"), default=None)), len(statuses)


def sample(name, case, find):
    doc, tariffs, day, first, last = case
    expected, calls = brute(*case)
    proposed = None
    if find:
        before = as_json(doc)
        proposed = find(doc, tariffs, TARGET, first, last, day)
        if before != as_json(doc):
            raise ValueError("candidate modified the original usage evidence")
    return dict(reference=expected, scan_calls=calls, proposed=proposed)


def generated(trials, find):
    rng = Random(618048)
    targets = []
    exact = before_calls = calls = saved_trials = 0
    for _ in range(trials):
        low = rng.randrange(0, 5)
        high = rng.randrange(7, 20)
        budget = rng.randrange(10, 40)
        scope = rng.choice(("complete", "complete", "partial"))
        a = rng.choice((None, rng.randrange(12), (rng.randrange(4), rng.randrange(5, 13))))
        data = document((a, None, rng.randrange(0, 6)), budget, scope)
        reference, baseline = brute(data, PROFILES, DATE, low, high)
        before_calls += baseline
        targets.append(reference)
        if find:
            result = find(data, PROFILES, TARGET, low, high, DATE)
            exact += result["thresholds"] == reference
            calls += result["quotes"]
            saved_trials += result["quotes"] < baseline
    return dict(cases=trials, matched=exact, brute_calls=before_calls, quotes=calls, saved=saved_trials,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.budget_observation_threshold import thresholds
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.budget_observation_threshold":
            raise
        thresholds = None
    rows = {name: sample(name, case, thresholds) for name, case in inputs().items()}
    rows["seeded"] = generated(contract["trials"], thresholds)
    return rows


def compare(rows, before, contract):
    for name in contract["named"]:
        row, old = rows[name], before[name]
        if not (row["reference"] == row["proposed"]["thresholds"] == old["reference"]
                and old["proposed"] is None and row["scan_calls"] == old["scan_calls"]):
            return False
    named, base = rows["seeded"], before["seeded"]
    return (
        rows["both-thresholds"]["proposed"]["thresholds"] == {"within_through": 14, "above_from": 15}
        and rows["already-over"]["proposed"]["quotes"] == rows["already-within"]["proposed"]["quotes"] == 1
        and rows["large"]["proposed"]["quotes"] <= contract["large_quote_limit"]
        and named["cases"] == named["matched"] == base["cases"] == contract["trials"]
        and named["targets"] == base["targets"] and named["brute_calls"] == base["brute_calls"]
        and named["quotes"] * 100 <= named["brute_calls"] * contract["maximum_scan_percent"]
        and named["saved"] >= contract["minimum_cheaper"]
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
