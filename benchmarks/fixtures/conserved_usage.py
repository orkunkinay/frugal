"""Exact linear-rate replay for mutually exclusive usage classes."""

from fractions import Fraction

from engine.usage_partitions import linear_charge_bounds


def cost_bounds(buckets, total, credit):
    if type(total) is not int or total < 0 or not 1 <= len(buckets) <= 64:
        raise ValueError("expected a nonnegative whole total and 1–64 usage buckets")
    try:
        rates = [Fraction(rate) for _, _, rate in buckets]
        credit = Fraction(credit)
    except (TypeError, ValueError, ZeroDivisionError):
        raise ValueError("expected exact linear rates and credit") from None
    if any(type(low) is not int or type(high) is not int or not 0 <= low <= high
           for low, high, _ in buckets) or credit < 0 or any(rate < 0 for rate in rates):
        raise ValueError("expected ordered whole bounds and nonnegative rates and credit")
    buckets = [(low, high, rate) for (low, high, _), rate in zip(buckets, rates, strict=True)]
    low, high = linear_charge_bounds(buckets, total)
    return max(Fraction(0), low - credit), max(Fraction(0), high - credit)
