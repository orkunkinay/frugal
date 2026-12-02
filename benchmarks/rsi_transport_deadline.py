"""Measure a deadline check at the request hook when cancellation is insufficient."""

import asyncio
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks import rsi_model_operation_deadline as replay
from benchmarks.fixtures.model_attempt_cap import AttemptBoundary
from benchmarks.fixtures.model_operation_deadline import attempt_scope
from benchmarks.frozen_checked import run

SUITE = "monotonic-model-transport-deadline"
PROTOCOL = "rsi/transport-deadline-protocol-v1.json"
HARNESS = "benchmarks/rsi_transport_deadline.py"
INPUTS = ("benchmarks/fixtures/model_attempt_cap.py", "benchmarks/fixtures/model_operation_deadline.py",
          "benchmarks/rsi_model_operation_deadline.py")
DIRECT = {"past-before-callback", "shortened-before-callback", "extended", "unbounded"}


async def challenge(name, boundary_cls, scope):
    clock = asyncio.get_running_loop()
    boundary = boundary_cls()
    when = None if name == "unbounded" else clock.time() + 30
    if name == "past-before-callback":
        when = clock.time() - 1

    async with scope(boundary, 1, when) as timer:
        if name == "shortened-before-callback":
            timer.reschedule(clock.time() - 1)
        if name == "extended":
            timer.reschedule(clock.time() + 60)
        try:
            await boundary.authorize(None)
        except boundary.denial:
            return "denied"
        return "authorized"


def observe(name, boundary_cls, scope):
    if name in DIRECT:
        return asyncio.run(challenge(name, boundary_cls, scope))
    with patch.object(replay, "AttemptBoundary", boundary_cls):
        return asyncio.run(asyncio.wait_for(replay.observe(name, scope), timeout=10))


def measure(contract):
    try:
        versions = {name: version(name) for name in contract["versions"]}
    except PackageNotFoundError:
        raise ValueError("install the reviewed optional SDK versions for this experiment") from None
    if versions != contract["versions"]:
        raise ValueError("install the reviewed optional SDK versions for this experiment")
    try:
        from benchmarks.fixtures.deadline_attempt_hook import DeadlineAttemptBoundary
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.deadline_attempt_hook":
            raise
        DeadlineAttemptBoundary = None

    return {
        name: dict(baseline=observe(name, AttemptBoundary, attempt_scope),
                   guarded=observe(name, DeadlineAttemptBoundary, DeadlineAttemptBoundary.scope_with_deadline)
                   if DeadlineAttemptBoundary is not None else None)
        for name in contract["scenarios"]
    }


def compare(rows, baseline, contract):
    return (all(before["guarded"] is None and rows[name]["baseline"] == before["baseline"]
                for name, before in baseline.items())
            and all(rows[name]["guarded"] == target for name, target in contract["changed"].items())
            and all(rows[name]["guarded"] == rows[name]["baseline"] for name in contract["unchanged"])
            and rows["swallowed-cancel"]["baseline"]["physical"]["primary"] == 2
            and all(rows[name]["baseline"] == "authorized"
                    for name in ("past-before-callback", "shortened-before-callback")))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
