"""Prototype admission order candidates for a bounded, already-ready batch."""

from collections import defaultdict, deque

POLICIES = ("fifo", "round", "dominant")


def run_order(policy, budget, jobs, mandatory, queues, reserved):
    streams = {tenant: deque(items) for tenant, items in queues.items()}
    counts = defaultdict(int)
    allocations = defaultdict(lambda: (0, 0))
    first_total, second_total = reserved
    mandatory_prefix = list(mandatory)
    admitted = list(mandatory_prefix)
    while streams:
        ready = []
        for tenant, queue in streams.items():
            ix = queue[0]
            _, first, second, _ = jobs[ix]
            if first_total + first > budget[0] or second_total + second > budget[1]:
                continue
            score = 0
            if policy == "round":
                score = counts.get(tenant, 0)
            elif policy == "dominant":
                share_first, share_second = allocations.get(tenant, (0, 0))
                score = max(share_first * budget[1], share_second * budget[0])
            ready.append((score, ix, tenant, first, second))
        if not ready:
            break
        _, ix, tenant, first, second = min(ready)
        queue = streams[tenant]
        queue.popleft()
        if not queue:
            del streams[tenant]
        counts[tenant] += 1
        previous_first, previous_second = allocations[tenant]
        allocations[tenant] = previous_first + first, previous_second + second
        first_total += first
        second_total += second
        admitted.append(ix)
    return dict(policy=policy, order=admitted, mandatory=mandatory_prefix,
                optional=len(admitted) - len(mandatory_prefix), served=len(counts), used=[first_total, second_total])


def select_batch(budget, jobs):
    if not 1 <= len(jobs) <= 32 or len(budget) != 2 or min(budget) <= 0:
        raise ValueError("coverage replay requires 1–32 ready jobs and two positive resource limits")
    queues = defaultdict(list)
    mandatory = []
    first_reserved = second_reserved = 0
    for ix, (tenant, first, second, essential) in enumerate(jobs):
        if not essential:
            queues[tenant].append(ix)
            continue
        mandatory.append(ix)
        first_reserved += first
        second_reserved += second
    if first_reserved > budget[0] or second_reserved > budget[1]:
        return None
    reserved = first_reserved, second_reserved
    baseline = run_order("fifo", budget, jobs, mandatory, queues, reserved)
    if len(queues) <= 1 or len(baseline["order"]) == len(jobs):
        return baseline
    best = baseline
    for policy in POLICIES[1:]:
        alternative = run_order(policy, budget, jobs, mandatory, queues, reserved)
        if (alternative["optional"] >= baseline["optional"]
                and (alternative["served"], alternative["optional"]) > (best["served"], best["optional"])):
            best = alternative
    return best
