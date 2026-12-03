"""Exact price-direction ranges for reviewed affine usage."""

from fractions import Fraction
from functools import cache
from math import ceil, floor

from .cost import billing_increment, pricing_date, quote
from .data import identifier, number, versioned
from .marginal import charge_curve
from .measurement import metrics


def rational(value, *, signed=False):
    return value if isinstance(value, Fraction) else Fraction(number(value, signed=signed))


def checked_usage(variant, first, last):
    offset, slope = (rational(variant[field], signed=True) for field in ("offset", "slope"))
    endpoints = [offset + slope * point for point in (first, last)]
    if min(endpoints) < 0 or max(endpoints) > 10**30:
        raise ValueError("modeled usage is outside the supported range")
    return offset, slope


def priced_arm(variant, first, last):
    rate = variant["tariff"]
    offset, slope = checked_usage(variant, first, last)
    fixed, credit = (rational(variant[field]) for field in ("fixed", "residual_credit"))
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


def validate_range(first, last):
    if type(first) is not int or type(last) is not int or not 0 <= first <= last <= 10**12:
        raise ValueError("supply an ordered whole-demand range")


def crossover(baseline, candidate, first, last):
    validate_range(first, last)
    before, left_knots = priced_arm(baseline, first, last)
    after, right_knots = priced_arm(candidate, first, last)
    return direction_ranges(before, after, (*left_knots, *right_knots), first, last)


def curve_points(knots, first, last):
    return sorted({first, last, *(point for point in knots if first < point < last)})


def zero_crossings(evaluate, points):
    for low, high in zip(points, points[1:]):
        start, end = evaluate(low), evaluate(high)
        if start is not None and end is not None and start * end < 0:
            yield low - start * (high - low) / (end - start)


def direction_ranges(before, after, knots, first, last):
    points = curve_points(knots, first, last)

    @cache
    def delta(point):
        left, right = before(point), after(point)
        return None if left is None or right is None else right - left

    crossings = list(zero_crossings(delta, points))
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


def fixed_charges(accounts, profiles, target_account, target_rate):
    total, residual = Fraction(0), Fraction(0)
    for alias, account in accounts.items():
        profile = profiles[account["profile"]]
        gross = eligible = Fraction(0)
        for meter, line in account["meters"].items():
            rate = profile["meters"][meter]
            allowance = Fraction(number(rate.get("included", 0)))
            ceiling, after_credit = charge_curve(rate, allowance)
            charge, _ = after_credit(0)
            amount = (allowance + Fraction(line["billable_quantity"]) if "billable_quantity" in line
                      else Fraction(line["value"]))
            if ceiling is not None and amount > ceiling:
                return None
            value = charge(amount)
            gross += value
            if rate.get("credit_eligible", False):
                eligible += value
        credit = Fraction(number(profile.get("credit", 0)))
        total += Fraction(account["fixed"]) + gross - min(eligible, credit)
        if alias == target_account and target_rate.get("credit_eligible", False):
            residual = max(Fraction(0), credit - eligible)
    return total, residual


def prepare_arm(arm, profiles, currency, date, first, last):
    coverage = arm.get("coverage", "partial")
    accounts, target, fixed_usage = arm["accounts"], arm["variable_meter"], arm["fixed_usage"]
    if coverage not in ("partial", "complete") or not isinstance(accounts, dict) or not 1 <= len(accounts) <= 16:
        raise ValueError("comparison requires declared coverage and 1–16 accounts per workload")
    if not isinstance(fixed_usage, dict) or len(fixed_usage) > 100 or target["meter"] in fixed_usage:
        raise ValueError("fixed usage must exclude the varying meter")
    alias, sep, meter = target["meter"].partition("/")
    if not sep or alias not in accounts or not isinstance(target["unit"], str) or not target["unit"]:
        raise ValueError("varying meter requires a declared account and unit")
    identifier(meter)
    variable = dict(offset=target["offset"], slope=target["per_demand"])
    checked_usage(variable, first, last)
    cost = quote(profiles, accounts, metrics(fixed_usage), currency, date)
    tariff = profiles[accounts[alias]]["meters"].get(meter)
    blockers = []
    if coverage != "complete":
        blockers.append("incomplete-coverage")
    if cost["stale"]:
        blockers.append("stale-pricing")
    if cost["unknown"]:
        blockers.append("unknown-fixed-usage")
    if tariff is None or not ("tiers" in tariff or "included" in tariff):
        blockers.append("unpriced-variable-meter")
    elif tariff["unit"] != target["unit"]:
        raise ValueError("varying meter unit must match the price book")
    elif billing_increment(tariff) is not None:
        blockers.append("rounded-variable-meter")
    evidence = dict(meter=target["meter"], blockers=blockers, accounts={
        name: {key: lines[key] for key in ("profile", "retrieved", "sources")} for name, lines in cost["accounts"].items()
    })
    if blockers:
        return None, evidence
    fixed = fixed_charges(cost["accounts"], profiles, alias, tariff)
    if fixed is None:
        blockers.append("unknown-fixed-usage")
        return None, evidence
    base, remaining = fixed
    return dict(variable, tariff=tariff, fixed=base, residual_credit=remaining), evidence


def compare_meter_demand(document, profiles, as_of=None):
    """Price a whole-demand range with one varying meter per workload."""
    versioned(document)
    demand = document["demand"]
    first, last = demand["first"], demand["last"]
    validate_range(first, last)
    if not all(isinstance(value, str) and value for value in (document["scope"], demand["unit"])):
        raise ValueError("whole-demand comparison requires a scope and demand unit")
    date = pricing_date(as_of)
    currency = document["currency"]
    prepared = {name: prepare_arm(document[name], profiles, currency, date, first, last)
                for name in ("baseline", "candidate")}
    baseline, candidate = (prepared[name][0] for name in ("baseline", "candidate"))
    result = (dict(bands=[[first, last, "unknown"]], evaluations=0) if baseline is None or candidate is None
              else crossover(baseline, candidate, first, last))
    return dict(version=1, kind="projected", scope=document["scope"], currency=currency, as_of=date.isoformat(),
                demand=dict(first=first, last=last, unit=demand["unit"]), evaluations=result["evaluations"],
                bands=[dict(first=low, last=high, direction=direction) for low, high, direction in result["bands"]],
                pricing={name: evidence for name, (_, evidence) in prepared.items()})
