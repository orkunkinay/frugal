"""Schedule all fixed-duration jobs on one available worker."""

from bisect import bisect_left
from copy import deepcopy

from .data import identifier, versioned
from .phase_headroom import MAX_TICK, append_interval, intersect_starts, whole

MAX_JOBS = 12


def start_intervals(raw, duration):
    if not isinstance(raw, list) or len(raw) > 1024:
        raise ValueError("provide up to 1,024 inclusive start ranges per job")
    intervals = []
    for pair in raw:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("a start range requires two endpoints")
        low, high = map(whole, pair)
        if (low > high or high + duration > MAX_TICK
                or (intervals and low <= intervals[-1][1])):
            raise ValueError("start ranges must increase without overlap within the supported horizon")
        append_interval(intervals, low, high)
    return intervals


def task_set(raw):
    if not isinstance(raw, dict) or not 1 <= len(raw) <= MAX_JOBS:
        raise ValueError("provide 1–12 jobs for the serial worker")
    jobs = {}
    for name, task in raw.items():
        if not isinstance(task, dict) or task.keys() != {"duration", "guaranteed", "possible"}:
            raise ValueError("a serial job requires duration, guaranteed and possible start ranges")
        duration = whole(task["duration"])
        if not duration:
            raise ValueError("serial jobs require positive durations")
        guaranteed, possible = (start_intervals(task[key], duration) for key in ("guaranteed", "possible"))
        if intersect_starts(guaranteed, possible) != guaranteed:
            raise ValueError("guaranteed job starts must also be possible")
        jobs[identifier(name)] = (duration, guaranteed, possible)
    return jobs


def fastest_schedule(jobs, available):
    if any(not starts for _, _, starts in jobs):
        return None
    size = 1 << len(jobs)
    finish = [None] * size
    predecessor = [None] * size
    finish[0] = available

    # One earliest finish per subset suffices. It leaves at least as many
    # start choices for every remaining job as a later finish of that subset.
    for completed, ready in enumerate(finish):
        if ready is None:
            continue
        for index, (_, duration, starts) in enumerate(jobs):
            bit = 1 << index
            if completed & bit:
                continue
            window = bisect_left(starts, ready, key=lambda interval: interval[1])
            if window == len(starts):
                continue
            begins = max(ready, starts[window][0])
            ends = begins + duration
            including = completed | bit
            if finish[including] is None or ends < finish[including]:
                finish[including] = ends
                predecessor[including] = completed, index, begins

    completed = size - 1
    if finish[completed] is None:
        return None
    schedule = []
    while completed:
        previous, index, begins = predecessor[completed]
        schedule.append(dict(id=jobs[index][0], start=begins, finish=finish[completed]))
        completed = previous
    return dict(finish=finish[-1], jobs=list(reversed(schedule)))


def schedule_serial(document):
    versioned(document)
    scope = identifier(document["scope"])
    available = whole(document["available"])
    jobs = sorted(task_set(document["jobs"]).items())
    guaranteed = fastest_schedule([(key, spec[0], spec[1]) for key, spec in jobs], available)
    if all(spec[1] == spec[2] for _, spec in jobs):
        possible = deepcopy(guaranteed)
    else:
        possible = fastest_schedule([(key, spec[0], spec[2]) for key, spec in jobs], available)
    return dict(version=1, kind="projected", scope=scope, available=available,
                status="feasible" if guaranteed else "unresolved" if possible else "impossible",
                guaranteed=guaranteed, possible=possible)
