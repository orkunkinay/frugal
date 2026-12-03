"""Conservative exact intervals for the explicit values tested by interaction screening."""

import ast
from fractions import Fraction

from .cost import billing_increment, marginal_tiers, round_billable_excess
from .data import number

MAX_USAGE = 10**30
MAX_PLACES = 30


def samples(variables):
    intervals = {}
    for name, item in variables.items():
        if item["value"] is None:
            intervals[name] = None
            continue
        values = [number(item["value"]), *(number(value) for value in item.get("sensitivity") or ())]
        places = max(0, *(-value.as_tuple().exponent for value in values))
        intervals[name] = Fraction(min(values)), Fraction(max(values)), places
    return intervals


def decimal_places(value):
    remaining = value.denominator
    twos = fives = 0
    while remaining % 2 == 0:
        twos += 1
        remaining //= 2
    while remaining % 5 == 0:
        fives += 1
        remaining //= 5
    return max(twos, fives) if remaining == 1 else None


def multiply(left, right):
    products = [a * b for a in left[:2] for b in right[:2]]
    return min(products), max(products), left[2] + right[2]


def interval(node, text, variables):
    if isinstance(node, ast.Name):
        return variables[node.id]
    if isinstance(node, ast.Constant):
        value = number(ast.get_source_segment(text, node))
        return Fraction(value), Fraction(value), max(0, -value.as_tuple().exponent)
    if not isinstance(node, ast.BinOp):
        return None
    left, right = interval(node.left, text, variables), interval(node.right, text, variables)
    if left is None or right is None:
        return None
    a, b, left_places = left
    c, d, right_places = right
    if isinstance(node.op, ast.Add):
        low, high, places = a + c, b + d, max(left_places, right_places)
    elif isinstance(node.op, ast.Sub):
        low, high, places = a - d, b - c, max(left_places, right_places)
    elif isinstance(node.op, ast.Mult):
        low, high, places = multiply(left, right)
    else:
        if c != d or not c:
            return None
        reciprocal = 1 / c
        places = decimal_places(reciprocal)
        if places is None:
            return None
        low, high, places = multiply(left, (reciprocal, reciprocal, places))
    # The model evaluates at precision 64 and reports at most 30 decimal places.
    # Within these bounds its inputs and intermediate results are exact.
    if places > MAX_PLACES or max(abs(low), abs(high)) > MAX_USAGE:
        return None
    return low, high, places


def add_usage(prior, term):
    if prior is None or term is None or term[0] < 0:
        return None
    combined = prior[0] + term[0], prior[1] + term[1]
    return combined if combined[1] <= MAX_USAGE else None


def price_segment_inactive(rate, limits):
    if limits is None:
        return False
    low, high = limits
    allowance = Fraction(number(rate.get("included", 0)))
    cutoffs = [allowance]
    finite = True
    if "tiers" in rate:
        for boundary, _, _ in marginal_tiers(rate["tiers"]):
            if boundary is None:
                finite = False
            else:
                cutoffs.append(allowance + Fraction(boundary))
    increment = billing_increment(rate)
    if increment is not None:
        block = Fraction(increment)
        low = allowance + round_billable_excess(max(0, low - allowance), block)
        high = allowance + round_billable_excess(max(0, high - allowance), block)
    if finite and high > cutoffs[-1]:
        return False
    if increment is not None:
        return low == high
    return not any(low < cutoff < high for cutoff in cutoffs)


def credit_pool_inactive(profile, meters, *, complete):
    from .usage_quotes import meter_charges

    credit = Fraction(number(profile["credit"]))
    gross_low = gross_high = Fraction(0)
    for meter, evidence in meters.items():
        rate = profile["meters"].get(meter)
        if rate is None:
            complete = False
            continue
        if not rate.get("credit_eligible", False):
            continue
        if evidence is None or evidence[1] is None or evidence[0] != rate["unit"]:
            complete = False
            continue
        lower, upper = meter_charges(rate, evidence[0], *evidence[1])
        gross_low += lower
        if upper is None:
            complete = False
        else:
            gross_high += upper
    return gross_low >= credit or (complete and gross_high <= credit)


def inactive_credit_scopes(document, available, intervals, groups):
    by_account = {scope: {} for scope, names in groups.items() if len(names) >= 2}
    for (scope, meter), evidence in intervals.items():
        if scope in by_account:
            by_account[scope][meter] = evidence
    for key in document.get("required_meters", {}):
        scope, separator, meter = key.partition("/")
        if separator and scope in by_account:
            by_account[scope].setdefault(meter, None)
    return {scope for scope, evidence in by_account.items()
            if available[scope]["currency"] == document.get("currency")
            and credit_pool_inactive(available[scope], evidence, complete=document.get("coverage") == "complete")}
