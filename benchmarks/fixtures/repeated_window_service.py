"""Replay service recency across bounded windows without changing resource caps."""

from collections import defaultdict, deque


def run_windows(budgets, jobs, rotate):
    completed = set()
    counts = {job[0]: 0 for job in jobs if not job[-1]}
    recency, mandatory_receipts, used = {}, [], []
    for tick, budget in enumerate(budgets):
        by_tenant = defaultdict(deque)
        for index, (tenant, arrival, deadline, _, _, mandatory) in enumerate(jobs):
            if index not in completed and arrival <= tick <= deadline:
                by_tenant[tenant, mandatory].append(index)
        first_used = second_used = 0
        while by_tenant:
            candidates = []
            for queue in by_tenant.values():
                index = queue[0]
                _, _, _, first, second, mandatory = jobs[index]
                if first_used + first <= budget[0] and second_used + second <= budget[1]:
                    candidates.append((not mandatory, index))
            if not candidates:
                break
            optional, selected = min(candidates)
            if rotate and optional:
                category = jobs[selected][2:]
                selected = min((index for _, index in candidates if jobs[index][2:] == category),
                               key=lambda index: (recency.get(jobs[index][0], -1), index))
            tenant, _, _, first, second, mandatory = jobs[selected]
            stream = tenant, mandatory
            queue = by_tenant[stream]
            queue.popleft()
            if not queue:
                del by_tenant[stream]
            completed.add(selected)
            first_used += first
            second_used += second
            if mandatory:
                mandatory_receipts.append([selected, tick])
            else:
                counts[tenant] += 1
                if rotate:
                    recency[tenant] = len(completed)
        used.append([first_used, second_used])
    return dict(counts=dict(sorted(counts.items())), mandatory=mandatory_receipts, used=used,
                completed=len(completed), missed=len(jobs) - len(completed),
                minimum=min(counts.values(), default=0), distinct=sum(count > 0 for count in counts.values()))


def compare_service(budgets, jobs):
    if not 1 <= len(budgets) <= 64 or len(jobs) > 256:
        raise ValueError("service comparison supports up to 64 windows and 256 jobs")
    baseline = run_windows(budgets, jobs, False)
    alternative = run_windows(budgets, jobs, True)
    affordable = all(first <= base_first and second <= base_second
                     for (first, second), (base_first, base_second) in zip(alternative["used"], baseline["used"], strict=True))
    accepted = (affordable and alternative["mandatory"] == baseline["mandatory"]
                and alternative["completed"] >= baseline["completed"])
    broader = (alternative["minimum"], alternative["distinct"]) > (baseline["minimum"], baseline["distinct"])
    chosen = accepted and broader
    return dict(arm="rotating" if chosen else "fifo", rotations_fit=accepted, outcome=alternative if chosen else baseline)
