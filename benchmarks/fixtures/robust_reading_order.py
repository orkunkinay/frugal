"""Select a first budget reading with no extra effort on the reviewed scenarios."""

from functools import cache

from engine.usage_quotes import prepare_budget_evaluator, quote_usage_bounds

DECISIVE = {"within", "above"}


def choose_first(document, profiles, candidates, scenarios, as_of, *, prepared=False):
    if not 1 <= len(candidates) <= 8 or not 1 <= len(scenarios) <= 64:
        raise ValueError("compare one to eight readings across one to 64 reviewed scenarios")
    assessor = prepare_budget_evaluator(document, profiles, as_of) if prepared else None
    baseline = (assessor(()) if assessor is not None else
                quote_usage_bounds(document, profiles, as_of, require_budget=True)["budget"]["status"])
    if baseline in DECISIVE:
        return dict(chosen=None, verified_orders=0, strict_paths=0)
    cheap = sorted(candidates, key=lambda key: (candidates[key][2], key))
    first = cheap[0]
    original_bounds = document["usage_bounds"]

    @cache
    def status_for(readings):
        if assessor is not None:
            return assessor(readings)
        usage = dict(document["usage"])
        for meter, value in readings:
            usage[meter] = dict(usage[meter], value=value)
        seen = {meter for meter, _ in readings}
        bounds = {meter: item for meter, item in original_bounds.items() if meter not in seen}
        return quote_usage_bounds(dict(document, usage=usage, usage_bounds=bounds), profiles, as_of)["budget"]["status"]

    def plan(order, actual):
        cost = 0
        observed = set()
        for meter in order:
            observed.add((meter, actual[meter]))
            cost += candidates[meter][2]
            status = status_for(frozenset(observed))
            if status in DECISIVE:
                break
        return cost, status

    control = [plan(cheap, actual) for _, actual in scenarios]
    verified = 1
    best = first, sum(cost * weight for (cost, _), (weight, _) in zip(control, scenarios, strict=True)), 0
    for candidate in cheap[1:]:
        ordering = [candidate, *(meter for meter in cheap if meter != candidate)]
        weighted = improved = 0
        for (weight, actual), (previous, old_status) in zip(scenarios, control, strict=True):
            cost, status = plan(ordering, actual)
            if cost > previous or status != old_status:
                break
            weighted += weight * cost
            improved += cost < previous
        else:
            verified += 1
            if (weighted, candidates[candidate][2], candidate) < (best[1], candidates[best[0]][2], best[0]):
                best = candidate, weighted, improved

    return dict(chosen=best[0], verified_orders=verified, strict_paths=best[2])
