"""Offline cumulative outcome counter prototype for distinct producer generations."""

from collections import defaultdict


def publish_snapshots(streams, outcomes, interval):
    position = {outcome: index for index, outcome in enumerate(outcomes)}
    published = []
    for (source, generation), events in streams.items():
        totals = [0] * len(outcomes)
        for through, outcome in enumerate(events, 1):
            totals[position[outcome]] += 1
            if through % interval == 0 or through == len(events):
                published.append(dict(source=source, generation=generation, through=through, totals=list(totals)))
    return published


def reconcile_snapshots(messages, expected, width):
    points = defaultdict(dict)
    conflicts = set()
    for row in messages:
        identity = row["source"], row["generation"]
        if identity not in expected:
            raise ValueError("snapshot references an undeclared generation")
        through, totals, closure = row["through"], tuple(row["totals"]), expected[identity]
        if (type(through) is not int or through < 0 or len(totals) != width
                or any(type(amount) is not int or amount < 0 for amount in totals) or sum(totals) != through
                or closure is not None and through > closure):
            conflicts.add(identity)
            continue
        prior = points[identity].setdefault(through, totals)
        if prior != totals:
            conflicts.add(identity)

    counts = [0] * width
    complete = True
    for identity, closure in expected.items():
        trajectory = sorted(points[identity].items())
        if any(any(left > right for left, right in zip(previous, current, strict=True))
               for (_, previous), (_, current) in zip(trajectory, trajectory[1:])):
            conflicts.add(identity)
        if identity in conflicts:
            complete = False
            continue
        through, latest = trajectory[-1] if trajectory else (0, [0] * width)
        for index, value in enumerate(latest):
            counts[index] += value
        complete &= through == closure
    return dict(counts=counts, complete=complete, conflicts=len(conflicts))
