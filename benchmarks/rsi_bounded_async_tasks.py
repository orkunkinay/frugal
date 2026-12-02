"""Compare task creation under an equal active asyncio concurrency limit."""

import asyncio
import gc
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json

SUITE = "bounded-async-task-footprint"
PROTOCOL = "rsi/async-task-footprint-protocol-v1.json"
HARNESS = "benchmarks/rsi_bounded_async_tasks.py"


async def gather_with_semaphore(jobs, limit, apply):
    semaphore = asyncio.Semaphore(limit)

    async def run_job(index):
        async with semaphore:
            return await apply(index)

    return await asyncio.gather(*(run_job(index) for index in range(jobs)))


async def workers_from_iterator(jobs, limit, apply):
    queue = iter(range(jobs))
    results = [None] * jobs

    async def worker():
        for index in queue:
            results[index] = await apply(index)

    async with asyncio.TaskGroup() as group:
        for _ in range(min(jobs, limit)):
            group.create_task(worker())
    return results


async def replay(strategy, jobs, limit, *, fail_every, cancel, sample_tasks):
    ready, release = asyncio.Event(), asyncio.Event()
    active = peak = entered = completed = failed = 0
    workers = min(jobs, limit)
    if not workers:
        ready.set()

    async def operation(index):
        nonlocal active, peak, entered, completed, failed
        active += 1
        entered += 1
        peak = max(peak, active)
        if active == workers:
            ready.set()
        try:
            await release.wait()
            await asyncio.sleep(0)
            completed += 1
            if fail_every and not index % fail_every:
                failed += 1
                raise LookupError("simulated item failure")
            return index * 31
        finally:
            active -= 1

    async def apply(index):
        try:
            return await operation(index)
        except LookupError:
            return ["failed", index]

    task = asyncio.create_task(strategy(jobs, limit, apply))
    async with asyncio.timeout(10):
        await ready.wait()
        if sample_tasks:
            supervisor = asyncio.current_task()
            pending = sum(item is not task and item is not supervisor for item in asyncio.all_tasks())
        else:
            pending = None
        if cancel:
            task.cancel()
        else:
            release.set()
        cancelled = False
        try:
            output = await task
        except asyncio.CancelledError:
            output, cancelled = None, True
        await asyncio.sleep(0)
    remaining = len(asyncio.all_tasks()) - 1 if sample_tasks else None
    return dict(pending=pending, active_peak=peak, started=entered, completed=completed, failed=failed,
                active_after=active, tasks_after=remaining, cancelled=cancelled,
                output=sha256(as_json(output).encode()).hexdigest())


def trial(strategy, fixture, samples):
    options = dict(fail_every=fixture.get("fail_every", 0), cancel=fixture.get("cancel", False))
    args = strategy, fixture["jobs"], fixture["limit"]

    async def run_once(sample):
        return await replay(*args, **options, sample_tasks=sample)

    counts = asyncio.run(run_once(True))
    times = []
    memory = []
    for _ in range(samples):
        started = perf_counter_ns()
        asyncio.run(run_once(False))
        times.append(perf_counter_ns() - started)
        gc.collect()
        tracemalloc.start()
        try:
            asyncio.run(run_once(False))
            memory.append(tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()
    return dict(counts=counts, median_ns=median(times), median_bytes=median(memory),
                time_samples=len(times), memory_samples=len(memory))


def measure(contract):
    arms = {"gather": gather_with_semaphore, "workers": workers_from_iterator}
    return {name: {label: trial(strategy, fixture, contract["repetitions"]) for label, strategy in arms.items()}
            for name, fixture in contract["fixtures"].items()}


def compare(rows, baseline, contract):
    for key, variants in rows.items():
        fixture = contract["fixtures"][key]
        old, new = (variants[label]["counts"] for label in ("gather", "workers"))
        expected = fixture["expected"]
        if not (old["pending"] == fixture["jobs"] and new["pending"] == min(fixture["jobs"], fixture["limit"])
                and all(old[field] == new[field] == value for field, value in expected.items())
                and old["output"] == new["output"] and all(
                    row["counts"] == baseline[key][label]["counts"] and row["median_ns"] > 0 and row["median_bytes"] > 0
                    and row["time_samples"] == row["memory_samples"] == contract["repetitions"] for label, row in variants.items())):
            return False
    large = rows["stress"]
    return 100 * large["workers"]["median_bytes"] <= contract["memory_percent"] * large["gather"]["median_bytes"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
