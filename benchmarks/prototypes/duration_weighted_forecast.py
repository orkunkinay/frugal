"""Experimental estimator for irregular cumulative snapshots."""

from decimal import Decimal


def weighted_median(intervals):
    """Take the median of interval rates by covered days without expanding the series."""
    total_days = sum(days for days, _ in intervals)
    lower_rank = (total_days + 1) // 2
    upper_rank = total_days // 2 + 1
    lower = None
    days_seen = 0
    for days, rate in sorted(intervals, key=lambda interval: interval[1]):
        days_seen += days
        if lower is None and days_seen >= lower_rank:
            lower = rate
        if days_seen >= upper_rank:
            return (Decimal(lower) + Decimal(rate)) / 2
    raise ValueError("expected at least one nonempty reporting interval")
