"""Audit meter evidence by exact scope, UTC window, unit and evidence type."""

from collections import defaultdict
from decimal import localcontext

from .data import ZERO, identifier, number, utc_window, versioned
from .measurement import measurement, metrics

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


def interval_window(fragments, target, *, surrounding=False):
    """Find compatible bounds on the difference between the two cumulative endpoints."""
    ordered = sorted(fragments)
    with localcontext() as context:
        context.prec = 96
        if surrounding and any(start < target["start"] or end > target["end"] for start, end, _ in ordered):
            if not any(start < target["end"] and end > target["start"] for start, end, _ in ordered):
                return "unavailable", None, None
            return overlapping_window(ordered, target)
        coverage = window_coverage(ordered, target)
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
    latest = len(positions) - 1
    first, last = positions[target["start"]], positions[target["end"]]
    # Cumulative use never decreases. An observed window constrains its difference in both directions.
    edges = [(index, index - 1, ZERO) for index in range(latest, 0, -1)]
    for start, end, value in ordered:
        left, right = positions[start], positions[end]
        edges.extend(((left, right, value), (right, left, -value)))
    # The latest point reaches every position, including context after the target.
    feasible = shortest_constraints(edges, len(positions), latest)
    if feasible is None:
        return "conflict", None, None
    backward = feasible if last == latest else shortest_constraints(edges, len(positions), last)
    low = ZERO - backward[first]
    high = shortest_constraints(edges, len(positions), first)[last]
    bounds = dict(low=low, high=high)
    return ("matched", low, bounds) if low == high else ("bounded", None, bounds)


def exact_offsets(graph, origin):
    offsets = {origin: ZERO}
    pending = [origin]
    while pending:
        point = pending.pop()
        for neighbor, amount in graph[point]:
            if neighbor not in offsets:
                offsets[neighbor] = offsets[point] + amount
                pending.append(neighbor)
    return offsets


def measurement_advice(raw, source_window, fragments, target, status, limit):
    """Identify readings that connect exact cumulative offsets."""
    if not isinstance(raw, dict) or not 1 <= len(raw) <= 16:
        raise ValueError("choose 1–16 measurement candidate windows")
    candidates = []
    for name, item in raw.items():
        name = identifier(name)
        window = utc_window(item["window"])
        if not source_window["start"] <= window["start"] < window["end"] <= source_window["end"]:
            raise ValueError("measurement candidate falls outside the eligible window")
        try:
            effort = number(item["effort"])
        except ValueError:
            raise ValueError("measurement candidates require a nonnegative finite effort") from None
        candidates.append(dict(id=name, window=window, effort=effort))
    if status != "bounded" and not (status == "unavailable" and not fragments):
        return [], None
    graph = defaultdict(list)
    found = []
    with localcontext() as context:
        context.prec = 96
        for start, end, amount in fragments:
            graph[start].append((end, amount))
            graph[end].append((start, -amount))
        from_start = exact_offsets(graph, target["start"])
        from_end = exact_offsets(graph, target["end"])
        for candidate in candidates:
            start, end = (candidate["window"][key] for key in ("start", "end"))
            if start in from_start and end in from_end:
                found.append(dict(candidate, coefficient=1, offset=from_start[start] - from_end[end]))
            elif start in from_end and end in from_start:
                found.append(dict(candidate, coefficient=-1, offset=from_start[end] - from_end[start]))
        plan = least_effort_plan(graph, candidates, target, limit) if limit is not None else None
    return sorted(found, key=lambda item: (item["effort"], item["id"])), plan


