"""Count repeated optional-budget ceilings in local runtime decisions."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from runtime.governor import Governor

SUITE = "reuse-governor-pacing-limits"
PROTOCOL = "rsi/governor-pacing-reuse-protocol-v1.json"
HARNESS = "benchmarks/rsi_governor_pacing_reuse.py"
DIMENSIONS = ("requests", "transfer", "cpu", "tokens")


def uses(amount):
    return dict.fromkeys(DIMENSIONS, amount)


def rule(amount, *, priority="optional", **fields):
    return dict(cost=uses(amount), priority=priority, **fields)


def exercise(directory, name):
    choices = {"full": rule(95), "regular": rule(70), "small": rule(40), "cached": rule(2)}
    timestamps, keys = [20], ["first"]
    if name == "essential":
        choices = {"required": rule(72, priority="essential")}
    elif name == "deferred":
        choices = {"full": rule(80), "regular": rule(73), "small": rule(63)}
    elif name == "same-second":
        choices["cached"] = rule(1)
        timestamps, keys = [20] * 16, [f"job-{index}" for index in range(16)]
    elif name == "boundary":
        choices = {"full": rule(90), "regular": rule(50), "small": rule(30), "cached": rule(2)}
        timestamps, keys = [20, 21, 99, 100], ["one", "two", "three", "outside"]
    elif name == "duplicates":
        choices = {"full": rule(90), "cached": rule(2, max_in_flight=1), "empty": rule(0)}
        timestamps, keys = [20, 20], ["same", "same", "third"]
    elif name == "frozen":
        timestamps = [20, 20]
    clock = iter(timestamps)
    clock_calls = 0

    def now():
        nonlocal clock_calls
        clock_calls += 1
        return next(clock)

    config = dict(version=1, start=0, end=100, budget=uses(100), reserve=uses(20), burst=uses(8),
                  operations={"preview": choices, "essential": {"required": rule(1, priority="essential")}})
    governor = Governor(directory / f"{name}.sqlite", config, clock=now)
    if name == "frozen":
        first = governor.admit("essential", "book")
        governor.settle(first.receipt, uses(2))
    with patch.object(governor, "optional_limit", wraps=governor.optional_limit) as limit:
        requests = [("preview", key) for key in keys]
        if len(keys) == 1:
            decisions = [governor.admit(*requests[0], retry_hint=True)]
        else:
            decisions = governor.admit_batch(requests, retry_hint=True)
    with governor.transaction() as execute:
        total, external, frozen = governor.state(execute)
        stored = execute("SELECT operation, action, reserved, actual FROM frugal_admissions ORDER BY key").fetchall()
    receipts = [decision.receipt for decision in decisions if decision.receipt is not None]
    return dict(decisions=[[item.status, item.action, item.retry_at, item.receipt is not None] for item in decisions],
                receipt_unique=len(receipts) == len(set(receipts)), clock_calls=clock_calls,
                thresholds=limit.call_count, ledger=dict(total=total, external=external, frozen=frozen,
                                                       reservations=[[op, action, json.loads(cost),
                                                                      json.loads(actual) if actual else None]
                                                                     for op, action, cost, actual in stored]))


def measure(contract):
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        return {name: exercise(folder, name) for name in contract["scenarios"]}


def compare(rows, reference, contract):
    return all(row == dict(reference[name], thresholds=contract["threshold_calls"][name][1])
               and reference[name]["thresholds"] == contract["threshold_calls"][name][0]
               and row["receipt_unique"] and row["clock_calls"] == contract["clock_calls"][name]
               and (name not in contract["decisions"] or row["decisions"] == contract["decisions"][name])
               for name, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
