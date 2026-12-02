"""Daily peaks and byte-seconds for a piecewise-constant footprint."""

from itertools import chain, pairwise

DAY = 86400


def daily_footprint(readings, days):
    """Apply half-open intervals from an opening reading at offset zero."""
    peaks = [0] * days
    byte_seconds = 0
    for (start, count), (stop, _) in pairwise(chain(readings, ((days * DAY, 0),))):
        byte_seconds += count * (stop - start)
        for day in range(start // DAY, (stop - 1) // DAY + 1):
            peaks[day] = max(peaks[day], count)
    return peaks, byte_seconds
