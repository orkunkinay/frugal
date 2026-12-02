"""Replay accepted observability bytes and expiry of queryable cohorts."""

from collections import defaultdict
from fractions import Fraction
from itertools import accumulate

from .data import decimal_bound, identifier, number, utc_window, versioned, window_seconds
from .footprint import DAY, daily_footprint

GB = 10**9


def whole_bytes(value):
    amount = number(value)
    if amount != amount.to_integral_value():
        raise ValueError("observability sizes require whole bytes")
    return int(amount)


def replay_observability(document):
    versioned(document)
    scope = identifier(document["scope"])
    window = utc_window(document["window"])
    duration = window_seconds(window)
    days = duration // DAY
    if not 1 <= days <= 31 or any(not value.endswith("T00:00:00Z") for value in window.values()):
        raise ValueError("replay requires 1–31 whole aligned UTC days")
    coverage = document["coverage"]
    if coverage not in ("complete", "partial"):
        raise ValueError("observability coverage must be complete or partial")
    cohorts = document["cohorts"]
    if not isinstance(cohorts, list) or len(cohorts) > 20000:
        raise ValueError("provide at most 20,000 observability cohorts")
    accepted = 0
    changes = defaultdict(int, {0: 0})
    for cohort in cohorts:
        if not isinstance(cohort, list) or len(cohort) != 5:
            raise ValueError("cohorts require three time offsets and two byte amounts")
        arrival, visible, expiry, raw_ingestion, raw_storage = cohort
        if any(type(stamp) is not int for stamp in (arrival, visible, expiry)) or not arrival <= visible < expiry:
            raise ValueError("cohorts require ordered ingestion and queryable times")
        ingestion, storage = whole_bytes(raw_ingestion), whole_bytes(raw_storage)
        if 0 <= arrival < duration:
            accepted += ingestion
        if visible < duration and expiry > 0 and storage:
            changes[max(0, visible)] += storage
            if expiry < duration:
                changes[expiry] -= storage
    offsets = sorted(changes)
    readings = zip(offsets, accumulate(changes[offset] for offset in offsets), strict=True)
    peaks, _ = daily_footprint(readings, days)
    total_peak = sum(peaks)
    ingestion = Fraction(accepted, GB)
    storage = Fraction(total_peak, GB * 30)
    complete = coverage == "complete"
    return dict(version=1, kind="projected", scope=scope, window=window, coverage=coverage,
                daily_queryable_bytes=peaks, accounted_ingested_bytes=accepted, accounted_daily_peak_bytes=total_peak,
                ingestion_gb=decimal_bound(ingestion) if complete else None,
                storage_gb_month=decimal_bound(storage, upper=True) if complete else None,
                ingestion_gb_floor=None if complete else decimal_bound(ingestion),
                storage_gb_month_floor=None if complete else decimal_bound(storage))
