"""Verify minimum-work exact meter collection with exhaustive small option sets."""

from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_identifying_meter_windows import options
from benchmarks.rsi_meter_window_bounds import METER, case, manifest
from engine.data import as_json
from engine.reconciliation import reconcile

SUITE = "least-effort-meter-measurement-plan"
PROTOCOL = "rsi/least-effort-meter-plan-protocol-v1.json"
HARNESS = "benchmarks/rsi_least_effort_meter_plan.py"
INPUTS = ("benchmarks/rsi_identifying_meter_windows.py", "benchmarks/rsi_meter_window_bounds.py",
          "benchmarks/rsi_surrounding_meter_windows.py")


def fixture(name):
    data = manifest([(1, 2, 5), (3, 4, 7)])
    requested = options(left=(0, 1, 1), gap=(2, 3, 1), target=(0, 4, 9))
    limit = 2
    if name == "subtract":
        data = case("overlap-bounds")
        requested = options(first=(1, 2, 1), second=(2, 3, 1), target=(0, 4, 6))
    elif name == "equal-effort":
        requested["target"]["effort"] = 2
    elif name == "stable-id":
        requested.update(options(alt_gap=(2, 3, 1)))
    elif name in {"limited", "no-plan"}:
        limit = 1
        if name == "no-plan":
            requested.pop("target")
    elif name == "without-evidence":
        data = manifest([])
        requested = options(first=(0, 2, 1), last=(2, 4, 1), target=(0, 4, 9))
    elif name == "zero-effort":
        requested.update(options(gap=(2, 3, 0), extra_gap=(2, 3, 0), left=(0, 1, 0), redundant=(1, 2, 0)))
    elif name == "already-exact":
        data = case("overlap-exact")
    elif name == "contradiction":
        data = case("cycle")
    elif name == "invalid-cap":
        limit = True
    elif name == "invalid-options":
        requested = None
    elif name == "not-requested":
        limit = None
    requirement = data["required"][METER]
    requirement["aggregation"] = "intervals"
    if requested is not None:
        requirement["candidate_windows"] = requested
    return data, limit


def evaluate(data, limit):
    ordinary = reconcile(data)
    control = sha256(as_json(ordinary).encode()).hexdigest()
    proposed = deepcopy(data)
    if limit is not None:
        proposed["required"][METER]["max_new_windows"] = limit
    saved = deepcopy(proposed)
    try:
        result = reconcile(proposed)
    except ValueError as error:
        return dict(control=control, error=str(error), unchanged=proposed == saved)
    meter = result["meters"][METER]
    exists = "measurement_plan" in meter
    plan = meter.pop("measurement_plan", None)
    values = None if plan is None else [
        str(Fraction(plan["effort"])), str(Fraction(plan["offset"])),
        [[term["id"], term["coefficient"]] for term in plan["terms"]]]
    return dict(control=control, error=None, available=exists, exact=meter["status"] == "matched",
                unchanged=proposed == saved, equal=sha256(as_json(result).encode()).hexdigest() == control,
                values=values)


def connects(spans):
    reached = {0}
    while True:
        more = set(reached)
        for a, b in spans:
            if a in reached or b in reached:
                more.update((a, b))
        if more == reached:
            return 5 in reached
        reached = more


def exhaustive(known, candidates, limit):
    scores = []
    for length in range(1, limit + 1):
        for chosen in combinations(candidates.values(), length):
            if connects([*known, *((left, right) for left, right, _ in chosen)]):
                scores.append((sum(effort for _, _, effort in chosen), length))
    return min(scores, default=None)


def seeded(contract):
    random = Random(1119)
    all_spans = [(a, b) for a in range(5) for b in range(a + 1, 6)]
    supported = checked = faults = plans = 0
    for _ in range(contract["seeded_trials"]):
        actual = [random.randrange(4) for _ in range(5)]
        known = random.sample(all_spans, k=random.randint(1, 5))
        candidate_spans = random.sample(all_spans, k=random.randint(3, 9))
        candidates = {f"choice-{i:02}": (a, b, random.randrange(6)) for i, (a, b) in enumerate(candidate_spans)}
        limit = random.randrange(1, 5)
        data = manifest([(a, b, sum(actual[a:b])) for a, b in known], hours=5)
        data["required"][METER].update(aggregation="intervals", candidate_windows=options(**candidates))
        row = evaluate(data, limit)
        supported += row["available"]
        expected = None if row["exact"] else exhaustive(known, candidates, limit)
        if not row["available"]:
            continue
        checked += 1
        plan = row["values"]
        if plan is None:
            faults += expected is not None
        else:
            effort, offset, terms = plan
            plans += 1
            actual_total = Fraction(offset) + sum(sign * sum(actual[candidates[key][0]:candidates[key][1]]) for key, sign in terms)
            faults += ((Fraction(effort), len(terms)) != expected or actual_total != sum(actual)
                       or len({key for key, _ in terms}) != len(terms) or not row["equal"])
    return dict(supported=supported, checked=checked, faults=faults, plans=plans)


def measure(contract):
    rows = {name: evaluate(*fixture(name)) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = seeded(contract)
    return rows


def compare(rows, baseline, contract):
    seeded_rows = rows["seeded"]
    return (baseline["seeded"]["supported"] == 0 and seeded_rows["supported"] == seeded_rows["checked"] == contract["seeded_trials"]
            and seeded_rows["faults"] == 0 and seeded_rows["plans"] >= contract["minimum_plans"]
            and all(row["control"] == baseline[key]["control"] and row["unchanged"] is True
                    and row["error"] == contract["errors"].get(key)
                    and (key in contract["errors"] or (row["equal"] is True and row["available"] is (key != "not-requested")
                         and row["values"] == contract["targets"].get(key)))
                    for key, row in rows.items() if key != "seeded"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
