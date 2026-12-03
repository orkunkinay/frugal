"""Tighten disjoint whole-count intervals constrained by a reviewed total."""


def refine_bounds(bounds, total):
    finite = [(low, total if high is None else min(high, total)) for low, high in bounds]
    floor = sum(low for low, _ in finite)
    ceiling = sum(high for _, high in finite)
    if not floor <= total <= ceiling:
        raise ValueError("outcomes cannot sum to the supplied total")
    return [(max(low, total - (ceiling - high)), min(high, total - (floor - low))) for low, high in finite]
