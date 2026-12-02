"""Normalize a reviewed local export of Cloudflare queue operations."""

from decimal import localcontext

from .data import ZERO, identifier, number, utc_window, versioned
from .imports import cloudflare_export_rows

QUEUE_DATASET = "queueMessageOperationsAdaptiveGroups"
FIELDS = (("standard_operations", "billableOperations", "count"), ("operation_bytes", "bytes", "bytes"))
ACTION_TYPES = {"WriteMessage": "writes", "ReadMessage": "reads", "DeleteMessage": "deletes"}
SUMMARY_FIELDS = {"version", "account", "scope", "window", "response"}


def export_rows(response):
    try:
        return cloudflare_export_rows(response, QUEUE_DATASET)
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("invalid Cloudflare queue Analytics response") from error


def estimates_from_sum(source):
    return {name: dict(unit=unit, value=None if source.get(key) is None else number(source[key]))
            for name, key, unit in FIELDS}


def action_comparison(estimated, actions, partial):
    comparison = {}
    with localcontext() as context:
        context.prec = 64
        for name, total in estimated.items():
            reported = [row[name]["value"] for row in actions.values() if row[name]["value"] is not None]
            known = sum(reported, ZERO) if reported else None
            difference = None
            if partial or known is None or len(reported) < len(actions):
                status = "partial"
            elif total["value"] is None:
                status = "unavailable-total"
            else:
                difference = total["value"] - known
                status = ("groups-above-estimate" if difference < 0 else
                          "groups-below-estimate" if difference > 0 else "aligned")
            comparison[name] = dict(status=status, reported_group_sum=known, difference=difference, unit=total["unit"])
    return comparison


def action_attribution(response, limit, estimated):
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError("queue action group limit must be between 1 and 10000")
    rows = export_rows(response)
    if not isinstance(rows, list) or len(rows) > limit:
        raise ValueError("Cloudflare queue action groups exceed their recorded limit")
    actions, seen = {}, set()
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"dimensions", "sum"}
                or not isinstance(row["dimensions"], dict) or set(row["dimensions"]) != {"actionType"}
                or not isinstance(row["sum"], dict)):
            raise ValueError("queue action groups require only actionType and a sum")
        action = row["dimensions"]["actionType"]
        if action is not None and (not isinstance(action, str) or not 1 <= len(action) <= 128):
            raise ValueError("invalid queue action type")
        if action in seen:
            raise ValueError("queue actions require one row per action type")
        seen.add(action)
        if action in ACTION_TYPES:
            actions[ACTION_TYPES[action]] = estimates_from_sum(row["sum"])
    truncated, unclassified = len(rows) == limit, len(seen) - len(actions)
    comparison = action_comparison(estimated, actions, truncated or unclassified > 0)
    return dict(actions=actions, comparison=comparison, possibly_truncated=truncated, unclassified_groups=unclassified)


def queue_snapshot(document):
    versioned(document)
    if set(document) not in (SUMMARY_FIELDS, SUMMARY_FIELDS | {"action_response", "group_limit"}):
        raise ValueError("expected a reviewed Cloudflare queue analytics envelope")
    account, scope = (identifier(document[key]) for key in ("account", "scope"))
    window = utc_window(document["window"])
    rows = export_rows(document["response"])
    if not isinstance(rows, list) or len(rows) > 1 or (rows and (
            not isinstance(rows[0], dict) or rows[0].get("dimensions") not in (None, {})
            or not isinstance(rows[0].get("sum"), dict))):
        raise ValueError("expected one ungrouped Cloudflare queue summary with sum")
    source = rows[0]["sum"] if rows else {}
    estimates = estimates_from_sum(source)
    usage = {f"{account}/{meter}": dict(unit="count", value=None) for meter in ("standard_operations", "queues")}
    report = dict(version=1, kind="observability", evidence="inferred", source="Cloudflare Queues GraphQL Analytics",
                  scope=scope, window=window, sampling="adaptive", coverage="partial", usage=usage, estimates=estimates)
    if "action_response" in document:
        report["action_attribution"] = action_attribution(document["action_response"], document["group_limit"], estimates)
    return report
