"""Compare grouped work with every baseline CPU layout within a small bound."""

from .durable_placement import replay


def layouts(keys, labels=(), lane_count=0):
    if len(labels) == len(keys):
        yield dict(zip(keys, labels, strict=True))
        return
    for lane in range(lane_count + 1):
        yield from layouts(keys, (*labels, lane), max(lane_count, lane + 1))


def layout_result(jobs, grouped, layout):
    baseline = replay(jobs, shared=False, layout=layout)
    delay = max((after - before for before, after in zip(baseline["latency_ms"], grouped["latency_ms"], strict=True)),
                default=0)
    return baseline["active_ms"] - grouped["active_ms"], delay


def range_result(outcomes, constraint):
    savings, delays = zip(*outcomes, strict=True)
    low, high = min(savings), max(savings)
    fastest, slowest = min(delays), max(delays)
    return dict(saved_active_ms=[low, high], delay_ms=[fastest, slowest], approved=low > 0 and slowest <= constraint)


def compare_isolate_layouts(jobs, max_added):
    keys = sorted({job[0] for job in jobs})
    if len(keys) > 6 or len(jobs) > 128:
        raise ValueError("placement replay requires at most six keys and 128 jobs")
    grouped = replay(jobs, shared=True)
    all_results = [layout_result(jobs, grouped, layout) for layout in layouts(keys)]
    # Canonical enumeration starts with one lane and finishes with all lanes distinct.
    extremes = range_result([all_results[0], all_results[-1]], max_added)
    return dict(layouts=len(all_results), grouped=grouped, extremes=extremes,
                all_layouts=range_result(all_results, max_added))
