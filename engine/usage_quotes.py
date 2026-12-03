"""Bound the price of reviewed cumulative usage under monotone dated tariffs."""

from fractions import Fraction
from functools import cache

from .cost import billing_increment, quote, round_billable_excess, usage_by_account
from .data import ZERO, decimal_bound, identifier, number, versioned
from .marginal import charge_curve
from .measurement import measurement


def unpriced_interval(low, high):
    return Fraction(0), None


def prepare_meter_charges(rate, unit):
    if rate is None:
        return unpriced_interval
    if rate["unit"] != unit:
        raise ValueError("usage unit does not match price book unit")
    increment = billing_increment(rate)
    if "included" not in rate and "tiers" not in rate:
        return unpriced_interval
    block = None if increment is None else Fraction(increment)
    allowance = Fraction(number(rate.get("included", 0)))
    ceiling, after_credit = charge_curve(rate, allowance)
    charge, _ = after_credit(0)

    def effective(value):
        value = Fraction(value)
        if block is None:
            return value
        return allowance + round_billable_excess(max(0, value - allowance), block)

    def interval(low, high):
        bottom = effective(low)
        if ceiling is not None:
            bottom = min(bottom, ceiling)
        top = None if high is None else effective(high)
        return charge(bottom), charge(top) if top is not None and (ceiling is None or top <= ceiling) else None

    return interval


def meter_charges(rate, unit, low, high):
    return prepare_meter_charges(rate, unit)(low, high)


def reading_interval(item, limits):
    if limits is not None:
        return limits["low"], limits["high"]
    value = item["value"]
    return (ZERO, None) if value is None else (value, value)


def accounted_bounds(profiles, accounts, usage, bounds, metadata, *, preserve_credit_for=None, curves=None,
                     partitions=None):
    total_low = total_high = Fraction(0)
    remaining_credit = Fraction(0), Fraction(0)
    missing = []
    grouped = usage_by_account(accounts, usage)
    covered, partition_charges = partitions if partitions is not None else ((), {})
    for alias, account in metadata["accounts"].items():
        profile = profiles[accounts[alias]]
        credit = Fraction(number(profile.get("credit", 0)))
        gross_low = gross_high = eligible_low = eligible_high = Fraction(0)
        for lower, upper, eligible in partition_charges.get(alias, ()):
            gross_low += lower
            gross_high += upper
            if eligible:
                eligible_low += lower
                eligible_high += upper
        for meter, item in sorted(grouped.get(alias, {}).items()):
            key = f"{alias}/{meter}"
            if key in covered:
                continue
            low, high = reading_interval(item, bounds.get(key))
            rate = profile["meters"].get(meter)
            if curves is None:
                lower, upper = meter_charges(rate, item["unit"], low, high)
            else:
                lower, upper = curves[key](low, high)
            gross_low += lower
            if upper is None:
                missing.append(key)
            else:
                gross_high += upper
            if rate and rate.get("credit_eligible", False):
                eligible_low += lower
                eligible_high += upper if upper is not None else 0
        applied_low, applied_high = min(eligible_low, credit), min(eligible_high, credit)
        if alias == preserve_credit_for:
            remaining_credit = credit - applied_low, credit - applied_high
        total_low += gross_low - applied_low
        total_high += gross_high - applied_high
        fee = account["fixed"]
        if fee is None:
            missing.append(f"{alias}/fixed")
        else:
            total_low += Fraction(fee)
            total_high += Fraction(fee)
    return total_low, total_high, sorted(missing), remaining_credit


def prepare_usage(document, profiles, as_of, *, require_budget):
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
    return review, accounts, cap, metadata


def budget_status(cap, low, high):
    if cap is None or low is None:
        return "unknown"
    if low > cap:
        return "above"
    if high is not None and high <= cap:
        return "within"
    return "uncertain"


def quote_usage_bounds(document, profiles, as_of=None, *, require_budget=False):
    review, accounts, cap, metadata = prepare_usage(document, profiles, as_of, require_budget=require_budget)
    low = high = None
    missing = []
    bounds = review.get("usage_bounds", {})
    partitions = partition_info = None
    if "usage_partitions" in document:
        from .usage_partitions import priced_partitions, reviewed_partitions

        reviewed = reviewed_partitions(document["usage_partitions"], accounts, review["usage"], bounds)
        applied = 0
        if not metadata["stale"]:
            partitions = priced_partitions(reviewed, profiles, accounts)
            applied = sum(len(values) for values in partitions[1].values())
        partition_info = dict(applied=applied, unapplied=len(reviewed) - applied)
    if not metadata["stale"]:
        low, high, missing, _ = accounted_bounds(profiles, accounts, review["usage"], bounds, metadata,
                                                 partitions=partitions)
        if missing or review["coverage"] != "complete":
            high = None
    status = budget_status(None if cap is None else Fraction(cap), low, high)

    tariffs = {alias: {key: entry[key] for key in ("profile", "retrieved", "sources")}
               for alias, entry in metadata["accounts"].items()}
    result = dict(version=1, kind="projected", scope=review["scope"], coverage=review["coverage"],
                  currency=metadata["currency"], as_of=metadata["as_of"], pricing_stale=bool(metadata["stale"]),
                  tariffs=tariffs, missing_upper=missing, charges=dict(
                      low=None if low is None else decimal_bound(low),
                      high=None if high is None else decimal_bound(high, upper=True)),
                  budget=None if cap is None else dict(limit=cap, status=status))
    if partition_info is not None:
        result["usage_partitions"] = partition_info
    return result



