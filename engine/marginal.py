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

    def after_credit(remaining):
        if not remaining:
            return charge, starts
        index = bisect_right(totals, remaining) - 1
        crossings = starts
        if index < len(slopes) and slopes[index]:
            threshold = starts[index] + (remaining - totals[index]) / slopes[index]
            crossings = [*starts, threshold]

        def clipped(value):
            return max(0, charge(value) - remaining)

        return clipped, crossings

    ceiling = starts[-1] if len(slopes) < len(starts) else None
    return ceiling, after_credit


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


def price_bounds(rate, low, high, quantity, most_credit, least_credit):
    if "included" not in rate and "tiers" not in rate and "billing_increment" not in rate:
        return None, None, "unpriced-quantity"
    allowance = Fraction(number(rate.get("included", 0)))
    raw_increment = billing_increment(rate)
    block = None if raw_increment is None else Fraction(raw_increment)
    ceiling, after_credit = charge_curve(rate, allowance)
    if ceiling is not None:
        if high is None:
            return None, None, "unpriced-quantity"
        maximum = high + quantity
        if block is not None:
            maximum = allowance + round_billable_excess(max(0, maximum - allowance), block)
        if maximum > ceiling:
            return None, None, "unpriced-quantity"

    def interval(credit):
        charge, breaks = after_credit(credit)
        if block is None:
            return difference_bounds(charge, breaks, low, high, quantity)
        return rounded_difference_bounds(charge, breaks, allowance, block, low, high, quantity)

    gross = interval(0)
    with_most_credit = interval(most_credit) if most_credit else gross
    if least_credit == most_credit:
        with_least_credit = with_most_credit
    else:
        with_least_credit = interval(least_credit) if least_credit else gross
    return gross, (with_most_credit[0], with_least_credit[1]), None


def decimal_money(value, *, upper=False):
    """Keep interval endpoints conservative at the input format's decimal precision."""
    scaled, remainder = divmod(value.numerator * 10**30, value.denominator)
    with localcontext(Context(prec=160)):
        return Decimal(scaled + (upper and remainder != 0)).scaleb(-30).normalize()


def numeric_bounds(bounds, label):
    if not isinstance(bounds, dict) or bounds.keys() != {"low", "high"}:
        raise ValueError(f"marginal pricing requires a lower and upper {label} bound")
    low = Fraction(number(bounds["low"]))
    high = None if bounds["high"] is None else Fraction(number(bounds["high"]))
    if high is not None and high < low:
        raise ValueError(f"marginal pricing requires ordered {label} bounds")
    return low, high


def serialize_bounds(bounds):
    if bounds is None:
        return dict(low=None, high=None)
    return dict(low=decimal_money(bounds[0]), high=decimal_money(bounds[1], upper=True))


def marginal_quote(document, profiles, as_of=None):
    versioned(document)
    profile_name, meter = identifier(document["profile"]), identifier(document["meter"])
    unit = document["unit"]
    if not isinstance(unit, str) or not unit:
        raise ValueError("marginal pricing requires a unit")
    low, high = numeric_bounds(document["current"], "usage")
    other_low, other_high = numeric_bounds(document.get("other_eligible_gross", {"low": 0, "high": None}),
                                           "other eligible charge")
    quantity = number(document["quantity"])
    profile = profiles[profile_name]
    currency = profile["currency"]
    metadata = quote(profiles, {"account": profile_name}, {}, currency, as_of)
    rate = profile["meters"].get(meter)
    if rate is not None and unit != rate["unit"]:
        raise ValueError("usage unit does not match price book unit")
    if not quantity:
        gross = net = (0, 0)
        reason = None
    elif metadata["stale"]:
        gross, net, reason = None, None, "stale-pricing"
    elif rate is None:
        gross, net, reason = None, None, "unpriced-meter"
    else:
        credit = Fraction(number(profile.get("credit", 0))) if rate.get("credit_eligible") else 0
        most = max(0, credit - other_low)
        least = 0 if other_high is None else max(0, credit - other_high)
        gross, net, reason = price_bounds(rate, low, high, Fraction(quantity), most, least)
    return dict(version=1, kind="projected", profile=profile_name, meter=meter, unit=unit,
                currency=currency, quantity=quantity, as_of=metadata["as_of"],
                sources=profile["sources"], gross=serialize_bounds(gross), net=serialize_bounds(net),
                status="priced" if gross is not None else "unknown", reason=reason)
