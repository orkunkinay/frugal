"""Verify architecture trade-offs under bounded uncertainty."""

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

PROTOCOL = "rsi/interval-frontier-protocol-v1.json"
HARNESS = "benchmarks/rsi_interval_frontier.py"


def interval(low, high):
    return {"low": low, "high": high}


def fixture(name):
    document = dict(version=1, mode="intervals", objectives={"cost": "min"},
                    alternatives={"a": {"cost": interval(19, 27)}, "b": {"cost": interval(20, 25)}})
    rows = document["alternatives"]
    if name == "point-equivalence":
        document.pop("mode")
        document["objectives"]["latency"] = "min"
        rows.update(a={"cost": 20, "latency": 40}, b={"cost": 21, "latency": 10},
                    c={"cost": 21, "latency": 42})
    elif name == "disjoint":
        rows["a"]["cost"] = interval(12, 18)
    elif name == "touching":
        rows["a"]["cost"] = interval(12, 20)
    elif name in {"straddled-limit", "contradictory-limits"}:
        document["limits"] = {"cost": {"max": 25} if name == "straddled-limit" else {"min": 27, "max": 25}}
        rows["c"] = {"cost": interval(26, 31)}
    elif name == "missing-metric":
        document["limits"] = {"latency": {"max": 100}}
        rows["a"]["latency"] = 40
        rows["c"] = {"cost": None, "latency": 20}
    elif name == "mixed-direction":
        document["objectives"]["availability"] = "max"
        rows.update(a={"cost": interval(12, 18), "availability": interval(97, 98)},
                    b={"cost": interval(20, 25), "availability": interval(95, 96)},
                    c={"cost": interval(20, 22), "availability": interval(99, 100)})
    elif name == "reversed-range":
        rows["a"]["cost"] = interval(20, 19)
    return document


def expected(name):
    if name in {"reversed-range", "contradictory-limits"}:
        return {"invalid": True}
    if name == "point-equivalence":
        return dict(version=1, feasible=["a", "b", "c"], efficient=["a", "b"], excluded={})
    result = dict(version=1, feasible=["a", "b"], efficient=["a", "b"], excluded={}, uncertain={})
    if name == "disjoint":
        result["efficient"] = ["a"]
    if name == "straddled-limit":
        result.update(feasible=["b"], efficient=["b"], uncertain={"a": ["cost"]}, excluded={"c": ["cost"]})
    if name == "missing-metric":
        result.update(feasible=["a"], efficient=["a"], uncertain={"b": ["latency"]}, excluded={"c": ["cost"]})
    if name == "mixed-direction":
        result.update(feasible=["a", "b", "c"], efficient=["a", "c"])
    return result


def evaluate(name):
    try:
        return frontier(fixture(name))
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
    names = load(ROOT / PROTOCOL)["suites"]["interval-frontier"]["scenarios"]
    started = perf_counter()
    rows = {name: dict(observed=evaluate(name), expected=expected(name)) for name in names}
    passed = None if args.baseline_only else all(row["observed"] == row["expected"] for row in rows.values())
    print(as_json(dict(version=1, suite="interval-frontier", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
