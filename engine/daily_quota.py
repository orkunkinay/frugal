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


def peak_bounds(cohorts, days):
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
    for first in range(days - 1, -1, -1):
        starting_here = 0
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

    current = maximum = 0
    for change in delta[:-1]:
        current += change
        maximum = max(current, maximum)
    return minimum, maximum, witness


def utc_midnight(first, days):
    return (first + timedelta(days=days)).date().isoformat() + "T00:00:00Z"


def meter_bounds(row, first, end):
    if not isinstance(row, dict) or row.get("coverage") not in ("complete", "partial"):
        raise ValueError("each meter needs complete or partial usage coverage")
    limit = operation_count(row.get("limit"))
    low, high, (left, last, forced) = peak_bounds(load_cohorts(row.get("cohorts"), first, end), (end - first).days)
    if row["coverage"] == "partial":
        high = None
    witness = None
    if low > limit:
        status = "exceeds"
        witness = dict(start=utc_midnight(first, left), end=utc_midnight(first, last + 1),
                       known_count=forced, capacity=limit * (last - left + 1))
    elif high is None:
        status = "unresolved"
    elif high <= limit:
        status = "within"
    else:
        status = "allocation-dependent"
    return dict(coverage=row["coverage"], limit=limit, peak=dict(lower=low, upper=high),
                status=status, witness=witness)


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
