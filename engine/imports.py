"""Import selected meter totals from offline Cloud provider exports."""

from decimal import localcontext

from .data import identifier, number, utc_window, versioned

VERCEL_METRICS = {
    "invocations": ("vercel_function_invocation_count_count", "count", 1),
    "origin_gb": ("vercel_function_invocation_fot_out_bytes_sum", "GB", 10**9),
    "cpu_h": ("vercel_function_invocation_function_cpu_time_ms_sum", "h", 3_600_000),
    "edge_requests": ("vercel_request_count_count", "count", 1),
}


def vercel_snapshot(document):
    """Use ungrouped Vercel CLI summary rows, one input per explicitly named meter."""
    versioned(document)
    account = identifier(document["account"])
    usage = {}
    exports = document["exports"]
    if not exports:
        raise ValueError("at least one Vercel export is required")
    with localcontext() as context:
        context.prec = 48
        for meter, export in exports.items():
            field, unit, divisor = VERCEL_METRICS[meter]
            summary = export["summary"]
            if not isinstance(summary, list) or len(summary) > 1:
                raise ValueError("expected ungrouped metric export with at most one summary row")
            if summary and set(summary[0]) != {field}:
                raise ValueError("unexpected summary dimensions or fields")
            value = summary[0][field] if summary else None
            amount = None if value is None else (number(value) / divisor).quantize(number("1e-18"))
            usage[account + "/" + meter] = dict(unit=unit, value=amount)
    if not document["source"] or not document["scope"]:
        raise ValueError("import needs a reviewed source description and scope")
    result = dict(version=1, kind="measured", source=document["source"], scope=document["scope"],
                  workload=document.get("workload"), coverage="partial", usage=usage)
    if "window" in document:
        result["window"] = utc_window(document["window"])
    return result


def cloudflare_snapshot(document):
    """Normalize a reviewed single-account, ungrouped Workers Analytics export."""
    versioned(document)
    account = identifier(document["account"])
    scope = identifier(document["scope"])
    period = utc_window(document["window"])
    response = document["response"]
    if response.get("errors") not in (None, []):
        raise ValueError("Cloudflare Analytics response contains errors")
    accounts = response["data"]["viewer"]["accounts"]
    if not isinstance(accounts, list) or len(accounts) != 1:
        raise ValueError("expected an export scoped to one Cloudflare account")
    rows = accounts[0]["workersInvocationsAdaptive"]
    if not isinstance(rows, list) or len(rows) > 1 or (rows and rows[0].get("dimensions") not in (None, {})):
        raise ValueError("expected one ungrouped Cloudflare Workers summary")
    amounts = rows[0]["sum"] if rows else {}
    estimates = {name: dict(unit="count", value=None if amounts.get(name) is None else number(amounts[name]))
                 for name in ("requests", "errors", "subrequests")}
    usage = {f"{account}/requests": dict(unit="count", value=None),
             f"{account}/cpu_ms": dict(unit="ms", value=None)}
    return dict(version=1, kind="observability", evidence="inferred", source="Cloudflare Workers GraphQL Analytics",
                scope=scope, window=period, sampling="adaptive", coverage="partial", usage=usage, estimates=estimates)


def supabase_snapshot(document):
    """Split reviewed dashboard totals while retaining the billing evidence boundary."""
    from .reconciliation import reconcile

    versioned(document)
    account = identifier(document["account"])
    scope = identifier(document["scope"])
    total_key, cached_key = f"{account}/total_egress_gb", f"{account}/cached_egress_gb"
    required = {key: dict(kind="observability", unit="GB") for key in (total_key, cached_key)}
    evidence = reconcile(dict(document, scope=scope, required=required))
    reported = evidence["meters"]
    total, cached = reported[total_key]["value"], reported[cached_key]["value"]
    status = "incomplete"
    uncached = None
    if total is not None and cached is not None:
        if cached > total:
            status, cached = "inconsistent-total", None
        else:
            status = "split"
            with localcontext() as context:
                context.prec = 64
                uncached = total - cached
    estimates = {f"{account}/egress_gb": dict(unit="GB", value=uncached),
                 cached_key: dict(unit="GB", value=cached)}
    usage = {key: dict(value, value=None) for key, value in estimates.items()}
    return dict(version=1, kind="observability", evidence="inferred", source="Supabase Usage dashboard",
                scope=scope, window=evidence["window"], status=status, coverage="partial", usage=usage,
                estimates=estimates, reported=reported)
