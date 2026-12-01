"""Audit meter evidence by exact scope, UTC window, unit and evidence type."""

from datetime import datetime
import re

from .data import identifier, versioned
from .measurement import metrics

KINDS = {"billing", "observability"}


def window(value):
    result = []
    for key in ("start", "end"):
        stamp = value[key]
        if not isinstance(stamp, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", stamp):
            raise ValueError("windows require UTC timestamps with seconds and a trailing Z")
        result.append(datetime.fromisoformat(stamp[:-1]))
    if result[0] >= result[1]:
        raise ValueError("window must end after it starts")
    return {key: value[key] for key in ("start", "end")}


def readings(snapshots):
    seen = set()
    for snapshot in snapshots:
        name = identifier(snapshot["id"])
        if name in seen or snapshot["kind"] not in KINDS or not snapshot["scope"]:
            raise ValueError("snapshot requires a unique identifier, scope and supported evidence kind")
        seen.add(name)
        yield dict(id=name, kind=snapshot["kind"], scope=snapshot["scope"],
                   window=window(snapshot["window"]), usage=metrics(snapshot["usage"]))


def reconcile(document):
    """Match evidence without summing overlapping or differently scoped reports."""
    versioned(document)
    required, raw = document["required"], document["snapshots"]
    scope, target = document["scope"], window(document["window"])
    if not isinstance(scope, str) or not scope or not 1 <= len(required) <= 100 or len(raw) > 40:
        raise ValueError("coverage requires a scope, 1–100 required meters and at most 40 snapshots")
    snapshots = list(readings(raw))
    meters = {}
    for key, requirement in sorted(required.items()):
        kind, unit = requirement["kind"], requirement["unit"]
        if kind not in KINDS or not isinstance(unit, str) or not unit:
            raise ValueError("required meter needs an evidence kind and unit")
        found, excluded = {}, {}
        for snapshot in snapshots:
            evidence = snapshot["usage"].get(key)
            if evidence is None:
                continue
            name = snapshot["id"]
            if snapshot["kind"] != kind:
                excluded[name] = "kind"
            elif snapshot["scope"] != scope:
                excluded[name] = "scope"
            elif snapshot["window"] != target:
                excluded[name] = "window"
            elif evidence["unit"] != unit:
                excluded[name] = "unit"
            elif evidence["value"] is None:
                excluded[name] = "missing-value"
            else:
                found[name] = evidence["value"]
        status = "unavailable"
        value = None
        if len(found) == 1:
            status, value = "matched", next(iter(found.values()))
        elif found:
            status = "conflict"
        elif "unit" in excluded.values():
            status = "incompatible-unit"
        meters[key] = dict(kind=kind, unit=unit, status=status, value=value,
                           sources=sorted(found), excluded=excluded)
    complete = all(item["status"] == "matched" for item in meters.values())
    return dict(version=1, scope=scope, window=target, coverage="complete" if complete else "partial", meters=meters)
