"""Test whether a worker pool can preserve default gather error behavior."""

import asyncio
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_bounded_async_tasks import gather_with_semaphore, workers_from_iterator
from engine.data import as_json

SUITE = "async-worker-failure-contract-transfer"
PROTOCOL = "rsi/async-failure-contract-protocol-v1.json"
HARNESS = "benchmarks/rsi_async_failure_contract.py"
INPUTS = ("benchmarks/rsi_bounded_async_tasks.py",)


class FixtureFailure(Exception):
    pass


async def exercise(strategy, fixture, jobs, limit):
    entered = set()
    effects = set()
    cancelled = set()
    ready, succeed, fail = asyncio.Event(), asyncio.Event(), asyncio.Event()
    failed_item = fixture.get("failed_item")
    readiness = limit + (failed_item or 0)

    async def operation(index):
        entered.add(index)
        if len(entered) >= readiness:
            ready.set()
        try:
            if index == failed_item:
                await fail.wait()
                raise FixtureFailure()
            if failed_item is None or index > failed_item:
                await succeed.wait()
            effects.add(index)
            return index * 11
        except asyncio.CancelledError:
            cancelled.add(index)
            raise

    worker = asyncio.create_task(strategy(jobs, limit, operation))
    status, output, kinds = "result", None, []
    async with asyncio.timeout(5):
        await ready.wait()
        if failed_item is not None:
            fail.set()
        elif fixture.get("cancel", False):
            worker.cancel()
        else:
            succeed.set()
        try:
            output = await worker
        except asyncio.CancelledError:
            status = "cancelled"
        except Exception as problem:
            status = type(problem).__name__
            kinds = [type(error).__name__ for error in problem.exceptions] if isinstance(problem, ExceptionGroup) else [status]

        # Keep the test loop alive. A gather error can reach the caller before siblings finish.
        siblings = asyncio.all_tasks() - {asyncio.current_task(), worker}
        pending = len(siblings)
        succeed.set()
        if siblings:
            await asyncio.gather(*siblings, return_exceptions=True)
        remaining = len(asyncio.all_tasks() - {asyncio.current_task()})
    return dict(status=status, leaf_types=kinds, entered=sorted(entered), effects=sorted(effects), cancelled=sorted(cancelled),
                pending_after_return=pending, remaining=remaining, output=sha256(as_json(output).encode()).hexdigest())


def measure(contract):
    arms = {"gather": gather_with_semaphore, "workers": workers_from_iterator}
    return {name: {label: asyncio.run(exercise(strategy, fixture, contract["jobs"], contract["limit"]))
                   for label, strategy in arms.items()} for name, fixture in contract["fixtures"].items()}


def compare(rows, baseline, contract):
    if not (rows == baseline and all(
            all(arm["remaining"] == 0 for arm in row.values()) for row in rows.values())
            and all(rows[name]["gather"] == rows[name]["workers"] for name in contract["controls"])
            and all(rows[name]["gather"]["status"] == "FixtureFailure"
                    and len(rows[name]["gather"]["effects"]) == contract["jobs"] - 1 for name in contract["failure"])):
        raise ValueError("matched async behavior controls did not hold")
    return all(rows[name]["gather"] == rows[name]["workers"] for name in contract["failure"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
