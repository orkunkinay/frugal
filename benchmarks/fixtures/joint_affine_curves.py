"""Prototype a priced demand curve over several meters per account."""

from fractions import Fraction
from functools import cache

from engine.affine_crossover import curve_points, direction_ranges, priced_arm, validate_range, zero_crossings


def account_curve(account, first, last):
    rates = [priced_arm(meter, first, last) for meter in account["meters"]]
    eligible = [bool(meter["tariff"].get("credit_eligible")) for meter in account["meters"]]
    credit, fee = Fraction(account["credit"]), Fraction(account["fee"])
    knots = [knot for _, boundaries in rates for knot in boundaries]

    @cache
    def sums(point):
        charges = [charge(point) for charge, _ in rates]
        if None in charges:
            return None
        return sum(charges), sum(value for value, applies in zip(charges, eligible, strict=True) if applies)

    def after_credit(point):
        parts = sums(point)
        return None if parts is None else parts[1] - credit

    if credit and any(eligible):
        knots.extend(zero_crossings(after_credit, curve_points(knots, first, last)))

    def cost(point):
        parts = sums(point)
        return None if parts is None else fee + parts[0] - min(parts[1], credit)

    def meter_evaluations():
        return sums.cache_info().misses * len(rates)

    return cost, knots, meter_evaluations


def portfolio_curve(accounts, first, last):
    prepared = [account_curve(account, first, last) for account in accounts]

    def cost(point):
        amounts = [bill(point) for bill, _, _ in prepared]
        return None if None in amounts else sum(amounts)

    return cost, [knot for _, knots, _ in prepared for knot in knots], [work for _, _, work in prepared]


def joint_ranges(baseline, candidate, first, last):
    validate_range(first, last)
    before, left, base_work = portfolio_curve(baseline, first, last)
    after, right, candidate_work = portfolio_curve(candidate, first, last)
    result = direction_ranges(before, after, (*left, *right), first, last)
    return dict(result, meter_evaluations=sum(work() for work in (*base_work, *candidate_work)))
