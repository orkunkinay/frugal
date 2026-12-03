"""Bound feasible starts for one phased, nonpreemptive job."""

from .data import identifier, versioned

MAX_TICK = 10**15


def whole(value):
    if type(value) is not int or not 0 <= value <= MAX_TICK:
        raise ValueError("headroom scheduling requires bounded whole units")
    return value


def vector(raw, keys, decode):
    if not isinstance(raw, dict) or raw.keys() != keys:
        raise ValueError("declare each headroom meter in every phase and profile segment")
    return tuple(decode(raw[key]) for key in keys)


def usage_range(raw):
    if not isinstance(raw, list) or len(raw) != 2:
        raise ValueError("provide a usage floor and an upper bound or null")
    low = whole(raw[0])
    high = whole(raw[1]) if raw[1] is not None else None
    if high is not None and low > high:
        raise ValueError("a usage upper bound cannot be below its floor")
    return low, high


def profile_segments(raw, keys, horizon):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 366:
        raise ValueError("provide 1–366 contiguous headroom profile segments")
    start, segments = 0, []
    for row in raw:
        stop = whole(row["until"])
        if not start < stop <= horizon:
            raise ValueError("headroom profile endpoints must increase within the horizon")
        segments.append((start, stop, vector(row["usage"], keys, usage_range)))
        start = stop
    if start != horizon:
        raise ValueError("headroom profile must cover the entire horizon")
    return segments


def work_phases(raw, keys):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 16:
        raise ValueError("provide 1–16 successive nonempty phases")
    offset, phases = 0, []
    for row in raw:
        duration = whole(row["duration"])
        if not duration:
            raise ValueError("job phases must have positive duration")
        phases.append((offset, duration, vector(row["demand"], keys, whole)))
        offset += duration
    return phases, offset


def retained_intervals(release, latest, blocked):
    result = []
    first_free = release
    for low, high in sorted(blocked):
        if low > first_free:
            result.append([first_free, low - 1])
        first_free = max(first_free, high + 1)
    if first_free <= latest:
        result.append([first_free, latest])
    return result


def schedule_headroom(document):
    versioned(document)
    scope = identifier(document["scope"])
    horizon, release, deadline = (whole(document[key]) for key in ("through", "release", "deadline"))
    if not release <= deadline <= horizon:
        raise ValueError("release and deadline must be within the planning horizon")
    capacity = document["capacity"]
    if not isinstance(capacity, dict) or not 1 <= len(capacity) <= 8:
        raise ValueError("headroom scheduling requires 1–8 capacity meters")
    keys = {identifier(key): whole(value) for key, value in capacity.items()}
    limits = tuple(keys.values())
    keys = keys.keys()
    segments = profile_segments(document["profile"], keys, horizon)
    phases, duration = work_phases(document["phases"], keys)
    latest = deadline - duration

    unsafe, impossible = [], []
    for offset, length, demand in phases:
        room = tuple(limit - used for limit, used in zip(limits, demand, strict=True))
        for start, stop, envelope in segments:
            # Discrete starts that overlap the half-open profile segment.
            first = max(release, start - offset - length + 1)
            last = min(latest, stop - offset - 1)
            if first > last:
                continue
            if any(low > available for (low, _), available in zip(envelope, room, strict=True)):
                impossible.append((first, last))
                unsafe.append((first, last))
            elif any(high is None or high > available for (_, high), available in zip(envelope, room, strict=True)):
                unsafe.append((first, last))

    guaranteed = retained_intervals(release, latest, unsafe)
    possible = retained_intervals(release, latest, impossible)
    return dict(version=1, kind="projected", scope=scope, release=release, deadline=deadline, job_duration=duration,
                status="feasible" if guaranteed else "unresolved" if possible else "impossible",
                earliest=guaranteed[0][0] if guaranteed else None, guaranteed=guaranteed, possible=possible,
                guaranteed_count=sum(last - first + 1 for first, last in guaranteed),
                possible_count=sum(last - first + 1 for first, last in possible))
