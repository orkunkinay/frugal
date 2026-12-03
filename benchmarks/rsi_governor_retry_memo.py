"""Measure retry-hint reuse when the locked admission ledger has not changed."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_governor_pacing_reuse import rule, uses
from runtime.governor import Governor

SUITE = "reuse-unchanged-ledger-retry-hints"
PROTOCOL = "rsi/governor-retry-memo-protocol-v1.json"
HARNESS = "benchmarks/rsi_governor_retry_memo.py"
INPUTS = ("benchmarks/rsi_governor_pacing_reuse.py",)


def measure_case(directory, name):
    choices = {"full": rule(80), "regular": rule(73), "small": rule(63)}
    timestamps = [20] * 16
    requests = [("preview", f"job-{index}") for index in range(16)]
    booking = 4
    if name == "changes-time":
        timestamps, requests = [20, 40, 60], requests[:3]
    elif name in ("reservation-invalidates", "zero-reservation-keeps", "duplicate"):
        booking = 0 if name == "zero-reservation-keeps" else 4
        timestamps = [20] * 3
        requests = [("preview", "one"), ("book", "booked"), ("preview", "two")]
    elif name in ("mixed-eligibility", "disabled"):
        timestamps, requests = [20] * 2, requests[:2]
        if name == "mixed-eligibility":
            choices["emergency"] = rule(120, priority="essential")
    elif name == "separate-transactions":
        timestamps, requests = [20] * 2, requests[:2]
    elif name == "none-cached":
        choices = {"full": rule(110), "regular": rule(100), "small": rule(90)}
        timestamps, requests = [20] * 4, requests[:4]
    clock = iter(timestamps)
    calls = 0

    def now():
        nonlocal calls
        calls += 1
        return next(clock)

    config = dict(version=1, start=0, end=100, budget=uses(100), reserve=uses(20), burst=uses(8),
                  operations={"preview": choices, "book": {"keep": rule(booking, priority="essential")}})
    governor = Governor(directory / f"{name}.sqlite", config, clock=now)
    if name == "duplicate":
        initial = governor.admit("book", "booked")
        if initial.status != "admitted":
            raise ValueError("duplicate fixture must start with an owned reservation")
    with patch.object(governor, "paced_retry_at", wraps=governor.paced_retry_at) as retries:
        if name == "separate-transactions":
            result = [governor.admit(*requests[0], retry_hint=True)]
            governor.update_external(uses(4))
            result.append(governor.admit(*requests[1], retry_hint=True))
        else:
            result = governor.admit_batch(requests, retry_hint=name != "disabled")
    with governor.transaction() as execute:
        total, external, frozen = governor.state(execute)
        reservations = execute("SELECT operation, action, reserved, actual FROM frugal_admissions ORDER BY key").fetchall()
    return dict(retry_reads=retries.call_count, clocks=calls,
                decisions=[[item.status, item.action, item.retry_at, item.receipt is not None] for item in result],
                ledger=[total, external, frozen, [list(row) for row in reservations]])


def measure(contract):
    with TemporaryDirectory() as directory:
        path = Path(directory)
        return {name: measure_case(path, name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return all(
        row == dict(baseline[name], retry_reads=expected["calls"][1])
        and baseline[name]["retry_reads"] == expected["calls"][0]
        and [decision[0] for decision in row["decisions"]] == expected["statuses"]
        and [decision[2] for decision in row["decisions"]] == expected["hints"]
        and row["clocks"] == expected["clock_reads"]
        for name, expected in contract["expected"].items() for row in (rows[name],)
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