def prepare_budget_evaluator(document, profiles, as_of=None):
    """Reuse validated account metadata and tariff curves for exact reading sets."""
    if "usage_partitions" in document:
        raise ValueError("budget reading plans require independent meter limits")
    review, accounts, cap, metadata = prepare_usage(document, profiles, as_of, require_budget=True)
    if metadata["stale"]:
        return lambda readings: "unknown"
    cap = Fraction(cap)
    accounts = dict(accounts)
    original = review["usage"]
    known = review.get("usage_bounds", {})
    pooled = {name: dict(credit=number(profiles[name].get("credit", 0)), meters={})
              for name in set(accounts.values())}
    curves = {}
    for alias, meters in usage_by_account(accounts, original).items():
        name = accounts[alias]
        rates = profiles[name]["meters"]
        for meter, item in meters.items():
            rate = rates.get(meter)
            curves[f"{alias}/{meter}"] = prepare_meter_charges(rate, item["unit"])
            if rate is not None:
                pooled[name]["meters"][meter] = dict(credit_eligible=bool(rate.get("credit_eligible", False)))

    def assess(readings):
        usage = dict(original)
        bounds = dict(known)
        observed = set()
        for key, reading in readings:
            if key not in original or key in observed:
                raise ValueError("each observed reading must refer to a distinct declared meter")
            value = number(reading)
            low, high = reading_interval(original[key], known.get(key))
            if value < low or (high is not None and value > high):
                raise ValueError("exact reading is outside the reviewed usage limits")
            observed.add(key)
            usage[key] = dict(original[key], value=value)
            bounds.pop(key, None)
        lower, upper, missing, _ = accounted_bounds(pooled, accounts, usage, bounds, metadata, curves=curves)
        if missing or review["coverage"] != "complete":
            upper = None
        return budget_status(cap, lower, upper)

    return assess


def first_status_at_least(evaluate, first, last, wanted):
    if evaluate(last) < wanted:
        return None
    while first < last:
        middle = (first + last) // 2
        if evaluate(middle) >= wanted:
            last = middle
        else:
            first = middle + 1
    return first


def prepare_budget_reading_thresholds(document, profiles, key, first, last, as_of=None):
    """Find whole-unit readings that can settle a budget without re-pricing other usage."""
    if "usage_partitions" in document:
        raise ValueError("budget reading thresholds require independent meter limits")
    if type(first) is not int or type(last) is not int or not 0 <= first <= last <= 10**12:
        raise ValueError("observation search requires an ordered whole-unit range")
    review, accounts, raw_cap, metadata = prepare_usage(document, profiles, as_of, require_budget=True)
    if key not in review["usage"]:
        raise ValueError("observation search requires a declared usage meter")
    alias, separator, meter = key.partition("/")
    if not separator or alias not in accounts:
        raise ValueError("usage meter must reference a declared billing account")
    identifier(meter)
    target = review["usage"][key]
    usage = {meter_key: item for meter_key, item in review["usage"].items() if meter_key != key}
    bounds = review.get("usage_bounds", {})
    low, high = reading_interval(target, bounds.get(key))
    if first < low or (high is not None and last > high):
        raise ValueError("observation range must stay within reviewed usage bounds")
    result = dict(version=1, kind="conditional", scope=review["scope"], currency=metadata["currency"],
                  as_of=metadata["as_of"], budget=raw_cap, meter=key, unit=target["unit"], first=first, last=last,
                  profile=metadata["accounts"][alias]["profile"], pricing_stale=bool(metadata["stale"]),
                  initial_status="unknown", evaluated_readings=0, thresholds=dict(within_through=None, above_from=None))
    if metadata["stale"]:
        return result

    rate = profiles[accounts[alias]]["meters"].get(meter)
    charges = prepare_meter_charges(rate, target["unit"])
    pool = alias if rate and rate.get("credit_eligible", False) else None
    base_low, base_high, missing, (credit_low, credit_high) = accounted_bounds(
        profiles, accounts, usage, bounds, metadata, preserve_credit_for=pool)
    if missing or review["coverage"] != "complete":
        base_high = None
    cap = Fraction(raw_cap)

    def status_for(low, high):
        lower, upper = charges(low, high)
        projected_low = base_low + max(0, lower - credit_low)
        projected_high = None if base_high is None or upper is None else base_high + max(0, upper - credit_high)
        return budget_status(cap, projected_low, projected_high)

    status = status_for(low, high)
    result["initial_status"] = status
    if status == "within":
        result["thresholds"]["within_through"] = last
    elif status == "above":
        result["thresholds"]["above_from"] = first
    else:
        rank = {"within": 0, "uncertain": 1, "above": 2}

        @cache
        def evaluate_reading(amount):
            return rank[status_for(amount, amount)]

        boundary = first_status_at_least(evaluate_reading, first, last, 1)
        if boundary is None:
            result["thresholds"]["within_through"] = last
        elif boundary > first:
            result["thresholds"]["within_through"] = boundary - 1
        result["thresholds"]["above_from"] = first_status_at_least(evaluate_reading, first, last, 2)
        result["evaluated_readings"] = evaluate_reading.cache_info().misses
    return result
