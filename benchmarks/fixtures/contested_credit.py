"""Refine a finite charge bound only when it may change the budget decision."""

from .joint_credit_frontier import nondominated


def refine(options, eligible, outside_high, credit, baseline, limit, work_limit):
    witness, upper = baseline["witness"], baseline["upper"]
    if upper <= limit or witness > limit or not work_limit:
        return dict(witness=witness, upper=upper, work=0)

    excluded, groups = 0, []
    for qualifies, possibilities in zip(eligible, options, strict=True):
        states = [(after - before, after) for before, after in possibilities]
        if qualifies:
            groups.append(nondominated(states))
        else:
            excluded += max(increase for increase, _ in states)
    groups.sort(key=lambda states: max(states[0][0] - states[-1][0], states[-1][1] - states[0][1]), reverse=True)

    frontier = [(0, 0)]
    work = covered = 0
    for index, states in enumerate(groups):
        pairs = len(frontier) * len(states)
        # A partial frontier needs separate bound and witness scores.
        scores = 1 if index == len(groups) - 1 else 2
        if work + (1 + scores) * pairs > work_limit:
            break
        frontier = nondominated((a + b, after_a + after_b)
                               for a, after_a in frontier for b, after_b in states)
        work += pairs
        covered += 1
    if not covered:
        return dict(witness=witness, upper=upper, work=0)

    outside = credit if outside_high is None else outside_high
    suffix = groups[covered:]
    additional = sum(states[0][0] for states in suffix)
    final_bound = sum(states[-1][1] for states in suffix)
    final_witness = sum(states[0][1] for states in suffix)

    def score(increase, final):
        return excluded + min(increase + additional, max(0, final + outside - credit))

    best_available = max(score(increase, final + final_witness) for increase, final in frontier)
    if not suffix:
        return dict(witness=best_available, upper=best_available, work=work + len(frontier))
    possible = max(score(increase, final + final_bound) for increase, final in frontier)
    return dict(witness=max(witness, best_available), upper=min(upper, possible),
                work=work + 2 * len(frontier))
