"""Normalize a reviewed local export of Cloudflare queue operations."""

from .data import identifier, number, utc_window, versioned
from .imports import cloudflare_export_rows

QUEUE_DATASET = "queueMessageOperationsAdaptiveGroups"


def queue_snapshot(document):
    versioned(document)
    if set(document) != {"version", "account", "scope", "window", "response"}:
        raise ValueError("expected a reviewed Cloudflare queue analytics envelope")
    account, scope = (identifier(document[key]) for key in ("account", "scope"))
    window = utc_window(document["window"])
    try:
        rows = cloudflare_export_rows(document["response"], QUEUE_DATASET)
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("invalid Cloudflare queue Analytics response") from error
    if not isinstance(rows, list) or len(rows) > 1 or (rows and (
            not isinstance(rows[0], dict) or rows[0].get("dimensions") not in (None, {})
            or not isinstance(rows[0].get("sum"), dict))):
        raise ValueError("expected one ungrouped Cloudflare queue summary with sum")
    source = rows[0]["sum"] if rows else {}
    fields = (("standard_operations", "billableOperations", "count"), ("operation_bytes", "bytes", "bytes"))
    estimates = {name: dict(unit=unit, value=None if source.get(key) is None else number(source[key]))
                 for name, key, unit in fields}
    usage = {f"{account}/{meter}": dict(unit="count", value=None) for meter in ("standard_operations", "queues")}
    return dict(version=1, kind="observability", evidence="inferred", source="Cloudflare Queues GraphQL Analytics",
                scope=scope, window=window, sampling="adaptive", coverage="partial", usage=usage, estimates=estimates)
