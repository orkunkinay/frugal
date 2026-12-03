"""Normalize reviewed diagnostic summaries for Cloudflare Durable Objects."""

from .data import identifier, number, utc_window, versioned
from .imports import cloudflare_export_account

DATASETS = (
    ("durableObjectsInvocationsAdaptiveGroups", "sum", (
        ("requests", "invocation_requests", "count"),
        ("responseBodySize", "response_body_bytes", "bytes"),
    )),
    ("durableObjectsPeriodicGroups", "sum", (("cpuTime", "periodic_cpu_time", "provider"),)),
    ("durableObjectsStorageGroups", "max", (("storedBytes", "max_stored_bytes", "bytes"),)),
)


def ungrouped(rows, aggregate):
    if rows is None or rows == []:
        return {}
    if (not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict)
            or rows[0].get("dimensions") not in (None, {}) or not isinstance(rows[0].get(aggregate), dict)):
        raise ValueError("expected one ungrouped Durable Object summary per dataset")
    return rows[0][aggregate]


def analytics_snapshot(document):
    versioned(document)
    if document.keys() != {"version", "account", "scope", "window", "response"}:
        raise ValueError("expected a reviewed Durable Object analytics envelope")
    account, scope = (identifier(document[key]) for key in ("account", "scope"))
    window = utc_window(document["window"])
    try:
        source = cloudflare_export_account(document["response"])
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("invalid Cloudflare Durable Object Analytics response") from error
    estimates = {}
    for dataset, aggregate, fields in DATASETS:
        summary = ungrouped(source.get(dataset), aggregate)
        for key, label, unit in fields:
            raw = summary.get(key)
            estimates[label] = dict(unit=unit, value=None if raw is None else number(raw))
    usage = {f"{account}/{meter}": dict(unit=unit, value=None) for meter, unit in
             (("requests", "count"), ("duration_gb_s", "GB-s"), ("sqlite_storage_gb_month", "GB-month"))}
    return dict(version=1, kind="observability", evidence="inferred", source="Cloudflare Durable Objects GraphQL Analytics",
                scope=scope, window=window, sampling="invocations-adaptive", coverage="partial", usage=usage, estimates=estimates)
