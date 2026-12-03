"""Exact linear-rate replay for mutually exclusive usage classes."""

from fractions import Fraction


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
    left = total - sum(low for low, _, _ in buckets)
    offered = sorted((rate, high - low) for (low, high, _), rate in zip(buckets, rates, strict=True))
    if not 0 <= left <= sum(room for _, room in offered):
        raise ValueError("usage buckets cannot account for the supplied total")
    mandatory = sum(low * rate for (low, _, _), rate in zip(buckets, rates, strict=True))

    def charge(order):
        remaining, cost = left, mandatory
        for rate, room in order:
            take = min(remaining, room)
            cost += take * rate
            remaining -= take
            if not remaining:
                break
        return max(Fraction(0), cost - credit)

    return charge(offered), charge(reversed(offered))
