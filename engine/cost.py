"""Deterministic monthly price calculation, independent of CLI and source discovery."""

from collections import defaultdict
from datetime import date, datetime
from decimal import localcontext

from .data import ZERO, calendar_date, currency_code, identifier, number, versioned


def prices(book, overrides=None):
    versioned(book)
    profiles = dict(book["profiles"])
    if overrides is not None:
        versioned(overrides)
        # A complete local profile makes its allowance and credit assumptions reviewable.
        profiles.update(overrides["profiles"])
    return profiles


def meter_charge(rate, usage):
    return charge_meter(rate, usage)[:3]


def charge_meter(rate, usage):
    if "billing_increment" not in rate:
        return calculate_meter(rate, usage)
    # Preserve a small amount above an allowance even when the amount and
    # allowance occupy the full supported decimal range.
    with localcontext() as context:
        context.prec = 96
        return calculate_meter(rate, usage)


def billing_increment(rate):
    if "billing_increment" not in rate:
        return None
    if "tiers" not in rate:
        raise ValueError("billing increment requires explicit price tiers")
    increment = number(rate["billing_increment"])
    if not increment:
        raise ValueError("billing increment must be positive")
    return increment


def round_billable_excess(excess, increment):
    used, fraction = excess.as_integer_ratio()
    block, scale = increment.as_integer_ratio()
    blocks, tail = divmod(used * scale, fraction * block)
    return increment * (blocks + (tail != 0))


def marginal_tiers(tiers):
    if not isinstance(tiers, list) or not tiers:
        raise ValueError("tiers must be a nonempty array")
    previous = ZERO
    for index, tier in enumerate(tiers):
        price = number(tier["price"])
        per = number(tier.get("per", 1))
        if not per:
            raise ValueError("rate denominator must be positive")
        boundary = tier["up_to"]
        if boundary is None:
            if index != len(tiers) - 1:
                raise ValueError("unlimited tier must be last")
        else:
            boundary = number(boundary)
            if boundary <= previous:
                raise ValueError("tier boundaries must increase")
            previous = boundary
        yield boundary, price, per


def calculate_meter(rate, usage):
    allowance = number(rate.get("included", 0))
    remaining = max(ZERO, allowance - usage) if "included" in rate else None
    actual_excess = excess = max(ZERO, usage - allowance)
    billable = None
    increment = billing_increment(rate)
    if increment is not None:
        billable = excess = round_billable_excess(excess, increment)
    if "tiers" not in rate:
        return (None if excess or "included" not in rate else ZERO), remaining, actual_excess, billable

    cost = ZERO
    previous = ZERO
    for boundary, price, per in marginal_tiers(rate["tiers"]):
        if boundary is None:
            cost += excess * price / per
            excess = ZERO
            continue
        units = min(excess, boundary - previous)
        cost += units * price / per
        excess -= units
        previous = boundary
    return (cost if not excess else None), remaining, actual_excess, billable


def pricing_date(as_of):
    if as_of is None:
        return date.today()
    if isinstance(as_of, date) and not isinstance(as_of, datetime):
        return as_of
    return calendar_date(as_of)


def quote(profiles, accounts, usage, currency, as_of=None):
    with localcontext() as context:
        context.prec = 36
        return _quote(profiles, accounts, usage, currency, pricing_date(as_of))


def usage_by_account(accounts, usage):
    by_account = defaultdict(dict)
    for key, item in usage.items():
        scope, sep, meter = key.partition("/")
        if not sep or scope not in accounts:
            raise ValueError("meter must reference a declared billing account")
        by_account[scope][identifier(meter)] = item
    return by_account


def _quote(profiles, accounts, usage, currency, as_of):
    currency_code(currency)
    known = ZERO
    unknown = []
    stale = []
    report = {}
    by_account = usage_by_account(accounts, usage)
    for scope, profile_name in sorted(accounts.items()):
        identifier(scope)
        profile = profiles[identifier(profile_name)]
        if profile["currency"] != currency:
            raise ValueError("quotes require one currency; supply explicit converted rates")
        retrieved = calendar_date(profile["retrieved"])
        ttl = profile.get("valid_days", 90)
        if type(ttl) is not int or not 1 <= ttl <= 365:
            raise ValueError("pricing validity must be 1–365 days")
        if (as_of - retrieved).days not in range(ttl + 1):
            stale.append(scope)
        sources = profile["sources"]
        if not isinstance(sources, list) or not sources or any(not isinstance(s, str) or not s for s in sources):
            raise ValueError("pricing source is required")
        meters = profile["meters"]
        lines = {}
        gross = ZERO
        eligible = ZERO
        fee = profile.get("fixed")
        if fee is None:
            unknown.append(scope + "/fixed")
        else:
            fee = number(fee)
        for meter, item in sorted(by_account[scope].items()):
            rate = meters.get(meter)
            amount = item["value"]
            if amount is not None:
                amount = number(amount)
            if rate is not None and item["unit"] != rate["unit"]:
                raise ValueError("usage unit does not match price book unit")
            cost = remaining = excess = billable = None
            if rate is not None and amount is not None:
                cost, remaining, excess, billable = charge_meter(rate, amount)
            elif rate is not None and ("tiers" in rate or "billing_increment" in rate):
                charge_meter(rate, ZERO)
            if cost is None:
                unknown.append(scope + "/" + meter)
            else:
                gross += cost
                if rate.get("credit_eligible", False):
                    eligible += cost
            lines[meter] = dict(value=amount, unit=item["unit"], cost=cost,
                                allowance_remaining=remaining, beyond_included=excess)
            if rate is not None and "billing_increment" in rate:
                lines[meter]["billable_quantity"] = billable
        credit = min(eligible, number(profile.get("credit", 0)))
        subtotal = (fee if fee is not None else ZERO) + gross - credit
        known += subtotal
        report[scope] = dict(profile=profile_name, known_subtotal=subtotal, fixed=fee,
                             credit_applied=credit, meters=lines, sources=sources, retrieved=retrieved)
    return dict(currency=currency, as_of=as_of, known_subtotal=known,
                modeled_total=None if unknown else known, unknown=unknown, stale=stale, accounts=report)