def least_effort_plan(graph, candidates, target, limit):
    from heapq import heappop, heappush

    # Collapse exact observations into components. Keep each point's offset from its component origin.
    points = set(graph) | {target["start"], target["end"]}
    by_id = {item["id"]: item for item in candidates}
    for candidate in candidates:
        points.update(candidate["window"].values())
    component = {}
    for point in sorted(points):
        if point not in component:
            component.update({stamp: (point, offset) for stamp, offset in exact_offsets(graph, point).items()})
    edges = defaultdict(list)
    for candidate in candidates:
        left, left_offset = component[candidate["window"]["start"]]
        right, right_offset = component[candidate["window"]["end"]]
        if left != right:
            name, effort = candidate["id"], candidate["effort"]
            difference = left_offset - right_offset
            edges[left].append((right, name, 1, effort, difference))
            edges[right].append((left, name, -1, effort, -difference))
    start, start_offset = component[target["start"]]
    end, end_offset = component[target["end"]]
    # State includes the number of reads, so a cheaper longer path cannot hide a shorter feasible one.
    frontier = [(ZERO, 0, (), start, end_offset - start_offset)]
    best = {(start, 0): (ZERO, ())}
    while frontier:
        effort, count, path, current, offset = heappop(frontier)
        if best[(current, count)] != (effort, path):
            continue
        if current == end:
            terms = [dict(by_id[name], coefficient=coefficient) for name, coefficient in sorted(path)]
            return dict(effort=effort, offset=offset, terms=terms)
        if count == limit:
            continue
        for neighbor, name, sign, extra_effort, increment in edges[current]:
            cost, next_path = effort + extra_effort, (*path, (name, sign))
            state = neighbor, count + 1
            if state not in best or (cost, next_path) < best[state]:
                best[state] = cost, next_path
                heappush(frontier, (cost, count + 1, next_path, neighbor, offset + increment))
    return None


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
        context_window = None
        if aggregation == "intervals" and "context_window" in requirement:
            context_window = utc_window(requirement["context_window"])
            if not context_window["start"] <= target["start"] < target["end"] <= context_window["end"]:
                raise ValueError("meter context window must contain the requested window")
        eligible_window = context_window or target
        found, excluded = {}, {}
        for snapshot in snapshots:
            evidence = snapshot["usage"].get(key)
            if evidence is None:
                continue
            name = snapshot["id"]
            interval = snapshot["window"]
            in_window = (interval == target if aggregation == "exact" else
                         eligible_window["start"] <= interval["start"] < interval["end"] <= eligible_window["end"])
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
            status, value, bounds = interval_window(found.values(), target, surrounding=context_window is not None)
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
            limit = requirement.get("max_new_windows")
            if "max_new_windows" in requirement:
                if type(limit) is not int or not 1 <= limit <= 16:
                    raise ValueError("choose 1–16 additional measurement windows")
                if "candidate_windows" not in requirement:
                    raise ValueError("measurement plan requires candidate windows")
            if "candidate_windows" in requirement:
                windows, plan = measurement_advice(
                    requirement["candidate_windows"], eligible_window, found.values(), target, status, limit)
                meters[key]["identifying_windows"] = windows
                if limit is not None:
                    meters[key]["measurement_plan"] = plan
        if context_window is not None:
            meters[key]["context_window"] = context_window
    complete = all(item["status"] == "matched" for item in meters.values())
    return dict(version=1, scope=scope, window=target, coverage="complete" if complete else "partial", meters=meters)


def reconciled_measurement(document):
    """Keep reconciled quantities and bounds in the standard measured input format."""
    report = reconcile(document)
    meters = report["meters"]
    usage = {key: dict(unit=item["unit"], value=item["value"]) for key, item in meters.items()}
    bounds = {key: item["bounds"] for key, item in meters.items() if item["status"] == "bounded"}
    workload = identifier(document["workload"]) if document.get("workload") is not None else None
    snapshot = dict(version=1, coverage="partial", scope=report["scope"], window=report["window"],
                    source="offline usage reconciliation", workload=workload, usage=usage)
    if bounds:
        snapshot["usage_bounds"] = bounds
    for field in ("output_sha256", "workload_sha256"):
        if field in document:
            snapshot[field] = document[field]
    return dict(version=1, **measurement(snapshot))
