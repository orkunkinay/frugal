"""Measure unnecessary quotes outside the monetary policy's chosen scenario."""

import argparse
from copy import deepcopy
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.cost import quote
from engine.data import as_json, load
from scripts import frugal

SUITE = "selected-policy-scenario"
PROTOCOL = "rsi/selected-scenario-protocol-v1.json"
HARNESS = "benchmarks/rsi_selected_scenario.py"


def fixture(name):
    count = 20 if name in {"wide-policy", "full-estimate"} else 0 if name == "single-policy" else 3
    workload = dict(version=1, scope="fixture", workload="visits", currency="USD", coverage="complete",
                    accounts={"app": "tariff"}, variables={
                        "visits": dict(value=4, source="fixture", evidence="assumed")},
                    terms=[dict(meter="app/reads", unit="count", source="fixture", expression="visits")],
                    scenarios={f"case-{i}": {"visits": i + 10} for i in range(count)})
    baseline = deepcopy(workload)
    policy = dict(version=1, scope="fixture", workload="visits", constraints=[
        dict(id="cap", metric="cost", unit="USD", op="max_increase", limit=2)])
    tariff = dict(currency="USD", fixed=1, retrieved="2026-11-30", sources=["fixture"],
                  meters={"reads": dict(unit="count", included=5,
                                        tiers=[dict(up_to=10, price=".5"), dict(up_to=None, price=1)])})
    scenario = "expected"
    if name in {"wide-policy", "named-policy", "unknown-usage"}:
        scenario = f"case-{count - 1}"
        workload["scenarios"][scenario]["visits"] = None if name == "unknown-usage" else 30
    if name == "unknown-scenario":
        scenario = "missing"
    if name == "invalid-unselected":
        workload["terms"][0]["expression"] = "10 / visits"
        workload["scenarios"]["case-0"]["visits"] = 0
    if name == "aggregate-overflow":
        workload["terms"] *= 2
        workload["scenarios"]["case-0"]["visits"] = "1e30"
    if name == "invalid-price":
        tariff["meters"]["reads"]["tiers"] = []
    if name == "unpriced-policy":
        policy["constraints"][0].update(metric="app/reads", unit="count")
    return workload, baseline, policy, {"tariff": tariff}, scenario


def run(name):
    model, baseline, policy, profiles, scenario = fixture(name)
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        paths = {key: folder / (key + ".json") for key in ("candidate", "baseline", "policy")}
        for key, doc in zip(paths, (model, baseline, policy)):
            paths[key].write_text(as_json(doc))
        argv = ["estimate", str(paths["candidate"])] if name == "full-estimate" else [
            "check", str(paths["policy"]), str(paths["candidate"]), "--baseline", str(paths["baseline"]),
            "--scenario", scenario, "--kind", "projected"]
        args = frugal.cli().parse_args([*argv, "--as-of", "2026-11-30"])
        with patch("scripts.frugal.pricing_profiles", return_value=profiles), patch("engine.model.quote", wraps=quote) as calls:
            try:
                result, code = frugal.run(args)
            except KeyError:
                result, code = {"error": "missing selection"}, 2
            except ValueError as error:
                result, code = {"error": str(error)}, 2
    return dict(quotes=calls.call_count, code=code, digest=hashlib.sha256(as_json(result).encode()).hexdigest())


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(frozen)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    rows = {name: run(name) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["quotes"] == contract["quotes"][name]
                     and all(row[field] == baseline[name][field] for field in ("code", "digest"))
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
