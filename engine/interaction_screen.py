"""Suggest a few equation and tariff interactions before simulating scenarios."""

import ast
from collections import defaultdict
from itertools import combinations, product

from .cost import pricing_date
from .data import calendar_date, identifier, number, versioned
from .model import expression


def bracketed(variables):
    names = set()
    for name, item in variables.items():
        identifier(name)
        bounds = item.get("sensitivity")
        if bounds is None:
            continue
        if not isinstance(bounds, list) or len(bounds) != 2:
            raise ValueError("interaction screening requires two sensitivity endpoints")
        low, high = map(number, bounds)
        central = item["value"]
        if high < low or (central is not None and not low <= number(central) <= high):
            raise ValueError("sensitivity endpoints must bracket the central value")
        if high > low:
            names.add(name)
    return names


def expression_affinity(node, active, reasons):
    if isinstance(node, ast.Name):
        return {node.id} if node.id in active else set()
    if not isinstance(node, ast.BinOp):
        return set()
    left = expression_affinity(node.left, active, reasons)
    right = expression_affinity(node.right, active, reasons)
    if isinstance(node.op, (ast.Mult, ast.Div)):
        for a, b in product(left, right):
            if a != b:
                reasons[tuple(sorted((a, b)))].add("nonlinear-term")
    if isinstance(node.op, ast.Div):
        for pair in combinations(sorted(right), 2):
            reasons[pair].add("nonlinear-term")
    return left | right


def fresh_profiles(accounts, profiles, date):
    result = {}
    for alias, name in accounts.items():
        identifier(alias)
        registered = (profiles or {}).get(identifier(name))
        if registered is not None and 0 <= (date - calendar_date(registered["retrieved"])).days <= registered.get("valid_days", 90):
            result[alias] = registered
    return result


def suggest_pairs(document, profiles=None, as_of=None, *, limit=3, prune_inactive=False):
    versioned(document)
    if type(limit) is not int or not 1 <= limit <= 8:
        raise ValueError("choose a pair limit between 1 and 8")
    variables, terms = document.get("variables", {}), document["terms"]
    metrics, accounts = document.get("metrics", {}), document["accounts"]
    if (not isinstance(variables, dict) or not isinstance(terms, list) or not isinstance(metrics, dict)
            or len(variables) > 100 or len(terms) > 200 or len(metrics) > 200
            or not isinstance(accounts, dict) or not 1 <= len(accounts) <= 100):
        raise ValueError("interaction screening exceeds the supported model shape or limits")
    active = bracketed(variables)
    reasons = defaultdict(set)
    by_meter = defaultdict(set)
    meter_intervals = {}
    inactive_meters = 0
    if prune_inactive:
        from .interaction_intervals import add_usage, inactive_credit_scopes, interval, price_segment_inactive, samples

        variable_intervals = samples(variables)

    def inspect(term, key=None):
        names = set()
        text = term["expression"]

        def scan(node):
            names.update(expression_affinity(node, active, reasons))
            if prune_inactive and key is not None:
                unit = term["unit"]
                prior_unit, prior = meter_intervals.get(key, (unit, (0, 0)))
                bounds = interval(node, text, variable_intervals) if unit == prior_unit else None
                meter_intervals[key] = prior_unit, add_usage(prior, bounds)

        expression(text, variables, on_syntax=scan)
        return names

    for term in terms:
        scope, separator, meter = term["meter"].partition("/")
        if not separator or scope not in accounts:
            raise ValueError("interaction terms must reference a declared account")
        key = scope, identifier(meter)
        by_meter[key].update(inspect(term, key))
    for metric in metrics.values():
        inspect(metric)

    available = fresh_profiles(accounts, profiles, pricing_date(as_of))
    credit_variables = defaultdict(set)
    for (scope, meter), names in by_meter.items():
        profile = available.get(scope)
        rate = profile["meters"].get(meter) if profile else None
        if rate is None:
            continue
        if len(names) >= 2 and (number(rate.get("included", 0)) or len(rate.get("tiers", ())) > 1 or "billing_increment" in rate):
            inactive = False
            if prune_inactive:
                unit, bounds = meter_intervals[scope, meter]
                inactive = unit == rate["unit"] and price_segment_inactive(rate, bounds)
            if inactive:
                inactive_meters += 1
            else:
                for pair in combinations(sorted(names), 2):
                    reasons[pair].add("meter-pricing")
        if rate.get("credit_eligible") and number(profile.get("credit", 0)):
            credit_variables[scope].update(names)
    inactive_pools = inactive_credit_scopes(document, available, meter_intervals, credit_variables) if prune_inactive else set()
    for scope, names in credit_variables.items():
        if scope not in inactive_pools:
            for pair in combinations(sorted(names), 2):
                reasons[pair].add("account-credit")

    ordered = sorted(reasons, key=lambda pair: (-len(reasons[pair]), "nonlinear-term" not in reasons[pair], pair))
    pairs = [dict(variables=list(pair), reasons=sorted(reasons[pair])) for pair in ordered[:limit]]
    report = dict(version=1, kind="structural-screen", scope=document["scope"], eligible_pairs=len(ordered),
                  omitted=max(0, len(ordered) - limit), price_scopes_skipped=sorted(accounts.keys() - available.keys()),
                  pairs=pairs)
    if prune_inactive:
        report["inactive_meters"] = inactive_meters
        report["inactive_credit_pools"] = len(inactive_pools)
    return report
