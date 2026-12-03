"""Offline cumulative outcome counter prototype for distinct producer generations."""

from engine.outcome_counters import reconcile_counters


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
    readings = (((row["source"], row["generation"]), row["through"], tuple(row["totals"])) for row in messages)
    counts, complete, conflicts = reconcile_counters(readings, expected, width)
    return dict(counts=counts, complete=complete == len(expected), conflicts=conflicts)
