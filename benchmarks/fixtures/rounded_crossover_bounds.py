"""Prototype price direction certificates for rounded billing quantities."""

from fractions import Fraction

from engine.affine_crossover import checked_usage, crossover, rational, validate_range
from engine.cost import billing_increment, marginal_tiers, round_billable_excess
from engine.marginal import charge_curve


def prepare_rounding(variant, first, last):
    original = variant["tariff"]
    offset, slope = checked_usage(variant, first, last)
    fixed, credit = (rational(variant[field]) for field in ("fixed", "residual_credit"))
    if not ("included" in original or "tiers" in original):
        return None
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
    price, _ = after_credit(credit)
    surcharge = Fraction(0)
    if block is not None and maximum > allowance:
        surcharge = block * max(Fraction(amount) / Fraction(per) for _, amount, per in marginal_tiers(rate["tiers"]))

    def exact_cost(point):
        return fixed + price(effective(offset + slope * point))

    return dict(variant, tariff=rate, fixed=fixed), surcharge, exact_cost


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
        if lo == "higher":
            label = "higher"
        elif hi == "lower":
            label = "lower"
        else:
            label = "same" if lo == hi == "same" else "unknown"
        append_band(result, max(a, c), min(b, d), label)
        left += b <= d
        right += d <= b
    return result


def certified_ranges(baseline, candidate, first, last, budget):
    validate_range(first, last)
    if type(budget) is not int or not 0 <= budget <= 1024:
        raise ValueError("refinement budget must be 0–1024 points")
    left = prepare_rounding(baseline, first, last)
    right = prepare_rounding(candidate, first, last)
    if left is None or right is None:
        return dict(bands=[[first, last, "unknown"]], unresolved_points=last - first + 1,
                    exact_evaluations=0, analytic_evaluations=0)
    if baseline == candidate:
        return dict(bands=[[first, last, "same"]], unresolved_points=0, exact_evaluations=0, analytic_evaluations=0)
    before, before_extra, exact_before = left
    after, after_extra, exact_after = right
    lower = crossover(dict(before, fixed=before["fixed"] + before_extra), after, first, last)
    upper = crossover(before, dict(after, fixed=after["fixed"] + after_extra), first, last)
    analytic = lower["evaluations"] + upper["evaluations"]
    bands = envelope_bands(lower["bands"], upper["bands"])

    unresolved = sorted((high - low + 1, low) for low, high, label in bands if label == "unknown")
    selected = set()
    spent = 0
    for width, low in unresolved:
        if spent + width > budget:
            break
        spent += width
        selected.add(low)
    result = []
    unresolved_points = 0
    for low, high, label in bands:
        if low not in selected:
            append_band(result, low, high, label)
            if label == "unknown":
                unresolved_points += high - low + 1
            continue
        for point in range(low, high + 1):
            difference = exact_after(point) - exact_before(point)
            append_band(result, point, point, "higher" if difference > 0 else "lower" if difference < 0 else "same")
    return dict(bands=result, unresolved_points=unresolved_points, exact_evaluations=spent, analytic_evaluations=analytic)
