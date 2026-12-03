"""Prototype exact price-direction ranges for reviewed affine usage."""

from fractions import Fraction
from functools import cache
from math import ceil, floor

from engine.data import number
from engine.marginal import charge_curve


def priced_arm(variant, first, last):
    rate = variant["tariff"]
    offset, slope = (Fraction(number(variant[field], signed=True)) for field in ("offset", "slope"))
    fixed, credit = (Fraction(number(variant[field])) for field in ("fixed", "residual_credit"))
    endpoints = [offset + slope * point for point in (first, last)]
    if min(endpoints) < 0 or max(endpoints) > 10**30:
        raise ValueError("modeled usage is outside the supported range")
    if "billing_increment" in rate or not ("included" in rate or "tiers" in rate):
        return lambda _point: None, ()
    allowance = Fraction(number(rate.get("included", 0)))
    ceiling, after_credit = charge_curve(rate, allowance)
    charge, boundaries = after_credit(credit)
    knots = [(boundary - offset) / slope for boundary in boundaries] if slope else []

    def cost(point):
        amount = offset + slope * point
        return None if ceiling is not None and amount > ceiling else fixed + charge(amount)

    return cost, knots


def crossover(baseline, candidate, first, last):
    if type(first) is not int or type(last) is not int or not 0 <= first <= last <= 10**12:
        raise ValueError("supply an ordered whole-demand range")
    before, left_knots = priced_arm(baseline, first, last)
    after, right_knots = priced_arm(candidate, first, last)
    points = sorted({first, last, *(point for point in (*left_knots, *right_knots) if first < point < last)})

    @cache
    def delta(point):
        left, right = before(point), after(point)
        return None if left is None or right is None else right - left

    crossings = []
    for low, high in zip(points, points[1:]):
        start, end = delta(low), delta(high)
        if start is not None and end is not None and start * end < 0:
            crossings.append(low - start * (high - low) / (end - start))
    # At an integral boundary, distinguish the boundary itself from both neighboring ranges.
    starts = {first, last + 1}
    for boundary in (*points, *crossings):
        starts.update((ceil(boundary), floor(boundary) + 1))
    ordered = sorted(starts)
    bands = []
    for start, end in zip(ordered, ordered[1:]):
        value = delta(start)
        label = "unknown" if value is None else "higher" if value > 0 else "lower" if value < 0 else "same"
        if bands and bands[-1][2] == label:
            bands[-1][1] = end - 1
        else:
            bands.append([start, end - 1, label])
    return dict(bands=bands, evaluations=delta.cache_info().misses)
