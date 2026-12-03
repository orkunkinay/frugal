"""Experimental placement model with independent per-object CPU lanes."""

from collections import defaultdict
from heapq import heapify, heappop, heappush

from engine.durable_duration import interval_duration


def replay(jobs, shared):
    groups = defaultdict(list)
    for index, (key, arrival, first_cpu, wait, reply_cpu) in enumerate(jobs):
        groups[None if shared else key].append((arrival, index, False))
    total = 0
    latencies = [0] * len(jobs)
    for events in groups.values():
        heapify(events)
        now = 0
        starts = {}
        spans = []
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
            spans.append((starts.pop(index), now))
            latencies[index] = now - arrival
        total += interval_duration((spans,), now)[0]
    return dict(active_ms=total, latency_ms=latencies)


def compare_placement(jobs, max_extra_ms):
    baseline = replay(jobs, shared=False)
    grouped = replay(jobs, shared=True)
    added = max((after - before for before, after in zip(baseline["latency_ms"], grouped["latency_ms"], strict=True)),
                default=0)
    saved = baseline["active_ms"] - grouped["active_ms"]
    chosen = "grouped" if saved > 0 and added <= max_extra_ms else "baseline"
    return dict(baseline=baseline, grouped=grouped, delay_ms=added, saved_active_ms=saved, decision=chosen)
