"""Exact priced demand curves over several meters per account."""

from fractions import Fraction
from functools import cache

from .affine_crossover import (
    compare_demand, curve_points, direction_ranges, fixed_account_charges, prepare_price_scope, priced_arm,
    priced_variable, validate_range, zero_crossings,
)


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


def prepare_joint_arm(arm, profiles, currency, date, first, last):
    targets = arm["variable_meters"]
    if not isinstance(targets, dict) or not 1 <= len(targets) <= 16:
        raise ValueError("joint demand requires 1–16 varying meters per workload")
    accounts, evidence = prepare_price_scope(arm, targets, profiles, currency, date)
    evidence["meters"] = sorted(targets)
    variable_meters = {key: [] for key in accounts}
    blockers = evidence["blockers"]
    for key in sorted(targets):
        alias, variable, blocker = priced_variable(key, targets[key], arm["accounts"], profiles, first, last)
        if blocker:
            if blocker not in blockers:
                blockers.append(blocker)
        else:
            variable_meters[alias].append(variable)
    if blockers:
        return None, evidence
    prepared = []
    for alias, account in accounts.items():
        fixed = fixed_account_charges(account, profiles[account["profile"]])
        if fixed is None:
            blockers.append("unknown-fixed-usage")
            return None, evidence
        fee, credit = fixed
        prepared.append(dict(fee=fee, credit=credit, meters=variable_meters[alias]))
    return prepared, evidence


def compare_joint_meter_demand(document, profiles, as_of=None):
    result = compare_demand(document, profiles, as_of, prepare_joint_arm, joint_ranges)
    result.setdefault("meter_evaluations", 0)
    return result
