"""Rank possible first budget readings under explicitly supplied scenario weights."""

from fractions import Fraction

from engine.usage_quotes import prepare_budget_reading_thresholds, quote_usage_bounds


def next_reading(document, profiles, candidates, scenarios, as_of):
    if not 1 <= len(candidates) <= 8 or not 1 <= len(scenarios) <= 64:
        raise ValueError("compare one to eight readings across one to 64 explicit scenarios")
    for weight, values in scenarios:
        if type(weight) is not int or not 1 <= weight <= 10**6 or set(values) != set(candidates):
            raise ValueError("each scenario needs a positive weight and every candidate reading")
        for key, (first, last, effort) in candidates.items():
            value = values[key]
            if type(value) is not int or not first <= value <= last or type(effort) is not int or effort <= 0:
                raise ValueError("candidate readings and effort must satisfy their reviewed ranges")
    known = quote_usage_bounds(document, profiles, as_of, require_budget=True)["budget"]["status"]
    if known in {"within", "above"}:
        return dict(chosen=None, scores={})
    scores = {}
    for key, (first, last, _) in sorted(candidates.items()):
        boundaries = prepare_budget_reading_thresholds(document, profiles, key, first, last, as_of)["thresholds"]
        inside, outside = boundaries["within_through"], boundaries["above_from"]
        scores[key] = sum(weight for weight, values in scenarios
                          if (inside is not None and values[key] <= inside) or (outside is not None and values[key] >= outside))
    chosen = min(scores, key=lambda key: (-Fraction(scores[key], candidates[key][2]), candidates[key][2], key))
    return dict(chosen=chosen if scores[chosen] else None, scores=scores)
