"""Bound the price of adding usage to one meter within a billing cycle."""

from bisect import bisect_right
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from math import ceil, floor

from .cost import billing_increment, marginal_tiers, quote, round_billable_excess
from .data import identifier, number, versioned


def charge_curve(rate, allowance):
    """Construct a continuous gross charge function in effective usage units."""
    starts, totals, slopes = [Fraction(0)], [Fraction(0)], []

    def add(boundary, slope):
        slopes.append(slope)
        if boundary is not None:
            totals.append(totals[-1] + slope * (boundary - starts[-1]))
            starts.append(boundary)

    if allowance:
        add(allowance, Fraction(0))
    if "tiers" in rate:
        tiers = rate["tiers"]
        if isinstance(tiers, list) and len(tiers) > 256:
            raise ValueError("marginal pricing supports up to 256 tiers")
        for boundary, price, denominator in marginal_tiers(tiers):
            add(None if boundary is None else allowance + Fraction(boundary), Fraction(price) / Fraction(denominator))

    def charge(value):
        index = bisect_right(starts, value) - 1
        if index == len(slopes):
            return totals[index]
        return totals[index] + slopes[index] * (value - starts[index])

    ceiling = starts[-1] if len(slopes) < len(starts) else None
    return starts, ceiling, charge


def difference_bounds(charge, breaks, low, high, quantity, *, integral=False):
    """Bound incremental charges over a continuous or whole-block interval."""
    points = {low}
    if high is not None:
        points.add(high)
    # The marginal price changes slope when either end of the increment crosses a breakpoint.
    for boundary in breaks:
        for crossing in (boundary, boundary - quantity):
            neighboring = (floor(crossing), ceil(crossing)) if integral else (crossing,)
            points.update(point for point in neighboring if point >= low and (high is None or point <= high))
    differences = [charge(start + quantity) - charge(start) for start in points]
    return min(differences), max(differences)


def rounded_difference_bounds(charge, breaks, allowance, increment, low, high, quantity):
    def block_charge(position):
        return charge(allowance + position * increment)

    bounds = []
    if low <= allowance:
        below_end = allowance if high is None else min(high, allowance)
        # Before the allowance, the prior charge is zero and the new charge is monotone.
        bounds.extend(charge(allowance + round_billable_excess(max(0, start + quantity - allowance), increment))
                      for start in (low, below_end))
        if high is not None and high <= allowance:
            return min(bounds), max(bounds)

    left = (max(low, allowance) - allowance) / increment
    right = None if high is None else (high - allowance) / increment
    added = quantity / increment
    whole = floor(added)
    fraction = added - whole
    first, last = ceil(left), None if right is None else ceil(right)
    ranges = [(ceil(left + fraction), last, whole)]
    if fraction:
        # In block k, the extra block is triggered strictly after k - fraction.
        # The exact threshold belongs to the smaller block count.
        ranges.append((first, None if right is None else ceil(right + fraction) - 1, whole + 1))
    block_breaks = [(point - allowance) / increment for point in breaks]
    for first, last, additional in ranges:
        if last is None or first <= last:
            bounds.extend(difference_bounds(block_charge, block_breaks, first, last, additional, integral=True))
    return min(bounds), max(bounds)


def gross_bounds(rate, low, high, quantity):
    if "included" not in rate and "tiers" not in rate and "billing_increment" not in rate:
        return None, "unpriced-quantity"
    allowance = Fraction(number(rate.get("included", 0)))
    raw_increment = billing_increment(rate)
    breaks, ceiling, charge = charge_curve(rate, allowance)
    if ceiling is not None and high is None:
        return None, "unpriced-quantity"
    if raw_increment is None:
        if ceiling is not None and high + quantity > ceiling:
            return None, "unpriced-quantity"
        return difference_bounds(charge, breaks, low, high, quantity), None
    increment = Fraction(raw_increment)
    if ceiling is not None:
        maximum = allowance + round_billable_excess(max(0, high + quantity - allowance), increment)
        if maximum > ceiling:
            return None, "unpriced-quantity"
    return rounded_difference_bounds(charge, breaks, allowance, increment, low, high, quantity), None


def decimal_money(value, *, upper=False):
    """Keep interval endpoints conservative at the input format's decimal precision."""
    scaled, remainder = divmod(value.numerator * 10**30, value.denominator)
    with localcontext(Context(prec=160)):
        return Decimal(scaled + (upper and remainder != 0)).scaleb(-30).normalize()


def marginal_quote(document, profiles, as_of=None):
    versioned(document)
    profile_name, meter = identifier(document["profile"]), identifier(document["meter"])
    unit = document["unit"]
    if not isinstance(unit, str) or not unit:
        raise ValueError("marginal pricing requires a unit")
    current = document["current"]
    if not isinstance(current, dict) or current.keys() != {"low", "high"}:
        raise ValueError("marginal pricing requires a lower and upper usage bound")
    low = Fraction(number(current["low"]))
    high = None if current["high"] is None else Fraction(number(current["high"]))
    if high is not None and high < low:
        raise ValueError("marginal pricing requires ordered usage bounds")
    quantity = number(document["quantity"])
    profile = profiles[profile_name]
    currency = profile["currency"]
    metadata = quote(profiles, {"account": profile_name}, {}, currency, as_of)
    rate = profile["meters"].get(meter)
    if rate is not None and unit != rate["unit"]:
        raise ValueError("usage unit does not match price book unit")
    if not quantity:
        bounds, reason = (Fraction(0), Fraction(0)), None
    elif metadata["stale"]:
        bounds, reason = None, "stale-pricing"
    elif rate is None:
        bounds, reason = None, "unpriced-meter"
    else:
        bounds, reason = gross_bounds(rate, low, high, Fraction(quantity))
    gross, net = dict(low=None, high=None), dict(low=None, high=None)
    if bounds is not None:
        lower, upper = bounds
        credit = Fraction(number(profile.get("credit", 0))) if rate and rate.get("credit_eligible") else 0
        gross = dict(low=decimal_money(lower), high=decimal_money(upper, upper=True))
        net = dict(low=decimal_money(max(Fraction(0), lower - credit)), high=gross["high"])
    return dict(version=1, kind="projected", profile=profile_name, meter=meter, unit=unit,
                currency=currency, quantity=quantity, as_of=metadata["as_of"],
                sources=profile["sources"], gross=gross, net=net,
                status="priced" if bounds is not None else "unknown", reason=reason)
