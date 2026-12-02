"""Tighten a credit envelope over finite independent usage possibilities."""


def nondominated(states):
    frontier, largest_final = [], -1
    for increase, final in sorted(set(states), reverse=True):
        if final > largest_final:
            frontier.append((increase, final))
            largest_final = final
    return frontier


def maximize(options, eligible, outside_high, credit, ceiling, pair_limit):
    outside = credit if outside_high is None else outside_high
    excluded, groups = 0, []
    for qualifies, possibilities in zip(eligible, options, strict=True):
        states = [(after - before, after) for before, after in possibilities]
        if qualifies:
            groups.append(states)
        else:
            excluded += max(increase for increase, _ in states)

    def net(increase, final):
        return excluded + min(increase, max(0, final + outside - credit))

    def endpoint(axis):
        choices = [max(states, key=lambda state: (state[axis], state[1 - axis])) for states in groups]
        return net(sum(increase for increase, _ in choices), sum(final for _, final in choices))

    witness = max(endpoint(0), endpoint(1))
    if witness == ceiling:
        return dict(exact=True, upper=ceiling, witness=witness, pairs=0)

    frontier = [(0, 0)]
    pairs = 0
    for states in sorted(map(nondominated, groups), key=len):
        step = len(frontier) * len(states)
        if pairs + step > pair_limit:
            return dict(exact=False, upper=ceiling, witness=witness, pairs=pairs)
        frontier = nondominated((left + right, left_final + right_final)
                               for left, left_final in frontier for right, right_final in states)
        pairs += step
    maximum = max(net(increase, final) for increase, final in frontier)
    return dict(exact=True, upper=maximum, witness=maximum, pairs=pairs)
