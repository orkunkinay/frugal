"""Verify the optional influence report against full independent recomputation."""

import hashlib
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_scenario_regret import document, fixtures as base_fixtures, reference
from engine.data import as_json
from engine.policy import frontier

SUITE = "scenario-regret-dependence"
PROTOCOL = "rsi/regret-dependence-protocol-v1.json"
HARNESS = "benchmarks/rsi_regret_dependence.py"
INPUTS = ("benchmarks/rsi_scenario_regret.py",)


def fixtures(name):
    if name in {"revived", "shared-dominators"}:
        rows = {"direct": [(1, 4), (2, 4)], "cold": [(2, 5), (3, 5)], "peak": [(4, 4), (1, 4)]}
        if name == "shared-dominators":
            rows["second"] = [(2, 4), (2, 4)]
        yield dict(document(rows), regret_sensitivity=True)
    elif name == "wide":
        random = Random(836)
        rows = {f"a{i}": [(random.randrange(2000), random.randrange(1, 100)) for _ in range(2)]
                for i in range(200)}
        yield dict(document(rows), regret_sensitivity=True)
    elif name in {"disabled", "without-metric", "bad-flag"}:
        doc = next(base_fixtures("balanced"))
        if name == "without-metric":
            del doc["regret_metric"]
        doc["regret_sensitivity"] = {"disabled": False, "without-metric": True, "bad-flag": "yes"}[name]
        yield doc
    else:
        for doc in base_fixtures(name):
            yield dict(doc, regret_sensitivity=True)


def independent(doc, old):
    raw = reference(doc)
    by_scenario, by_reference = {}, {}
    for omitted in doc["scenarios"]:
        worst = {name: max(n for case, n in raw["alternatives"][name]["by_scenario"].items() if case != omitted)
                 for name in old["efficient"]}
        optimum = min(worst.values(), default=None)
        by_scenario[omitted] = sorted(name for name, value in worst.items() if value == optimum)
    anchors = {row["alternatives"][0] for row in raw["reference"].values() if len(row["alternatives"]) == 1}
    for omitted in anchors:
        revised = {name: values for name, values in doc["alternatives"].items() if name != omitted}
        by_reference[omitted] = reference(dict(doc, alternatives=revised))["winners"]
    return dict(scenarios_without=by_scenario, reference_options_without=by_reference)


def target(name, report):
    scenarios = report["scenarios_without"]
    options = report["reference_options_without"]
    if name == "new-reference":
        return [None, None, options.get("extreme"), None]
    if name == "revived":
        return [None, None, options.get("direct"), None]
    return [scenarios.get("quiet"), scenarios.get("busy"), options.get("direct"), options.get("cache")]


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        digest = hashlib.sha256()
        count, correct, observed, error = 0, True, None, None
        for doc in fixtures(name):
            before = frontier({key: value for key, value in doc.items() if key != "regret_sensitivity"})
            digest.update(as_json(before).encode())
            count += 1
            try:
                report = frontier(doc)
            except ValueError as problem:
                correct, error = False, str(problem)
                continue
            sensitivity = report.get("regret", {}).pop("sensitivity", None)
            correct &= before == report and (sensitivity is None if name == "disabled" else
                                             sensitivity is not None and sensitivity == independent(doc, before))
            if sensitivity is not None and name in contract["targets"]:
                observed = target(name, sensitivity)
        rows[name] = dict(raw=digest.hexdigest(), fixtures=count, correct=correct, error=error, target=observed)
    return rows


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"] and row["fixtures"] == (50 if key == "seeded" else 1)
               and (row["error"] == contract["errors"][key] if key in contract["errors"] else row["correct"] is True
                    and row["target"] == contract["targets"].get(key)) for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
