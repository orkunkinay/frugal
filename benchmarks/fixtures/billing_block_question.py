"""Prototype an exact, low-disclosure question about already-paid usage."""

from fractions import Fraction

from engine.cost import billing_increment, marginal_tiers
from engine.data import currency_code, decimal_bound, number, versioned


def exact_string(value):
    decimal = decimal_bound(value)
    return format(decimal, "f") if Fraction(decimal) == value else None


def decide(document):
    versioned(document)
    currency_code(document["currency"])
    original = Fraction(number(document["baseline"]))
    candidate = Fraction(number(document["candidate"]))
    outside = Fraction(number(document["independent_delta"], signed=True))
    effort = Fraction(number(document["evidence_effort"]))
    active_credit = number(document.get("active_credit", 0))
    rate = document["meter"]
    allowance = Fraction(number(rate.get("included", 0)))
    tiers = rate.get("tiers", ())
    if (min(original, candidate) < allowance or active_credit and rate.get("credit_eligible", False)
            or len(tiers) != 1 or tiers[0]["up_to"] is not None):
        return None
    increment = billing_increment(rate)
    if increment is None:
        return None
    block = Fraction(increment)
    _, price, per = next(marginal_tiers(tiers))
    block_cost = block * Fraction(price) / Fraction(per)
    whole, remainder = divmod(abs(candidate - original), block)
    sign = 1 if candidate >= original else -1
    enough = outside + sign * whole * block_cost
    short = enough + sign * block_cost if remainder else enough
    low, high = sorted((enough, short))
    # Either existing choice has a worst-case regret equal to one end of
    # the interval. A perfect answer saves at most the cheaper of the two.
    gain = min(-low, high) if low < 0 < high else Fraction(0)
    low_text, high_text, gain_text = map(exact_string, (low, high, gain))
    if None in (low_text, high_text, gain_text):
        return None
    query = None
    if gain > effort:
        query = dict(base_variant="baseline" if sign > 0 else "candidate",
                     minimum_headroom=exact_string(remainder), if_enough=exact_string(enough),
                     if_short=exact_string(short))
    return dict(low=low_text, high=high_text, worst_case_gain_ceiling=gain_text, query=query)
