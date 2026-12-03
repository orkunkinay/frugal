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
    end = total = 0
    for start, stop in intervals:
        if stop > end:
            total += stop - max(start, end)
            end = stop
    return total, window if any(group is None for group in groups) else total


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
    for obj in objects:
        (activity, sockets, blockers, wake), remaining = checked_object_spans(obj, window, remaining)
        for side, extra in zip(counters, (sockets, wake), strict=True):
            known, possible = interval_duration((activity, blockers, extra), window)
            side[0] += known
            side[1] += possible
            side[2] += known != possible
    with localcontext() as context:
        context.prec = 36
        before, after = (duration_report(*side) for side in counters)
    saved = None if before["unresolved_objects"] or after["unresolved_objects"] else before["known_ms"] - after["known_ms"]
    return dict(version=1, kind="projected", scope=scope, window_ms=window, object_count=len(objects),
                baseline=before, candidate=after, saved_duration_ms=saved)
