"""Conservative whole-demand ranges with bounded billing-block refinement."""

from fractions import Fraction
from functools import cache
from math import ceil, floor
from typing import Callable, NamedTuple

from .affine_crossover import checked_usage, crossover, direction_ranges, rational
from .cost import billing_increment, marginal_tiers, round_billable_excess
from .marginal import charge_curve


class RoundedArm(NamedTuple):
    continuous: dict
    continuous_cost: Callable[[int | Fraction], Fraction]
    continuous_knots: list[Fraction]
    surcharge: Fraction
    increment: Fraction | None
    exact: Callable[[int], Fraction]
    boundaries: Callable[[int, int, int], list[int] | None]


def validate_segment_limit(limit):
    if type(limit) is not int or not 0 <= limit <= 1024:
        raise ValueError("boundary refinement limit must be 0–1024 stretches")


def prepare_rounded_arm(variant, first, last):
    original = variant["tariff"]
    offset, slope = checked_usage(variant, first, last)
    fixed, credit = (rational(variant[field]) for field in ("fixed", "residual_credit"))
    rate = {key: value for key, value in original.items() if key != "billing_increment"}
    allowance = rational(rate.get("included", 0))
    increment = billing_increment(original)
    block = None if increment is None else Fraction(increment)
    maximum = max(offset + slope * point for point in (first, last))

    def effective(value):
        if block is not None and value > allowance:
            return allowance + round_billable_excess(value - allowance, block)
        return value

    ceiling, after_credit = charge_curve(rate, allowance)
    if ceiling is not None and effective(maximum) > ceiling:
        return None
    price, price_boundaries = after_credit(credit)
    surcharge = Fraction(0)
    if block is not None and maximum > allowance:
        surcharge = block * max(Fraction(amount) / Fraction(per) for _, amount, per in marginal_tiers(rate["tiers"]))

    def exact(point):
        return fixed + price(effective(offset + slope * point))

    def continuous_cost(point):
        return fixed + price(offset + slope * point)

    def boundaries(low, high, limit):
        if block is None or not slope:
            return []

        def blocks(point):
            return ceil(max(0, offset + slope * point - allowance) / block)

        if min(high - low + 1, abs(blocks(low) - blocks(high)) + 1) > limit:
            return None
        changes = []
        point = low
        while point <= high:
            level = blocks(point)
            if slope > 0:
                next_point = floor((allowance + level * block - offset) / slope) + 1
            elif level:
                next_point = ceil((offset - allowance - (level - 1) * block) / -slope)
            else:
                break
            if next_point > high:
                break
            changes.append(next_point)
            point = next_point
        return changes

    knots = [(boundary - offset) / slope for boundary in price_boundaries] if slope else []
    return RoundedArm(dict(variant, tariff=rate, fixed=fixed), continuous_cost, knots, surcharge, block,
                      exact, boundaries)


def append_band(bands, first, last, label):
    if bands and bands[-1][2] == label:
        bands[-1][1] = last
    else:
        bands.append([first, last, label])


def envelope_bands(lower, upper):
    left = right = 0
    result = []
    while left < len(lower) and right < len(upper):
        a, b, lo = lower[left]
        c, d, hi = upper[right]
        label = "higher" if lo == "higher" else "lower" if hi == "lower" else "unknown"
        append_band(result, max(a, c), min(b, d), label)
        left += b <= d
        right += d <= b
    return result


def segment_arm(arm, point):
    if arm.increment is None:
        return arm.continuous
    return dict(offset=0, slope=0, fixed=arm.exact(point), residual_credit=0, tariff={"included": 0})


def refine_bands(bands, baseline, candidate, limit):
    unresolved = sorted((high - low + 1, low, high) for low, high, label in bands if label == "unknown")
    refined = {}
    evaluations = used = 0
    for _, low, high in unresolved:
        remaining = limit - used
        if not remaining:
            break
        left = baseline.boundaries(low, high, remaining)
        right = candidate.boundaries(low, high, remaining)
        if left is None or right is None:
            continue
        points = sorted({low, high + 1, *left, *right})
        stretches = len(points) - 1
        if stretches > remaining:
            continue
        used += stretches
        known = []
        for start, end in zip(points, points[1:]):
            result = crossover(segment_arm(baseline, start), segment_arm(candidate, start), start, end - 1)
            known.extend(result["bands"])
            evaluations += result["evaluations"]
        refined[low] = known
    joined = []
    for low, high, label in bands:
        for start, end, direction in refined.get(low, [(low, high, label)]):
            append_band(joined, start, end, direction)
    return joined, used, evaluations


def rounded_ranges(baseline, candidate, first, last, *, limit):
    before = prepare_rounded_arm(baseline, first, last)
    after = prepare_rounded_arm(candidate, first, last)
    if before is None or after is None:
        return dict(bands=[[first, last, "unknown"]], evaluations=0, segments=0)
    if baseline == candidate:
        return dict(bands=[[first, last, "same"]], evaluations=0, segments=0)
    knots = (*before.continuous_knots, *after.continuous_knots)
    if not before.surcharge and not after.surcharge:
        return dict(direction_ranges(before.continuous_cost, after.continuous_cost, knots, first, last), segments=0)
    before_cost, after_cost = cache(before.continuous_cost), cache(after.continuous_cost)
    lower = direction_ranges(lambda point: before_cost(point) + before.surcharge, after_cost, knots, first, last)
    upper = direction_ranges(before_cost, lambda point: after_cost(point) + after.surcharge, knots, first, last)
    coarse = envelope_bands(lower["bands"], upper["bands"])
    bands, used, checks = refine_bands(coarse, before, after, limit)
    return dict(bands=bands, evaluations=checks + lower["evaluations"] + upper["evaluations"], segments=used)
