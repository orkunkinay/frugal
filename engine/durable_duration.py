"""Replay reviewed Durable Object wall-clock occupancy within a time window."""

from decimal import Decimal, localcontext

from .data import versioned

OBJECT_FIELDS = ("activity", "standard_connections", "other_blockers", "extra_wake_work")
MAX_WINDOW_MS = 31 * 24 * 60 * 60 * 1000
GB_SECONDS_PER_MILLISECOND = Decimal("0.000128")


def checked_object_spans(obj, window, remaining):
    if not isinstance(obj, dict) or set(obj) != set(OBJECT_FIELDS):
        raise ValueError("each object needs exactly the reviewed span groups")
    groups = []
    for key in OBJECT_FIELDS:
        raw = obj[key]
        if raw is None:
            groups.append(None)
            continue
        if not isinstance(raw, list) or len(raw) > remaining:
            raise ValueError("duration replay supports at most 20,000 spans")
        remaining -= len(raw)
        spans = []
        for pair in raw:
            if (not isinstance(pair, list) or len(pair) != 2
                    or any(type(value) is not int for value in pair) or not 0 <= pair[0] <= pair[1] <= window):
                raise ValueError("spans require ordered whole-millisecond endpoints inside the window")
            spans.append(tuple(pair))
        groups.append(spans)
    return groups, remaining


def interval_duration(groups, window):
    intervals = sorted(span for group in groups if group is not None for span in group)
    merged = []
    for start, stop in intervals:
        if start == stop:
            continue
        if not merged or start > merged[-1][1]:
            merged.append((start, stop))
        elif stop > merged[-1][1]:
            merged[-1] = (merged[-1][0], stop)
    total = sum(stop - start for start, stop in merged)
    return total, window if any(group is None for group in groups) else total, merged


def overlap_duration(left, right):
    i = j = total = 0
    while i < len(left) and j < len(right):
        a, b = left[i]
        c, d = right[j]
        total += max(0, min(b, d) - max(a, c))
        i += b <= d
        j += d <= b
    return total


def paired_bounds(left, right, window, *, shared_unknown, before_unknown, after_unknown):
    before, _, baseline = left
    after, _, candidate = right
    low = high = before - after
    if shared_unknown and not (before_unknown and after_unknown):
        # An unknown shared span can cover either side's unique time and removes its contribution to the difference.
        overlap = overlap_duration(baseline, candidate)
        low, high = overlap - after, before - overlap
    if before_unknown:
        high = window - after
    if after_unknown:
        low = before - window
    return low, high


def duration_report(known, possible, unresolved):
    low, high = (Decimal(value) * GB_SECONDS_PER_MILLISECOND for value in (known, possible))
    return dict(known_ms=known, possible_ms=possible, unresolved_objects=unresolved,
                duration_gb_s=low if known == possible else None, known_gb_s=low, possible_gb_s=high)


def replay_duration(document):
    versioned(document)
    scope, window, objects = (document[key] for key in ("scope", "window_ms", "objects"))
    if not isinstance(scope, str) or not scope:
        raise ValueError("duration replay requires a scope")
    if type(window) is not int or not 1 <= window <= MAX_WINDOW_MS:
        raise ValueError("duration replay requires a window of at most 31 days")
    if not isinstance(objects, list) or len(objects) > 4096:
        raise ValueError("duration replay supports at most 4,096 objects")
    remaining = 20000
    counters = [[0, 0, 0], [0, 0, 0]]
    minimum_savings = maximum_savings = 0
    for obj in objects:
        (activity, sockets, blockers, wake), remaining = checked_object_spans(obj, window, remaining)
        observed = [interval_duration((activity, blockers, extra), window) for extra in (sockets, wake)]
        for side, (known, possible, _) in zip(counters, observed, strict=True):
            side[0] += known
            side[1] += possible
            side[2] += known != possible
        lower, upper = paired_bounds(*observed, window, shared_unknown=activity is None or blockers is None,
                                     before_unknown=sockets is None, after_unknown=wake is None)
        minimum_savings += lower
        maximum_savings += upper
    with localcontext() as context:
        context.prec = 36
        before, after = (duration_report(*side) for side in counters)
        savings = dict(low=Decimal(minimum_savings) * GB_SECONDS_PER_MILLISECOND,
                       high=Decimal(maximum_savings) * GB_SECONDS_PER_MILLISECOND)
    saved = None if before["unresolved_objects"] or after["unresolved_objects"] else before["known_ms"] - after["known_ms"]
    return dict(version=1, kind="projected", scope=scope, window_ms=window, object_count=len(objects),
                baseline=before, candidate=after, saved_duration_ms=saved,
                saved_duration_bounds_ms=dict(low=minimum_savings, high=maximum_savings), saved_gb_s_bounds=savings)
