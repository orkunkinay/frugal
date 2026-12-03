"""Find budget-decisive readings in a reviewed whole-unit meter range."""

from functools import cache

from engine.data import number
from engine.usage_quotes import quote_usage_bounds

RANK = {"within": 0, "uncertain": 1, "unknown": 1, "above": 2}


def first_rank(evaluate, first, last, threshold):
    if evaluate(last) < threshold:
        return None
    while first < last:
        middle = (first + last) // 2
        if evaluate(middle) >= threshold:
            last = middle
        else:
            first = middle + 1
    return first


def thresholds(document, profiles, key, first, last, as_of):
    if type(first) is not int or type(last) is not int or not 0 <= first <= last <= 10**12:
        raise ValueError("observation search requires an ordered whole-unit range")
    target = document["usage"][key]
    prior = quote_usage_bounds(document, profiles, as_of, require_budget=True)
    status = prior["budget"]["status"]
    recorded = target["value"]
    limits = document.get("usage_bounds", {}).get(key)
    if recorded is not None and (number(recorded) != first or first != last):
        raise ValueError("observation range must respect the exact reviewed reading")
    if limits is not None and (first < number(limits["low"]) or
                               (limits["high"] is not None and last > number(limits["high"]))):
        raise ValueError("observation range must stay within reviewed usage bounds")
    quotes = 1
    if status != "uncertain":
        return dict(thresholds=dict(within_through=last if status == "within" else None,
                                    above_from=first if status == "above" else None), quotes=quotes)
    other_bounds = {meter: value for meter, value in document.get("usage_bounds", {}).items() if meter != key}

    @cache
    def rank(value):
        nonlocal quotes
        usage = dict(document["usage"])
        usage[key] = dict(target, value=value)
        completed = dict(document, usage=usage, usage_bounds=other_bounds)
        result = quote_usage_bounds(completed, profiles, as_of, require_budget=True)
        quotes += 1
        return RANK[result["budget"]["status"]]

    outside = first_rank(rank, first, last, 1)
    within = last if outside is None else outside - 1 if outside > first else None
    above = first_rank(rank, first, last, 2)
    return dict(thresholds=dict(within_through=within, above_from=above), quotes=quotes)
