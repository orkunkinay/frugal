"""Validate an optional scenario-regret report against independent rational arithmetic."""

from decimal import localcontext
from fractions import Fraction
import hashlib
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.policy import frontier

SUITE = "scenario-regret-frontier"
PROTOCOL = "rsi/scenario-regret-protocol-v1.json"
HARNESS = "benchmarks/rsi_scenario_regret.py"
SCENARIOS = ["quiet", "busy"]
PRECISION = "1.000000000000000000000000000001"


def document(costs, *, direction="min", max_latency=100):
    return dict(version=1, mode="paired-scenarios", scenarios=SCENARIOS, match=["requests"],
                regret_metric="cost", objectives={"cost": direction, "latency": "min"},
                limits={"latency": {"max": max_latency}}, alternatives={
                    name: {case: dict(cost=cost, latency=latency, requests=100 * (i + 1))
                           for i, (case, (cost, latency)) in enumerate(zip(SCENARIOS, values, strict=True))}
                    for name, values in costs.items()})


def fixtures(name):
    costs = {"direct": [(5, 4), (25, 4)], "cache": [(15, 4), (10, 4)], "hybrid": [(10, 4), (15, 4)]}
    args = {}
    if name == "new-reference":
        costs["extreme"] = [(50, 4), (0, 4)]
    elif name == "constraints":
        costs["too-slow"] = [(0, 4), (0, 150)]
    elif name == "missing":
        costs.update({"unpriced": [(1, 4), (None, 4)], "unchecked": [(1, 4), (1, None)]})
    elif name == "dominated-tie":
        costs["dominated"] = [(10, 5), (15, 5)]
    elif name == "tie":
        costs = {"direct": [(5, 4), (10, 4)], "cache": [(10, 4), (5, 4)]}
    elif name == "maximize":
        costs = {"direct": [(25, 4), (5, 4)], "cache": [(15, 4), (20, 4)], "hybrid": [(20, 4), (15, 4)]}
        args = dict(direction="max")
    elif name == "precision":
        costs = {"direct": [(1, 4), (1, 4)], "other": [(PRECISION, 3), (1, 3)]}
    elif name == "none-feasible":
        args = dict(max_latency=3)
    elif name == "single-feasible":
        costs = {"hybrid": costs["hybrid"], "slow": [(1, 4), (1, 150)]}
    elif name == "seeded":
        rd = Random(197153)
        for index in range(50):
            trial = {f"a{i}": [(rd.choice([None, rd.randrange(40)]), rd.randrange(1, 10)) for _ in SCENARIOS]
                     for i in range(rd.randrange(2, 9))}
            yield document(trial, direction="min" if index % 2 else "max", max_latency=rd.randrange(2, 12))
        return
    doc = document(costs, **args)
    if name == "missing":
        del doc["objectives"]["latency"]
    elif name == "legacy":
        del doc["regret_metric"]
    elif name == "unknown-objective":
        doc["regret_metric"] = "unknown"
    elif name == "unpaired":
        doc.update(mode="points", alternatives={name: row["quiet"] for name, row in doc["alternatives"].items()})
    yield doc


def reference(doc):
    direction = doc["objectives"]["cost"]
    feasible = {key: row for key, row in doc["alternatives"].items()
                if all(values["cost"] is not None and values["latency"] is not None
                       and values["latency"] <= doc["limits"]["latency"]["max"] for values in row.values())}
    ranking = dict(metric="cost", direction=direction, reference={}, alternatives={}, winners=[])
    if not feasible:
        return ranking
    grade = min if direction == "min" else max
    best = {name: grade(Fraction(option[name]["cost"]) for option in feasible.values()) for name in SCENARIOS}
    ranking["reference"] = {case: dict(value=cost, alternatives=sorted(
        key for key, values in feasible.items() if Fraction(values[case]["cost"]) == cost)) for case, cost in best.items()}
    for key, option in feasible.items():
        regrets = {name: abs(Fraction(option[name]["cost"]) - estimate) for name, estimate in best.items()}
        ranking["alternatives"][key] = dict(worst=max(regrets.values()), by_scenario=regrets)
    optimum = min(row["worst"] for row in ranking["alternatives"].values())
    vectors = {key: tuple(item for case in SCENARIOS for item in (
        [Fraction(row[case]["cost"]) * (1 if direction == "min" else -1)] +
        ([row[case]["latency"]] if "latency" in doc["objectives"] else [])))
        for key, row in feasible.items()}
    ranking["winners"] = sorted(key for key, regret in ranking["alternatives"].items() if regret["worst"] == optimum
                                and not any(other != vectors[key] and all(
                                    a <= b for a, b in zip(other, vectors[key])) for other in vectors.values()))
    return ranking


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        raw = hashlib.sha256()
        count, correct, error, winners = 0, True, None, None
        for doc in fixtures(name):
            before = frontier({key: value for key, value in doc.items() if key != "regret_metric"})
            raw.update(as_json(before).encode())
            count += 1
            try:
                with localcontext() as context:
                    context.prec = 6
                    actual = frontier(doc)
            except ValueError as problem:
                error, correct = str(problem), False
                continue
            regret = actual.pop("regret", None)
            correct &= before == actual and (regret is None if name == "legacy" else
                                             regret is not None and regret == reference(doc))
            if regret is not None and name != "seeded":
                winners = regret["winners"]
        rows[name] = dict(raw=raw.hexdigest(), fixtures=count, correct=correct, error=error, winners=winners)
    return rows


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"] and row["fixtures"] == (50 if key == "seeded" else 1)
               and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                    row["correct"] is True and row["winners"] == contract["winners"].get(key))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
