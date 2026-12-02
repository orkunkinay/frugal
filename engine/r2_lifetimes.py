"""Model Standard and Infrequent Access storage over reviewed object lifetimes."""

from fractions import Fraction

from .data import decimal_bound, identifier, number, versioned
from .r2_storage import GB_MONTH_BYTES

MINIMUM_INFREQUENT_DAYS = 30


def whole(value):
    amount = number(value)
    if amount != amount.to_integral_value():
        raise ValueError("cohort counts, bytes and days must be whole numbers")
    return int(amount)


def storage_quantity(byte_days, closed):
    amount = Fraction(byte_days, GB_MONTH_BYTES)
    return dict(minimum_byte_days=byte_days,
                gb_months=decimal_bound(amount, upper=True) if closed else None,
                gb_months_floor=None if closed else decimal_bound(amount))


def lifetime_storage(document):
    versioned(document)
    scope = identifier(document["scope"])
    cohorts = document["cohorts"]
    if not isinstance(cohorts, list) or len(cohorts) > 20000:
        raise ValueError("provide up to 20,000 storage cohorts")
    standard = infrequent = minimum_extra = maximum_extra = 0
    complete = True
    for cohort in cohorts:
        if not isinstance(cohort, dict) or cohort.keys() != {"count", "bytes_each", "days", "closed"}:
            raise ValueError("cohorts require count, bytes_each, days and closed")
        size = whole(cohort["count"]) * whole(cohort["bytes_each"])
        days = whole(cohort["days"])
        closed = cohort["closed"]
        if type(closed) is not bool:
            raise ValueError("cohort closed must be a boolean")
        if closed and not days and size:
            raise ValueError("a closed cohort needs at least one aligned day")
        observed = size * days
        extra = size * max(0, MINIMUM_INFREQUENT_DAYS - days)
        standard += observed
        infrequent += observed + extra
        maximum_extra += extra
        if closed:
            minimum_extra += extra
        elif size:
            complete = False
    return dict(version=1, kind="projected", scope=scope, basis="object-lifetimes",
                minimum_infrequent_days=MINIMUM_INFREQUENT_DAYS,
                standard=storage_quantity(standard, complete),
                infrequent_access=storage_quantity(infrequent, complete),
                additional_byte_days=dict(low=minimum_extra, high=maximum_extra))
