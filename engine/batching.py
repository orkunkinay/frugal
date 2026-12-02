"""Replay FIFO batch formation with an independent wait limit for each ready job."""

from collections import Counter
from itertools import islice

from .data import versioned

MAX_JOBS = 20000
MAX_MILLISECONDS = 10**12
MAX_BATCH_SIZE = 32


def batch_schedule(jobs, cap, *, allow_wait):
    """Yield each maximal feasible FIFO group and its timer or capacity dispatch time."""
    start = 0
    while start < len(jobs):
        first, deadline = jobs[start]
        cutoff = deadline if allow_wait else first
        stop = start + 1
        while stop < len(jobs) and stop - start < cap and jobs[stop][0] <= cutoff:
            arrival, deadline = jobs[stop]
            cutoff = min(cutoff, deadline if allow_wait else arrival)
            stop += 1
        dispatch = jobs[stop - 1][0] if stop - start == cap else cutoff
        yield start, stop, dispatch
        start = stop


def summarize_batches(jobs, cap, *, allow_wait):
    sizes = Counter()
    waits = []
    for start, stop, dispatch in batch_schedule(jobs, cap, allow_wait=allow_wait):
        sizes[stop - start] += 1
        waits.extend(dispatch - jobs[index][0] for index in range(start, stop))
    waits.sort()
    percentile_rank = (len(waits) * 95 + 99) // 100
    return dict(groups=sum(sizes.values()), largest_group=max(sizes, default=0), size_counts=dict(sizes),
                max_wait_ms=waits[-1] if waits else 0, p95_wait_ms=waits[percentile_rank - 1] if waits else 0,
                total_wait_ms=sum(waits))


def clipped_waits(jobs, maximum):
    return [(ready, min(deadline, ready + maximum)) for ready, deadline in jobs]


def target_replay(jobs, cap, wanted, immediate, delayed):
    target = dict(groups=wanted, status="unreachable", minimum_wait_ms=None, replay=None)
    if delayed["groups"] > wanted:
        return target
    if immediate["groups"] <= wanted:
        return dict(target, status="reachable", minimum_wait_ms=0, replay=immediate)

    low, high = 1, max(deadline - ready for ready, deadline in jobs)
    while low < high:
        middle = (low + high) // 2
        schedule = batch_schedule(clipped_waits(jobs, middle), cap, allow_wait=True)
        if sum(1 for _ in islice(schedule, wanted + 1)) <= wanted:
            high = middle
        else:
            low = middle + 1
    selected = summarize_batches(clipped_waits(jobs, low), cap, allow_wait=True)
    return dict(target, status="reachable", minimum_wait_ms=low, replay=selected)


def replay_batches(document):
    """Compare immediate handoff with bounded wait on one matched job trace."""
    versioned(document)
    required = {"version", "batch_size", "jobs"}
    if not required <= document.keys() <= required | {"target_groups"}:
        raise ValueError("batch replay requires batch size and ready job trace")
    wanted = document.get("target_groups")
    if "target_groups" in document and (type(wanted) is not int or not 0 <= wanted <= MAX_JOBS):
        raise ValueError("target groups must be a whole number from 0 to 20,000")
    cap = document["batch_size"]
    if type(cap) is not int or not 1 <= cap <= MAX_BATCH_SIZE:
        raise ValueError("batch size must be a whole number from 1 to 32")
    raw = document["jobs"]
    if not isinstance(raw, list) or len(raw) > MAX_JOBS:
        raise ValueError("replay at most 20,000 ready jobs")
    jobs = []
    previous = 0
    for item in raw:
        if not isinstance(item, list) or len(item) != 2:
            raise ValueError("each job requires a ready time and maximum wait")
        arrival, wait = item
        if type(arrival) is not int or not previous <= arrival <= MAX_MILLISECONDS:
            raise ValueError("job ready times must be nondecreasing elapsed milliseconds")
        if type(wait) is not int or not 0 <= wait <= MAX_MILLISECONDS:
            raise ValueError("job wait must be a bounded whole number of milliseconds")
        jobs.append((arrival, arrival + wait))
        previous = arrival
    immediate = summarize_batches(jobs, cap, allow_wait=False)
    delayed = summarize_batches(jobs, cap, allow_wait=True)
    result = dict(version=1, kind="simulation", jobs=len(jobs), batch_size=cap, immediate=immediate,
                  deadline_aware=delayed, groups_avoided=immediate["groups"] - delayed["groups"])
    if wanted is not None:
        result["target"] = target_replay(jobs, cap, wanted, immediate, delayed)
    return result
