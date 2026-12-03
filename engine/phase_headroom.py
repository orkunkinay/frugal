"""Bound feasible starts for one phased, nonpreemptive job."""

from bisect import bisect_left
from itertools import chain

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
    offset_low, offset_high, phases = 0, 0, []
    for row in raw:
        duration = row["duration"]
        if isinstance(duration, list) and len(duration) == 2:
            low, high = map(whole, duration)
        else:
            low = high = whole(duration)
        if not 0 < low <= high:
            raise ValueError("job phases require ordered positive durations")
        phases.append((offset_low, offset_high, low, high, vector(row["demand"], keys, whole)))
        offset_low += low
        offset_high += high
    return phases, offset_low, offset_high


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


def allowed_runs(segments, room):
    runs = []
    for start, stop, envelope in segments:
        if any(low > available for (low, _), available in zip(envelope, room, strict=True)):
            continue
        if runs and runs[-1][1] == start:
            runs[-1][1] = stop
        else:
            runs.append([start, stop])
    return runs


def append_interval(ranges, first, last):
    if ranges and first <= ranges[-1][1] + 1:
        ranges[-1][1] = max(ranges[-1][1], last)
    else:
        ranges.append([first, last])


def possible_starts(phases, segments, limits, release, deadline):
    feasible = [[release, deadline]]
    for _, _, shortest, longest, demand in reversed(phases):
        room = tuple(limit - used for limit, used in zip(limits, demand, strict=True))
        starts = []
        for begin, end in allowed_runs(segments, room):
            after_shortest = begin + shortest
            if after_shortest > end:
                continue
            index = bisect_left(feasible, after_shortest, key=lambda interval: interval[1])
            while index < len(feasible) and feasible[index][0] <= end:
                earliest_finish, latest_finish = feasible[index]
                first = max(begin, earliest_finish - longest)
                last = min(end, latest_finish) - shortest
                append_interval(starts, first, last)
                index += 1
        feasible = starts
        if not feasible:
            break
    return [[max(low, release), high] for low, high in feasible if high >= release]


def evaluate_schedule(scope, release, deadline, capacity, segments, phase_spec):
    limits = tuple(capacity.values())
    phases, shortest, longest = work_phases(phase_spec, capacity.keys())
    variable_duration = shortest != longest
    latest = deadline - longest

    unsafe, impossible = [], []
    for offset_low, offset_high, _, phase_longest, demand in phases:
        room = tuple(limit - used for limit, used in zip(limits, demand, strict=True))
        for start, stop, envelope in segments:
            # Use the full envelope of possible overlaps for a guaranteed start.
            first = max(release, start - offset_high - phase_longest + 1)
            last = min(latest, stop - offset_low - 1)
            if first > last:
                continue
            if not variable_duration and any(low > available for (low, _), available in zip(envelope, room, strict=True)):
                impossible.append((first, last))
                unsafe.append((first, last))
            elif any(high is None or high > available for (_, high), available in zip(envelope, room, strict=True)):
                unsafe.append((first, last))

    guaranteed = retained_intervals(release, latest, unsafe)
    possible = (possible_starts(phases, segments, limits, release, deadline) if variable_duration
                else retained_intervals(release, latest, impossible))
    return dict(version=1, kind="projected", scope=scope, release=release, deadline=deadline,
                **schedule_summary(guaranteed, possible, shortest, longest))


def schedule_summary(guaranteed, possible, shortest, longest):
    report = dict(status="feasible" if guaranteed else "unresolved" if possible else "impossible",
                  earliest=guaranteed[0][0] if guaranteed else None, guaranteed=guaranteed, possible=possible,
                  guaranteed_count=sum(last - first + 1 for first, last in guaranteed),
                  possible_count=sum(last - first + 1 for first, last in possible),
                  job_duration=longest if shortest == longest else None)
    if shortest != longest:
        report["job_duration_bounds"] = dict(low=shortest, high=longest)
    return report


def intersect_starts(left, right):
    overlap = []
    left_index = right_index = 0
    while left_index < len(left) and right_index < len(right):
        left_low, left_high = left[left_index]
        right_low, right_high = right[right_index]
        low, high = max(left_low, right_low), min(left_high, right_high)
        if low <= high:
            overlap.append([low, high])
        if left_high <= right_high:
            left_index += 1
        if right_high <= left_high:
            right_index += 1
    return overlap


def schedule_headroom(document):
    versioned(document)
    scope = identifier(document["scope"])
    horizon, release, deadline = (whole(document[key]) for key in ("through", "release", "deadline"))
    if not release <= deadline <= horizon:
        raise ValueError("release and deadline must be within the planning horizon")
    capacity = document["capacity"]
    if not isinstance(capacity, dict) or not 1 <= len(capacity) <= 8:
        raise ValueError("headroom scheduling requires 1–8 capacity meters")
    capacity = {identifier(key): whole(value) for key, value in capacity.items()}
    keys = capacity.keys()
    if "scenarios" not in document:
        segments = profile_segments(document["profile"], keys, horizon)
        return evaluate_schedule(scope, release, deadline, capacity, segments, document["phases"])
    scenarios = document["scenarios"]
    if not isinstance(scenarios, dict) or not 1 <= len(scenarios) <= 16 or "phases" in document:
        raise ValueError("provide 1–16 joint scheduling scenarios or one set of phases")
    shared_segments = None
    reports = {}
    for name, case in scenarios.items():
        if not isinstance(case, dict) or "phases" not in case or case.keys() - {"phases", "profile"}:
            raise ValueError("a scheduling scenario supplies phases and an optional background profile")
        scenario_name = identifier(name)
        if "profile" in case:
            segments = profile_segments(case["profile"], keys, horizon)
        else:
            if shared_segments is None:
                shared_segments = profile_segments(document["profile"], keys, horizon)
            segments = shared_segments
        reports[scenario_name] = evaluate_schedule(scope, release, deadline, capacity, segments, case["phases"])

    first, *remaining = reports.values()
    guaranteed = first["guaranteed"]
    for report in remaining:
        guaranteed = intersect_starts(guaranteed, report["guaranteed"])
    possible = []
    for low, high in sorted(chain.from_iterable(report["possible"] for report in reports.values())):
        append_interval(possible, low, high)
    durations = [report.get("job_duration_bounds", dict(low=report["job_duration"], high=report["job_duration"]))
                 for report in reports.values()]
    shortest, longest = min(item["low"] for item in durations), max(item["high"] for item in durations)
    details = {name: {key: report[key] for key in ("status", "earliest", "possible_count")}
               for name, report in reports.items()}
    return dict(first, **schedule_summary(guaranteed, possible, shortest, longest), scenarios=details)
