"""Prototype exact refinement between rounded-price boundaries."""

from fractions import Fraction
from math import ceil, floor

from engine.affine_crossover import crossover, rational
from engine.cost import billing_increment
from .rounded_crossover_bounds import append_band, certified_ranges, prepare_rounding


def block_boundaries(variant, first, last, limit):
    rate = variant["tariff"]
    increment = billing_increment(rate)
    if increment is None:
        return []
    block = Fraction(increment)
    allowance = rational(rate.get("included", 0))
    offset, slope = (rational(variant[key], signed=True) for key in ("offset", "slope"))
    if not slope:
        return []

    def blocks(point):
        return ceil(max(0, offset + slope * point - allowance) / block)

    if min(last - first + 1, abs(blocks(first) - blocks(last)) + 1) > limit:
        return None
    boundaries = []
    point = first
    while point <= last:
        size = blocks(point)
        if slope > 0:
            next_point = floor((allowance + size * block - offset) / slope) + 1
        elif size:
            next_point = ceil((offset - allowance - (size - 1) * block) / -slope)
        else:
            break
        if next_point > last:
            break
        boundaries.append(next_point)
        point = next_point
    return boundaries


def segment_variant(original, prepared, point):
    if "billing_increment" not in original["tariff"]:
        return original
    return dict(offset=0, slope=0, fixed=prepared[2](point), residual_credit=0, tariff=dict(included=0))


def refine_boundaries(baseline, candidate, first, last, limit):
    if type(limit) is not int or not 0 <= limit <= 1024:
        raise ValueError("boundary refinement limit must be 0–1024 stretches")
    coarse = certified_ranges(baseline, candidate, first, last, 0)
    left, right = (prepare_rounding(arm, first, last) for arm in (baseline, candidate))
    refined = {}
    evaluations = used = 0
    if left is not None and right is not None:
        unknown = sorted((high - low + 1, low, high) for low, high, label in coarse["bands"] if label == "unknown")
        for _, low, high in unknown:
            remaining = limit - used
            if not remaining:
                break
            left_edges = block_boundaries(baseline, low, high, remaining)
            right_edges = block_boundaries(candidate, low, high, remaining)
            if left_edges is None or right_edges is None:
                continue
            edges = sorted({low, high + 1, *left_edges, *right_edges})
            stretches = len(edges) - 1
            if stretches > remaining:
                continue
            used += stretches
            known = []
            for start, end in zip(edges, edges[1:]):
                before, after = segment_variant(baseline, left, start), segment_variant(candidate, right, start)
                priced = crossover(before, after, start, end - 1)
                known.extend(priced["bands"])
                evaluations += priced["evaluations"]
            refined[low] = known
    result = []
    for low, high, label in coarse["bands"]:
        for start, end, direction in refined.get(low, [(low, high, label)]):
            append_band(result, start, end, direction)
    return dict(bands=result, segments=used, analytic_evaluations=coarse["analytic_evaluations"],
                refinement_evaluations=evaluations,
                unresolved_points=sum(high - low + 1 for low, high, label in result if label == "unknown"))
