"""Bound a grouped increase with independent meter ranges and one shared credit."""


def incremental_bounds(meters, other_eligible, credit):
    excluded = [0, 0]
    eligible = [0, 0]
    gross_after = list(other_eligible)
    for qualifies, increase, after in meters:
        totals = eligible if qualifies else excluded
        totals[0] += increase[0]
        totals[1] += increase[1]
        if qualifies:
            gross_after[0] += after[0]
            if gross_after[1] is not None:
                gross_after[1] += after[1]
    # An eligible increase cannot exceed either the increase before credit or the resulting net charges.
    return [
        excluded[side] + (eligible[side] if final is None else min(eligible[side], max(0, final - credit)))
        for side, final in enumerate(gross_after)
    ]
