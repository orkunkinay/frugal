"""Estimate Standard R2 storage from a reviewed daily-peak footprint trace."""

from fractions import Fraction
from itertools import pairwise

from .data import decimal_bound, identifier, number, versioned

DAY = 86400
BILLING_DAYS = 30
GB_MONTH_BYTES = BILLING_DAYS * 10**9


def storage_readings(raw, duration):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20000:
        raise ValueError("provide 1–20,000 storage readings")
    previous = -1
    readings = []
    for row in raw:
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError("storage readings require elapsed seconds and resident bytes")
        offset, raw_bytes = row
        if type(offset) is not int or not previous < offset < duration:
            raise ValueError("storage offsets must increase within the observation window")
        count = number(raw_bytes)
        if count != count.to_integral_value():
            raise ValueError("storage readings require whole bytes")
        readings.append((offset, int(count)))
        previous = offset
    return readings


def replay_storage(document):
    versioned(document)
    scope = identifier(document["scope"])
    if document.get("storage_class", "standard") != "standard":
        raise ValueError("storage replay supports Standard storage")
    days = document["days"]
    if type(days) is not int or not 1 <= days <= BILLING_DAYS:
        raise ValueError("storage replay covers 1–30 aligned days")
    coverage = document["coverage"]
    if coverage not in ("complete", "sampled"):
        raise ValueError("storage coverage must be complete or sampled")
    duration = days * DAY
    readings = storage_readings(document["readings"], duration)
    daily = [None] * days
    byte_seconds = None
    if coverage == "complete":
        if readings[0][0] != 0:
            raise ValueError("a complete storage replay requires an opening reading")
        daily = [0] * days
        byte_seconds = 0
        readings.append((duration, 0))
        for (start, count), (stop, _) in pairwise(readings):
            byte_seconds += count * (stop - start)
            for day in range(start // DAY, (stop - 1) // DAY + 1):
                daily[day] = max(daily[day], count)
    else:
        for offset, count in readings:
            day = offset // DAY
            daily[day] = max(count, daily[day] or 0)
    peak_sum = sum(amount for amount in daily if amount is not None)
    quantity = Fraction(peak_sum, GB_MONTH_BYTES)
    complete = coverage == "complete"
    return dict(version=1, kind="projected", scope=scope, storage_class="standard", coverage=coverage,
                days=days, billing_days=BILLING_DAYS, daily_bytes=daily, daily_bytes_sum=peak_sum,
                resident_byte_seconds=byte_seconds,
                storage_gb_month=decimal_bound(quantity, upper=True) if complete else None,
                sampled_gb_month_floor=None if complete else decimal_bound(quantity),
                resident_gb_month=None if byte_seconds is None else
                decimal_bound(Fraction(byte_seconds, DAY * GB_MONTH_BYTES), upper=True))
