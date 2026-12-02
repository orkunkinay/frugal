"""Evaluate whether a calibrated sharing policy survives timing and routing changes."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_coalescing_wait import oracle
from engine.coalescing import replay_coalescing

SUITE = "transferable-coalescing-wait"
PROTOCOL = "rsi/coalescing-transfer-protocol-v1.json"
HARNESS = "benchmarks/rsi_coalescing_transfer.py"
ORACLE = "benchmarks/rsi_coalescing_wait.py"


def burst(starts, first, rest):
    return [[1, 120, start, first if index == 0 else rest] for index, start in enumerate(starts)]


def fixture(name):
    calibration = burst(range(12), 40, 40)
    holdout = burst(range(10, 22), 40, 40)
    allowance = 0
    workers = None
    if name == "leader-slows":
        allowance, holdout = 10, burst(range(12), 90, 4)
    elif name == "followers-faster":
        allowance, holdout = 5, burst(range(12), 40, 2)
    elif name == "changed-burst":
        allowance = 4
        calibration, holdout = burst(range(0, 40, 10), 40, 40), burst([0] * 4, 40, 10)
    elif name == "disjoint":
        allowance = 5
        calibration = holdout = burst(range(0, 50, 10), 5, 5)
    elif name == "worker-fragmentation":
        workers = [index % 4 for index in range(len(holdout))]
    elif name == "nonzero-safe":
        allowance = 12
        calibration, holdout = burst([0, 5, 10], 20, 2), burst([0, 7, 11], 19, 3)
    elif name == "new-overlap":
        allowance = 15
        calibration, holdout = burst([0, 10, 20], 200, 5), burst([0, 4, 8], 15, 15)
    held = dict(version=1, requests=holdout)
    if workers is not None:
        held["worker_ids"] = workers
    return dict(version=1, requests=calibration, max_extra_latency_ms=allowance), held


def fixed(held, wait):
    report = replay_coalescing(dict(held, wait_budget_ms=wait))
    given = report.get("worker_local", report)["bounded_wait"]
    rows = held["requests"]
    if "worker_ids" in held:
        rows = [[(worker, key), size, start, duration]
                for worker, (key, size, start, duration) in zip(held["worker_ids"], rows, strict=True)]
    ideal = oracle(rows, wait)
    return dict(origins=given["origin_requests"], extra=given["max_extra_latency_ms"],
                fallbacks=given["fallback_requests"]), given == ideal


def measure(contract):
    results = {}
    for name in contract["scenarios"]:
        setup, holdout = fixture(name)
        limit = setup["max_extra_latency_ms"]
        calibrated = replay_coalescing(setup)["latency_constrained"]
        wait = calibrated["wait_budget_ms"]
        control, safe = fixed(holdout, limit)
        candidate, verified = (dict(origins=len(holdout["requests"]), extra=0, fallbacks=0), True
                               ) if wait is None else fixed(holdout, wait)
        results[name] = dict(limit=limit, selected_wait=wait, calibration_origins=calibrated["origin_requests"],
                             standalone=len(holdout["requests"]), control=control, candidate=candidate,
                             verified=verified and safe)
    return results


def compare(rows, baseline, contract):
    return (all(row["verified"] is True and row["control"] == baseline[key]["control"]
                and row["control"]["extra"] <= row["limit"] and row["candidate"]["extra"] <= row["limit"]
                and row["candidate"]["origins"] <= row["control"]["origins"] for key, row in rows.items())
            and sum(row["candidate"]["origins"] < row["control"]["origins"] for row in rows.values())
            >= contract["minimum_better"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(ORACLE,))
