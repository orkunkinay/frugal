"""Bound the price of reviewed cumulative usage under monotone dated tariffs."""

from fractions import Fraction

from .cost import billing_increment, quote, round_billable_excess, usage_by_account
from .data import ZERO, decimal_bound, number, versioned
from .marginal import charge_curve
from .measurement import measurement


def meter_charges(rate, unit, low, high):
    if rate is None:
        return Fraction(0), None
    if rate["unit"] != unit:
        raise ValueError("usage unit does not match price book unit")
    increment = billing_increment(rate)
    if "included" not in rate and "tiers" not in rate:
        return Fraction(0), None
    block = None if increment is None else Fraction(increment)
    allowance = Fraction(number(rate.get("included", 0)))
    ceiling, after_credit = charge_curve(rate, allowance)
    charge, _ = after_credit(0)

    def effective(value):
        value = Fraction(value)
        if block is None:
            return value
        return allowance + round_billable_excess(max(0, value - allowance), block)

    bottom = effective(low)
    if ceiling is not None:
        bottom = min(bottom, ceiling)
    top = None if high is None else effective(high)
    return charge(bottom), charge(top) if top is not None and (ceiling is None or top <= ceiling) else None


def accounted_bounds(profiles, accounts, usage, bounds, metadata):
    total_low = total_high = Fraction(0)
    missing = []
    for alias, meters in sorted(usage_by_account(accounts, usage).items()):
        profile = profiles[accounts[alias]]
        credit = Fraction(number(profile.get("credit", 0)))
        gross_low = gross_high = eligible_low = eligible_high = Fraction(0)
        for meter, item in sorted(meters.items()):
            key = f"{alias}/{meter}"
            value = item["value"]
            low = ZERO if value is None else value
            high = value
            if key in bounds:
                low, high = bounds[key]["low"], bounds[key]["high"]
            rate = profile["meters"].get(meter)
            lower, upper = meter_charges(rate, item["unit"], low, high)
            gross_low += lower
            if upper is None:
                missing.append(key)
            else:
                gross_high += upper
            if rate and rate.get("credit_eligible", False):
                eligible_low += lower
                eligible_high += upper if upper is not None else 0
        total_low += gross_low - min(eligible_low, credit)
        total_high += gross_high - min(eligible_high, credit)
    for alias, account in metadata["accounts"].items():
        fee = account["fixed"]
        if fee is None:
            missing.append(f"{alias}/fixed")
        else:
            total_low += Fraction(fee)
            total_high += Fraction(fee)
    return total_low, total_high, sorted(missing)


def quote_usage_bounds(document, profiles, as_of=None, *, require_budget=False):
    versioned(document)
    if document.get("kind") != "measured" or document.get("coverage") not in ("partial", "complete"):
        raise ValueError("usage bounds require reviewed measured usage and explicit coverage")
    accounts = document["accounts"]
    if not isinstance(accounts, dict) or not accounts:
        raise ValueError("usage bounds require at least one billing account")
    review = measurement(document)
    if require_budget and "budget" not in document:
        raise ValueError("budget enforcement requires a declared budget")
    cap = number(document["budget"]) if "budget" in document else None
    metadata = quote(profiles, accounts, {}, document["currency"], as_of)
    low, high = None, None
    status, missing = "unknown", []
    if not metadata["stale"]:
        low, high, missing = accounted_bounds(profiles, accounts, review["usage"], review.get("usage_bounds", {}), metadata)
        if missing or review["coverage"] != "complete":
            high = None
        if cap is not None:
            threshold = Fraction(cap)
            if low > threshold:
                status = "above"
            elif high is not None and high <= threshold:
                status = "within"
            else:
                status = "uncertain"

    tariffs = {alias: {key: entry[key] for key in ("profile", "retrieved", "sources")}
               for alias, entry in metadata["accounts"].items()}
    return dict(version=1, kind="projected", scope=review["scope"], coverage=review["coverage"],
                currency=metadata["currency"], as_of=metadata["as_of"], pricing_stale=bool(metadata["stale"]),
                tariffs=tariffs, missing_upper=missing, charges=dict(
                    low=None if low is None else decimal_bound(low),
                    high=None if high is None else decimal_bound(high, upper=True)),
                budget=None if cap is None else dict(limit=cap, status=status))
