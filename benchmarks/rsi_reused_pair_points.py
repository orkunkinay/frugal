"""Measure repeated equation evaluation across declared pair corners."""

import argparse
import hashlib
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter, perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.cost import quote
from engine.data import as_json, load
from engine.model import expression, simulate

SUITE = "reuse-paired-evaluation-points"
PROTOCOL = "rsi/reused-paired-points-protocol-v1.json"
HARNESS = "benchmarks/rsi_reused_pair_points.py"


def fixture(name):
    variables = {key: dict(value=2, sensitivity=[2, 3], evidence="assumed", source="fixture") for key in ("a", "b")}
    workload = dict(version=1, scope="fixture", coverage="complete", currency="USD", accounts={"app": "tariff"},
                    variables=variables, interaction_pairs=[["a", "b"]],
                    terms=[dict(meter="app/reads", unit="count", expression="a * b", source="fixture")])
    if name == "ordinary":
        del workload["interaction_pairs"]
    if name in {"ordinary", "interior"}:
        for row in variables.values():
            row["sensitivity"] = [1, 3]
    if name == "shared":
        for index in range(7):
            key = f"extra_{index}"
            variables[key] = dict(variables["b"])
            workload["interaction_pairs"].append(["a", key])
        workload["terms"][0]["expression"] = "a * (" + " + ".join(key for key in variables if key != "a") + ")"
    if name == "flat":
        variables["a"]["sensitivity"] = [2, 2]
        variables["b"]["sensitivity"] = [1, 3]
    if name == "scaled-decimal":
        variables["a"].update(value="2.00", sensitivity=["2.0", "3"])
        variables["b"].update(value="2", sensitivity=["2", "3"])
    if name == "unknown":
        variables["z"] = dict(value=None, evidence="assumed", source="fixture")
        workload["terms"][0]["expression"] = "a * b * z"
    if name == "named":
        workload["scenarios"] = {"cool": {"a": 2, "b": 2}, "hot": {"a": 3, "b": 3}, "edge": {"a": 3, "b": 2}}
    tariff = {"tariff": dict(currency="USD", retrieved="2026-11-30", fixed=1, sources=["fixture"],
                            meters={"reads": dict(unit="count", tiers=[dict(up_to=None, price=2)])})}
    return workload, tariff, "2027-12-01" if name == "stale" else "2026-11-30"


def measure(name):
    arguments = fixture(name)
    options = {"sensitivity": name != "disabled"}
    evaluations = 0

    def count_compile(*args, **kwargs):
        compiled = expression(*args, **kwargs)

        def counted(environment):
            nonlocal evaluations
            evaluations += 1
            return compiled(environment)

        return counted

    with (patch("engine.model.expression", side_effect=count_compile),
          patch("engine.model.quote", wraps=quote) as calls):
        result = simulate(*arguments, **options)
    digest = hashlib.sha256(as_json(result).encode()).hexdigest()
    independent = True
    if name == "named":
        result["scenarios"]["hot"]["usage"]["app/reads"]["value"] = "changed"
        independent = all(result["scenarios"][name]["usage"]["app/reads"]["value"] != "changed"
                          for name in ("expected", "cool", "edge"))
    samples = []
    for _ in range(9):
        started = perf_counter_ns()
        simulate(*arguments, **options)
        samples.append((perf_counter_ns() - started) / 1000)
    return dict(digest=digest, independent=independent, evaluations=evaluations, quotes=calls.call_count,
                median_us=round(median(samples), 1))


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", f"{args.anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            parser.error(f"{path} differs from the frozen experiment")
        digest.update(pinned)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    rows = {name: measure(name) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["digest"] == baseline[key]["digest"] and row["independent"]
                     and row["evaluations"] <= contract["evaluation_limits"][key]
                     and row["quotes"] <= baseline[key]["quotes"] for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
