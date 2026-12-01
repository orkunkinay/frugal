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


def sum_window(fragments, target):
    previous = target["start"]
    complete = True
    for start, end, _ in sorted(fragments):
        if start < previous:
            return "conflict", None
        complete = complete and start == previous
        previous = end
    if not complete or previous != target["end"]:
        return "incomplete-window", None
    with localcontext() as context:
        context.prec = 64
        return "matched", sum((value for _, _, value in fragments), ZERO)


def reconcile(document):
    """Match evidence without summing overlapping or differently scoped reports."""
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
        if aggregation not in {"exact", "sum"}:
            raise ValueError("meter aggregation must be exact or sum")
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
            elif aggregation == "sum" and not snapshot["complete"]:
                excluded[name] = "unfinalized"
            else:
                found[name] = (interval["start"], interval["end"], evidence["value"])
        status = "unavailable"
        value = None
        if aggregation == "sum" and found:
            status, value = sum_window(found.values(), target)
        elif len(found) == 1:
            status, value = "matched", next(iter(found.values()))[2]
        elif found:
            status = "conflict"
        elif "unit" in excluded.values():
            status = "incompatible-unit"
        meters[key] = dict(kind=kind, unit=unit, status=status, value=value,
                           sources=sorted(found), excluded=excluded)
        if aggregation == "sum":
            meters[key]["aggregation"] = aggregation
    complete = all(item["status"] == "matched" for item in meters.values())
    return dict(version=1, scope=scope, window=target, coverage="complete" if complete else "partial", meters=meters)
