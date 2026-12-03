"""Experimental placement model with independent per-object CPU lanes."""

from collections import defaultdict
from heapq import heapify, heappop, heappush

from engine.durable_duration import interval_duration


def replay(jobs, shared, *, layout=None):
    groups = defaultdict(list)
    owners = [None if shared else key for key, *_ in jobs]
    for index, (_, arrival, _, _, _) in enumerate(jobs):
        owner = owners[index]
        lane = layout[owner] if layout is not None else owner
        groups[lane].append((arrival, index, False))
    spans = defaultdict(list)
    latencies = [0] * len(jobs)
    for events in groups.values():
        heapify(events)
        now = 0
        starts = {}
        while events:
            ready, index, replying = heappop(events)
            _, arrival, first_cpu, wait, reply_cpu = jobs[index]
            now = max(now, ready)
            if not replying:
                starts[index] = now
                now += first_cpu
                if wait:
                    heappush(events, (now + wait, index, True))
                    continue
            now += reply_cpu
            spans[owners[index]].append((starts.pop(index), now))
            latencies[index] = now - arrival
    total = sum(interval_duration((items,), items[-1][1])[0] for items in spans.values())
    return dict(active_ms=total, latency_ms=latencies)


def compare_placement(jobs, max_extra_ms):
    baseline = replay(jobs, shared=False)
    grouped = replay(jobs, shared=True)
    added = max((after - before for before, after in zip(baseline["latency_ms"], grouped["latency_ms"], strict=True)),
                default=0)
    saved = baseline["active_ms"] - grouped["active_ms"]
    chosen = "grouped" if saved > 0 and added <= max_extra_ms else "baseline"
    return dict(baseline=baseline, grouped=grouped, delay_ms=added, saved_active_ms=saved, decision=chosen)
