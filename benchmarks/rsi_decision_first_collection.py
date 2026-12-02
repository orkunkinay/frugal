"""Compare policy-first and exact-first evidence gathering on matched local replays."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_identifying_meter_windows import options
from benchmarks.rsi_meter_window_bounds import METER, manifest, window
from engine.data import number
from engine.policy import check
from engine.reconciliation import reconcile, reconciled_measurement

SUITE = "decision-first-usage-collection"
PROTOCOL = "rsi/decision-first-collection-protocol-v1.json"
HARNESS = "benchmarks/rsi_decision_first_collection.py"
INPUTS = ("benchmarks/rsi_identifying_meter_windows.py", "benchmarks/rsi_meter_window_bounds.py",
          "benchmarks/rsi_surrounding_meter_windows.py")
DIGEST = sha256(b"preserved workload").hexdigest()


def document(actual, known, candidates):
    data = manifest([(a, b, sum(actual[a:b])) for a, b in known])
    data["workload"] = "meter-replay"
    data["output_sha256"] = {"payload": DIGEST}
    data["required"][METER].update(aggregation="intervals", candidate_windows=options(**candidates))
    return data


def fixtures(name):
    spans = [(0, 3), (1, 4)]
    actual = [10, 15, 5, 30]
    candidates = dict(whole=(0, 4, 9), overlap=(1, 3, 1), first=(0, 1, 2), last=(3, 4, 8))
    op, limit, bounds, extra_cost = "max", 65, True, False
    if name == "max-provable-pass":
        limit = 80
    elif name == "max-provable-violation":
        limit = 49
    elif name == "min-provable-pass":
        op, limit = "min", 50
    elif name == "min-provable-violation":
        op, limit = "min", 81
    elif name == "ambiguous-violation":
        limit = 55
    elif name == "existing-exact":
        spans.append((1, 3))
    elif name == "missing-upper":
        actual, spans = [5, 9, 7, 11], [(0, 1), (3, 4)]
        candidates = dict(whole=(0, 4, 9), gap=(1, 3, 2))
        limit = 30
    elif name == "exact-policy":
        bounds, limit = False, 80
    elif name == "money-blocks":
        extra_cost = True
    elif name == "two-small-reports":
        actual, spans = [3, 5, 7, 9], [(1, 2), (3, 4)]
        candidates = dict(whole=(0, 4, 9), first=(0, 1, 1), third=(2, 3, 1))
        limit = 25
    elif name == "needs-source":
        candidates = dict(half=(0, 2, 1))
    data = document(actual, spans, candidates)
    if name == "missing-output":
        data.pop("output_sha256")
    elif name == "different-output":
        data["output_sha256"] = {"payload": sha256(b"changed workload").hexdigest()}
    return data, actual, candidates, op, limit, bounds, extra_cost


def outcome(result):
    return [result["pass_"], result["checks"][0]["status"], result["output_match"]["payload"]]


def comparison(data, actual, candidates, op, limit, bounds, extra_cost):
    rule = dict(id="usage", metric=METER, unit="count", op=op, limit=limit, allow_bounded=bounds)
    policy = dict(version=1, scope=data["scope"], workload=data["workload"], constraints=[rule], match_outputs=["payload"])
    if extra_cost:
        policy["constraints"].append(dict(id="money", metric="cost", unit="USD", op="max", limit=1))
    baseline = reconciled_measurement(dict(data, output_sha256={"payload": DIGEST}))
    sample = reconciled_measurement(data)
    exact = deepcopy(sample)
    exact.pop("usage_bounds", None)
    exact["usage"][METER]["value"] = sum(actual)
    truth = outcome(check(policy, exact, baseline))
    current = check(policy, sample, baseline)
    blocked_elsewhere = current["output_match"]["payload"] != "matched" or any(
        item["status"] not in {"pass", "exception"} for item in current["checks"][1:])
    existing = sample["usage"][METER]["value"] is not None
    base_exact = dict(outcome=truth if existing else outcome(current), reads=0, effort=0)
    if blocked_elsewhere or existing:
        return dict(whole=base_exact, exact_first=base_exact, decision_first=base_exact, truth=truth,
                    blocked_elsewhere=blocked_elsewhere, closed=True, formula_valid=True)
    whole = dict(outcome=truth, reads=1, effort=candidates["whole"][2]) if "whole" in candidates else base_exact
    planned = deepcopy(data)
    planned["required"][METER]["max_new_windows"] = 2
    plan = reconcile(planned)["meters"][METER]["measurement_plan"]
    if plan is None:
        exact_first = base_exact
        formula = True
    else:
        total = plan["offset"]
        for term in plan["terms"]:
            left, right, _ = candidates[term["id"]]
            if term["window"] != window(left, right):
                raise ValueError("fixture capture window differs from the plan")
            total += term["coefficient"] * sum(actual[left:right])
        followup = deepcopy(exact)
        followup["usage"][METER]["value"] = total
        exact_first = dict(outcome=outcome(check(policy, followup, baseline)), reads=len(plan["terms"]), effort=plan["effort"])
        formula = total == sum(actual)
    decisive = current["checks"][0]["status"] in {"pass", "exception", "violation"}
    return dict(whole=whole, exact_first=exact_first, decision_first=base_exact if decisive else exact_first,
                truth=truth, blocked_elsewhere=False, closed=decisive or plan is not None, formula_valid=formula)


def seeded(n):
    random = Random(1492)
    results = []
    spans = [(a, b) for a in range(4) for b in range(a + 1, 5)]
    for _ in range(n):
        actual = [random.randrange(15) for _ in range(4)]
        known = random.sample(spans, k=random.randint(1, 4))
        choices = random.sample(spans, k=random.randint(2, 6))
        candidates = {f"probe-{i:02}": (a, b, random.randrange(2, 9)) for i, (a, b) in enumerate(choices)}
        candidates["whole"] = (0, 4, 9)
        data = document(actual, known, candidates)
        limit = max(0, sum(actual) + random.randint(-25, 35))
        results.append(comparison(data, actual, candidates, random.choice(("max", "min")), limit, True, False))
    return dict(cases=n, matches=sum(row["decision_first"]["outcome"] == row["truth"] == row["exact_first"]["outcome"]
                                    for row in results),
                intact=sum(row["formula_valid"] for row in results),
                avoided=sum(row["decision_first"]["reads"] < row["exact_first"]["reads"] for row in results),
                whole_reads=sum(row["whole"]["reads"] for row in results),
                exact_reads=sum(row["exact_first"]["reads"] for row in results),
                decision_reads=sum(row["decision_first"]["reads"] for row in results),
                whole_effort=str(sum(row["whole"]["effort"] for row in results)),
                exact_effort=str(sum(row["exact_first"]["effort"] for row in results)),
                decision_effort=str(sum(row["decision_first"]["effort"] for row in results)))


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        if name != "seeded":
            result = comparison(*fixtures(name))
            rows[name] = {"outcome": result["decision_first"]["outcome"], "truth": result["truth"],
                          "reads": [result[key]["reads"] for key in ("whole", "exact_first", "decision_first")],
                          "closed": result["closed"], "formula_valid": result["formula_valid"],
                          "blocked": result["blocked_elsewhere"]}
    rows["seeded"] = seeded(contract["trials"])
    return rows


def compare(rows, baseline, contract):
    state = rows["seeded"]
    return (rows == baseline and state["cases"] == state["matches"] == state["intact"] == contract["trials"]
            and state["avoided"] >= contract["minimum_avoided"]
            and state["decision_reads"] < state["exact_reads"]
            and number(state["decision_effort"]) < number(state["exact_effort"]) < number(state["whole_effort"])
            and all(row["reads"] == contract["reads"][name] and row["formula_valid"] is True
                    and (row["outcome"] == row["truth"] if name not in contract["unresolved"] else
                         row["outcome"][0] is False and row["closed"] is (name in contract["blocked"]))
                    for name, row in rows.items() if name != "seeded"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
