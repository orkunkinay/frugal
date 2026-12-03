"""Reconcile reviewed cumulative counts for distinct producer generations."""

from collections import defaultdict

from .data import identifier, number, utc_window, versioned


def whole(value):
    amount = number(value)
    if amount != amount.to_integral_value():
        raise ValueError("outcome counters require nonnegative whole counts")
    return int(amount)


def reconcile_counters(readings, closures, width):
    points = defaultdict(dict)
    conflicts = set()
    for generation, through, totals in readings:
        if generation not in closures:
            raise ValueError("outcome snapshot references an undeclared generation")
        closure = closures[generation]
        prior = points[generation].setdefault(through, totals)
        if (closure is not None and through > closure) or prior != totals:
            conflicts.add(generation)

    counts = [0] * width
    complete = 0
    for generation, closure in closures.items():
        trajectory = sorted(points[generation].items())
        if any(any(left > right for left, right in zip(previous, current, strict=True))
               for (_, previous), (_, current) in zip(trajectory, trajectory[1:])):
            conflicts.add(generation)
        if generation in conflicts:
            continue
        through, latest = trajectory[-1] if trajectory else (0, [0] * width)
        for index, value in enumerate(latest):
            counts[index] += value
        complete += through == closure
    return counts, complete, len(conflicts)


def outcome_readings(raw, outcomes):
    if not isinstance(raw, list) or len(raw) > 10000:
        raise ValueError("provide at most 10000 cumulative outcome snapshots")
    labels = set(outcomes)
    for reading in raw:
        if not isinstance(reading, dict) or reading.keys() != {"generation", "through", "counts"}:
            raise ValueError("outcome snapshots require a generation, through count and outcome counts")
        counts = reading["counts"]
        if not isinstance(counts, dict) or counts.keys() != labels:
            raise ValueError("every outcome snapshot must contain the declared outcomes")
        values = tuple(whole(counts[name]) for name in outcomes)
        through = whole(reading["through"])
        if sum(values) != through:
            raise ValueError("outcome counters must sum to the through count")
        yield identifier(reading["generation"]), through, values


def outcome_measurement(document):
    """Export exact or bounded replay counters while keeping billing coverage partial."""
    versioned(document)
    if document.keys() != {"version", "scope", "source", "account", "window", "outcomes", "generations", "snapshots"}:
        raise ValueError("expected a reviewed cumulative outcome envelope")
    scope, source, account = (identifier(document[key]) for key in ("scope", "source", "account"))
    period = utc_window(document["window"])
    outcomes, generations = document["outcomes"], document["generations"]
    if not isinstance(outcomes, list) or not 2 <= len(outcomes) <= 16:
        raise ValueError("declare 2–16 distinct outcomes")
    outcomes = [identifier(name) for name in outcomes]
    if len(set(outcomes)) != len(outcomes):
        raise ValueError("outcomes must be distinct")
    if not isinstance(generations, dict) or not 1 <= len(generations) <= 64:
        raise ValueError("declare 1–64 producer generations")
    closures = {identifier(name): None if total is None else whole(total) for name, total in generations.items()}
    counts, complete, conflicts = reconcile_counters(outcome_readings(document["snapshots"], outcomes), closures, len(outcomes))
    confirmed = whole(sum(counts))
    expected = None if conflicts or None in closures.values() else whole(sum(closures.values()))
    remaining = None if expected is None else expected - confirmed
    meters = [f"{account}/{name}" for name in outcomes]
    exact = complete == len(closures)
    usage = {key: dict(unit="count", value=count if exact else None) for key, count in zip(meters, counts, strict=True)}
    report = dict(version=1, kind="measured", scope=scope, source=source, window=period, coverage="partial", usage=usage,
                  diagnostics=dict(generations=len(closures), complete_generations=complete, conflicting_generations=conflicts,
                                   known_outcomes=confirmed, unobserved_outcomes=remaining))
    if not exact:
        report["usage_bounds"] = {key: dict(low=count, high=None if remaining is None else count + remaining)
                                  for key, count in zip(meters, counts, strict=True)}
        if remaining:
            report["usage_partitions"] = [dict(total=expected, meters=meters)]
    return report
