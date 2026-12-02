"""Audit meter evidence by exact scope, UTC window, unit and evidence type."""

from decimal import localcontext

from .data import ZERO, identifier, utc_window, versioned
from .measurement import metrics

KINDS = {"billing", "observability"}


def readings(snapshots):
    seen = set()
    for snapshot in snapshots:
        name = identifier(snapshot["id"])
        if name in seen or snapshot["kind"] not in KINDS or not snapshot["scope"]:
            raise ValueError("snapshot requires a unique identifier, scope and supported evidence kind")
        if "complete" in snapshot and type(snapshot["complete"]) is not bool:
            raise ValueError("snapshot completeness must be a boolean")
        seen.add(name)
        yield dict(id=name, kind=snapshot["kind"], scope=snapshot["scope"],
                   window=utc_window(snapshot["window"]), usage=metrics(snapshot["usage"]),
                   complete=snapshot.get("complete", False))


def window_coverage(ordered, target):
    previous = target["start"]
    complete = True
    for start, end, _ in ordered:
        if start < previous:
            return "conflict"
        complete = complete and start == previous
        previous = end
    return "matched" if complete and previous == target["end"] else "incomplete-window"


def sum_window(fragments, target):
    coverage = window_coverage(sorted(fragments), target)
    if coverage != "matched":
        return coverage, None
    with localcontext() as context:
        context.prec = 64
        return "matched", sum((value for _, _, value in fragments), ZERO)


def shortest_constraints(edges, count, source):
    distances = [None] * count
    distances[source] = ZERO
    for _ in range(count):
        changed = False
        for start, end, weight in edges:
            previous = distances[start]
            if previous is None:
                continue
            bound = previous + weight
            if distances[end] is None or bound < distances[end]:
                distances[end] = bound
                changed = True
        if not changed:
            return distances
    return None


def interval_window(fragments, target):
    """Find compatible bounds on the difference between the two cumulative endpoints."""
    ordered = sorted(fragments)
    coverage = window_coverage(ordered, target)
    with localcontext() as context:
        context.prec = 96
        if coverage != "conflict":
            # At the lower bound, zero-use fragments add no precision to the graph's path.
            low = sum((value for _, _, value in ordered if value), ZERO)
            if coverage == "matched":
                high = sum((value for _, _, value in ordered), ZERO)
                return "matched", low, dict(low=low, high=high)
            return "bounded", None, dict(low=low, high=None)
        return overlapping_window(ordered, target)


def overlapping_window(ordered, target):
    endpoints = {target["start"], target["end"]}
    for start, end, _ in ordered:
        endpoints.update((start, end))
    positions = {stamp: index for index, stamp in enumerate(sorted(endpoints))}
    last = len(positions) - 1
    # Cumulative use never decreases. An observed window constrains its difference in both directions.
    edges = [(index, index - 1, ZERO) for index in range(last, 0, -1)]
    for start, end, value in ordered:
        left, right = positions[start], positions[end]
        edges.extend(((left, right, value), (right, left, -value)))
    # Every position is reachable from the end, so this pass detects any contradiction.
    backward = shortest_constraints(edges, len(positions), last)
    if backward is None:
        return "conflict", None, None
    low = ZERO - backward[0]
    high = shortest_constraints(edges, len(positions), 0)[last]
    bounds = dict(low=low, high=high)
    return ("matched", low, bounds) if low == high else ("bounded", None, bounds)


def reconcile(document):
    """Match exact evidence or infer additive totals within the same scope."""
    versioned(document)
    required, raw = document["required"], document["snapshots"]
    scope, target = document["scope"], utc_window(document["window"])
    if not isinstance(scope, str) or not scope or not 1 <= len(required) <= 100 or len(raw) > 40:
        raise ValueError("coverage requires a scope, 1–100 required meters and at most 40 snapshots")
    snapshots = list(readings(raw))
    meters = {}
    for key, requirement in sorted(required.items()):
        kind, unit = requirement["kind"], requirement["unit"]
        aggregation = requirement.get("aggregation", "exact")
        if aggregation not in {"exact", "sum", "intervals"}:
            raise ValueError("meter aggregation must be exact, sum or intervals")
        if kind not in KINDS or not isinstance(unit, str) or not unit:
            raise ValueError("required meter needs an evidence kind and unit")
        found, excluded = {}, {}
        for snapshot in snapshots:
            evidence = snapshot["usage"].get(key)
            if evidence is None:
                continue
            name = snapshot["id"]
            interval = snapshot["window"]
            in_window = (interval == target if aggregation == "exact" else
                         target["start"] <= interval["start"] < interval["end"] <= target["end"])
            if snapshot["kind"] != kind:
                excluded[name] = "kind"
            elif snapshot["scope"] != scope:
                excluded[name] = "scope"
            elif not in_window:
                excluded[name] = "window"
            elif evidence["unit"] != unit:
                excluded[name] = "unit"
            elif evidence["value"] is None:
                excluded[name] = "missing-value"
            elif aggregation != "exact" and not snapshot["complete"]:
                excluded[name] = "unfinalized"
            else:
                found[name] = (interval["start"], interval["end"], evidence["value"])
        status = "unavailable"
        value = None
        bounds = None
        if aggregation == "intervals" and found:
            status, value, bounds = interval_window(found.values(), target)
        elif aggregation == "sum" and found:
            status, value = sum_window(found.values(), target)
        elif len(found) == 1:
            status, value = "matched", next(iter(found.values()))[2]
        elif found:
            status = "conflict"
        elif "unit" in excluded.values():
            status = "incompatible-unit"
        meters[key] = dict(kind=kind, unit=unit, status=status, value=value,
                           sources=sorted(found), excluded=excluded)
        if aggregation != "exact":
            meters[key]["aggregation"] = aggregation
        if aggregation == "intervals":
            meters[key]["bounds"] = bounds
    complete = all(item["status"] == "matched" for item in meters.values())
    return dict(version=1, scope=scope, window=target, coverage="complete" if complete else "partial", meters=meters)
