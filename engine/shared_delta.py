"""Bound bill differences after removing demonstrably common unknown charges."""

from fractions import Fraction
from math import ceil

from .cost import billing_increment
from .data import decimal_bound, number
from .marginal import charge_curve, price_bounds


def local_quantities(key, before, after, local_meters):
    return tuple(side["usage"][key]["value"] if key in meters else 0
                 for side, meters in zip((before, after), local_meters, strict=True))


def changed_meter_delta(rate, original, candidate, limits):
    start, stop = sorted(map(Fraction, (original, candidate)))
    low, high = (limits["low"], limits["high"]) if limits is not None else (0, None)
    maximum = None if high is None else start + Fraction(high)
    gross, _, _ = price_bounds(rate, start + Fraction(low), maximum, stop - start, 0, 0)
    if gross is None or original < candidate:
        return gross
    return -gross[1], -gross[0]


def exact_charge(rate, quantity):
    allowance = Fraction(number(rate.get("included", 0)))
    increment = billing_increment(rate)
    quantity = Fraction(quantity)
    if increment is not None:
        block = Fraction(increment)
        quantity = allowance + block * ceil(max(0, quantity - allowance) / block)
    _, with_credit = charge_curve(rate, allowance)
    charge, _ = with_credit(0)
    return charge(quantity)


def account_delta(account, before, after, profile, shared, local_meters):
    left = before["pricing"]["accounts"][account]["meters"]
    right = after["pricing"]["accounts"][account]["meters"]
    known_delta = before_eligible = after_eligible = low = high = Fraction(0)
    credit = Fraction(number(profile.get("credit", 0)))
    background, limits = shared.get("usage", {}), shared.get("usage_bounds", {})
    shared_eligible = False
    for meter in left.keys() | right.keys():
        a, b = left.get(meter), right.get(meter)
        rate = profile["meters"].get(meter)
        eligible = bool(credit and rate is not None and rate.get("credit_eligible", False))
        if any(line is not None and line["cost"] is None for line in (a, b)):
            key = f"{account}/{meter}"
            if a is None or b is None or key not in background:
                return None
            original, candidate = local_quantities(key, before, after, local_meters)
            if original is None or candidate is None:
                return None
            if original == candidate:
                shared_eligible |= rate is None or eligible
                continue
            if (rate is None or eligible or background[key]["value"] is not None
                    or len(rate.get("tiers", ())) > 256):
                return None
            bounds = changed_meter_delta(rate, original, candidate, limits.get(key))
            if bounds is None:
                return None
            low += bounds[0]
            high += bounds[1]
            continue
        # Equal known ineligible charges cancel without needing a second quote.
        if not eligible and a is not None and b is not None and a["value"] == b["value"]:
            continue
        if len(rate.get("tiers", ())) > 256:
            # The exact tariff curve is bounded separately from the ordinary quote.
            return None
        original = exact_charge(rate, a["value"]) if a is not None else 0
        candidate = exact_charge(rate, b["value"]) if b is not None else 0
        known_delta += candidate - original
        if eligible:
            before_eligible += original
            after_eligible += candidate
    # The fixed charge has the same profile in both models. For creditable common
    # charges the correction moves monotonically from this value to zero.
    delta_without_shared_credit = known_delta + min(credit, before_eligible) - min(credit, after_eligible)
    if not shared_eligible:
        return low + delta_without_shared_credit, high + delta_without_shared_credit
    return low + min(known_delta, delta_without_shared_credit), high + max(known_delta, delta_without_shared_credit)


def conditional_bill_delta(before, after, profiles, shared, local_meters):
    for side in (before, after):
        if side["coverage"] != "complete" or side["pricing"]["stale"]:
            return None
    low = high = Fraction(0)
    for account, bill in before["pricing"]["accounts"].items():
        bounds = account_delta(account, before, after, profiles[bill["profile"]], shared, local_meters)
        if bounds is None:
            return None
        low += bounds[0]
        high += bounds[1]
    low, high = decimal_bound(low), decimal_bound(high, upper=True)
    if high < 0:
        direction = "lower"
    elif low > 0:
        direction = "higher"
    else:
        direction = "undecided" if low or high else "same"
    return dict(low=low, high=high, direction=direction)
