"""Compare architectural options under the same observed or assumed traffic cases."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.policy import frontier

PROTOCOL = "rsi/paired-frontier-protocol-v1.json"
HARNESS = "benchmarks/rsi_paired_frontier.py"


def fixture(name):
    a = {"quiet": {"cost": 8, "latency": 20, "requests": 100},
         "burst": {"cost": 80, "latency": 55, "requests": 1000}}
    b = {"quiet": {"cost": 9, "latency": 30, "requests": 100},
         "burst": {"cost": 100, "latency": 70, "requests": 1000}}
    if name == "real-tradeoff":
        b["burst"]["latency"] = 40
    if name == "hidden-stress":
        a["burst"]["latency"] = 120
    if name == "unknown-stress":
        a["burst"].pop("latency")
    if name == "unequal-demand":
        b["burst"]["requests"] = 750
    if name == "missing-scenario":
        b.pop("burst")
    if name == "unmeasured-demand":
        a["quiet"].pop("requests")
    if name == "reordered":
        a = dict(reversed(list(a.items())))
    objectives = {"cost": "min"} if name in {"hidden-stress", "unknown-stress"} else {"cost": "min", "latency": "min"}
    return dict(version=1, mode="paired-scenarios", objectives=objectives, limits={"latency": {"max": 100}},
                scenarios=["quiet", "burst"], match=["requests"], alternatives={"a": a, "b": b})


def unpaired(document):
    """Build the independent ranges that were previously the available choice."""
    rows = {}
    for name, cases in document["alternatives"].items():
        row = {}
        for metric in document["objectives"].keys() | document["limits"].keys():
            values = [case.get(metric) for case in cases.values()]
            row[metric] = {"low": min(values), "high": max(values)} if None not in values else None
        rows[name] = row
    return frontier(dict(mode="intervals", version=1, objectives=document["objectives"],
                         limits=document["limits"], alternatives=rows))


def expected(name):
    if name in {"unequal-demand", "missing-scenario", "unmeasured-demand"}:
        return {"invalid": True}
    result = dict(version=1, feasible=["a", "b"], efficient=["a"], excluded={}, uncertain={})
    if name == "real-tradeoff":
        result["efficient"] = ["a", "b"]
    if name == "hidden-stress":
        result.update(feasible=["b"], efficient=["b"], excluded={"a": ["burst/latency"]})
    if name == "unknown-stress":
        result.update(feasible=["b"], efficient=["b"], uncertain={"a": ["burst/latency"]})
    return result


def evaluate(document):
    try:
        return frontier(document)
    except ValueError:
        return {"invalid": True}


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
    names = load(ROOT / PROTOCOL)["suites"]["paired-scenario-frontier"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        document = fixture(name)
        rows[name] = dict(expected=expected(name), without_pairing=unpaired(document),
                          observed=None if args.baseline_only else evaluate(document))
    passed = None if args.baseline_only else all(row["observed"] == row["expected"] for row in rows.values())
    print(as_json(dict(version=1, suite="paired-scenario-frontier", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
