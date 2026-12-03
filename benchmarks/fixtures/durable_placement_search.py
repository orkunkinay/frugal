"""Reduce robust placement search under fully uncertain candidate CPU sharing."""

from .durable_isolates import compare_isolate_layouts, layouts
from .durable_placement import replay


def choose_placement(jobs, limit, known_separate):
    keys = sorted({row[0] for row in jobs})
    if len(keys) > 6 or len(jobs) > 128:
        raise ValueError("placement search requires at most six keys and 128 jobs")
    if len(keys) < 2:
        return dict(saving_ms=0, delay_ms=0, replays=1)
    if not known_separate:
        # Every partition can use one lane. It then has the full group's timeline
        # while its separate objects can only increase total occupied time.
        result = compare_isolate_layouts(jobs, limit)
        robust = result["all_layouts"]
        return dict(saving_ms=robust["saved_active_ms"][0] if robust["approved"] else 0,
                    delay_ms=robust["delay_ms"][1] if robust["approved"] else 0,
                    replays=result["layouts"] + 1)

    before = replay(jobs, shared=False)
    best = (0, 0)
    count = 1
    for partition in layouts(keys):
        if len(set(partition.values())) == len(keys):
            continue
        grouped = [(partition[key], *phases) for key, *phases in jobs]
        after = replay(grouped, shared=False)
        count += 1
        saving = before["active_ms"] - after["active_ms"]
        delay = max(max(0, new - old) for old, new in zip(before["latency_ms"], after["latency_ms"], strict=True))
        if saving > 0 and delay <= limit:
            best = max(best, (saving, -delay))
    return dict(saving_ms=best[0], delay_ms=-best[1], replays=count)
