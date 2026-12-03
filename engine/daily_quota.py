"""Bound UTC daily usage from disjoint operation counts in reviewed windows."""

from datetime import time, timedelta

from .data import identifier, number, utc_timestamp, versioned

MAX_DAYS = 62
MAX_METERS = 16
MAX_COHORTS = 256


def read_window(value):
    if not isinstance(value, dict):
        raise ValueError("a UTC window requires start and end timestamps")
    first, end = (utc_timestamp(value.get(key)) for key in ("start", "end"))
    if first >= end:
        raise ValueError("window must end after it starts")
    return first, end


def operation_count(value):
    result = number(value)
    count = int(result)
    if result != count:
        raise ValueError("daily allowances and usage require whole operation counts")
    return count


def load_cohorts(rows, first, end):
    if not isinstance(rows, list) or len(rows) > MAX_COHORTS:
        raise ValueError("each meter supports up to 256 reviewed operation cohorts")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("each cohort requires a window and operation count")
        left, right = read_window(row.get("window"))
        if left < first or right > end:
            raise ValueError("cohort window lies outside the analysis period")
        start_day = (left.date() - first.date()).days
        # A right edge at midnight belongs to the preceding day in a half-open window.
        last_day = (right.date() - first.date()).days - (right.time() == time())
        yield start_day, last_day, operation_count(row.get("count"))


def allocation_bounds(cohorts, days, limit):
    contained = [[0] * days for _ in range(days)]
    delta = [0] * (days + 1)
    for first, last, count in cohorts:
        contained[first][last] += count
        delta[first] += count
        delta[last + 1] -= count

    # For a contiguous interval, only cohorts wholly inside it must fit there.
    # This is sufficient: any infeasible allocation has an overloaded set of
    # days, and an interval cohort cannot span disconnected parts of that set.
    minimum = 0
    witness = (0, 0, 0)
    excess = [0] * (days + 1)
    selected = [None] * days
    for first in range(days - 1, -1, -1):
        starting_here = 0
        excess[first] = excess[first + 1]
        for last in range(first, days):
            starting_here += contained[first][last]
            count = starting_here
            if first < last:
                count += contained[first + 1][last]
            contained[first][last] = count
            length = last - first + 1
            required = (count + length - 1) // length
            if required > minimum:
                minimum = required
                witness = (first, last, count)
            # A set of constrained days consists of disjoint intervals. Its
            # shortage is the contained demand minus the available capacity.
            shortage = count - limit * length
            if shortage > 0 and shortage + excess[last + 1] > excess[first]:
                excess[first] = shortage + excess[last + 1]
                selected[first] = last

    current = maximum = 0
    for change in delta[:-1]:
        current += change
        maximum = max(current, maximum)
    intervals = []
    index = 0
    while index < days:
        last = selected[index]
        if last is None:
            index += 1
        else:
            intervals.append((index, last, contained[index][last]))
            index = last + 1
    return minimum, maximum, witness, excess[0], intervals


def utc_midnight(first, days):
    return (first + timedelta(days=days)).date().isoformat() + "T00:00:00Z"


def quota_window(first, bound, limit):
    left, last, forced = bound
    return dict(start=utc_midnight(first, left), end=utc_midnight(first, last + 1),
                known_count=forced, capacity=limit * (last - left + 1))


def meter_bounds(row, first, end):
    if not isinstance(row, dict) or row.get("coverage") not in ("complete", "partial"):
        raise ValueError("each meter needs complete or partial usage coverage")
    limit = operation_count(row.get("limit"))
    days = (end - first).days
    low, high, pressure, unplaced, intervals = allocation_bounds(load_cohorts(row.get("cohorts"), first, end), days, limit)
    complete = row["coverage"] == "complete"
    if not complete:
        high = None
    witness = None
    if low > limit:
        status = "exceeds"
        witness = quota_window(first, pressure, limit)
    elif high is None:
        status = "unresolved"
    elif high <= limit:
        status = "within"
    else:
        status = "allocation-dependent"
    return dict(coverage=row["coverage"], limit=limit, peak=dict(lower=low, upper=high),
                status=status, witness=witness,
                minimum_unplaced=dict(lower=unplaced, upper=unplaced if complete else None),
                excess_windows=[quota_window(first, interval, limit) for interval in intervals])


def daily_quota(document):
    versioned(document)
    first, end = read_window(document.get("window"))
    if first.time() != time() or end.time() != time() or (end - first).days > MAX_DAYS:
        raise ValueError("quota periods must contain 1–62 full UTC days")
    kind = document.get("kind")
    if kind not in ("projected", "measured") or document.get("disjoint_cohorts") is not True:
        raise ValueError("use measured or projected counts from explicitly disjoint cohorts")
    meters = document.get("meters")
    if not isinstance(meters, dict) or not 1 <= len(meters) <= MAX_METERS:
        raise ValueError("the analysis needs 1–16 independent daily meters")
    return dict(version=1, kind=kind, scope=identifier(document.get("scope")),
                window={key: document["window"][key] for key in ("start", "end")},
                meters={identifier(meter): meter_bounds(row, first, end) for meter, row in meters.items()})
