"""Import selected meter totals from offline Cloud provider exports."""

from decimal import ROUND_CEILING, ROUND_FLOOR, localcontext

from .data import ZERO, identifier, number, utc_window, versioned, window_seconds

VERCEL_METRICS = {
    "invocations": ("vercel_function_invocation_count_count", "count", 1),
    "origin_gb": ("vercel_function_invocation_fot_out_bytes_sum", "GB", 10**9),
    "cpu_h": ("vercel_function_invocation_function_cpu_time_ms_sum", "h", 3_600_000),
    "edge_requests": ("vercel_request_count_count", "count", 1),
}
IMAGE_OBSERVATIONS = {
    "transformed": ("vercel_image_transformation_count_count", "count"),
    "source_bytes": ("vercel_image_transformation_source_size_bytes_sum", "bytes"),
    "optimized_bytes": ("vercel_image_transformation_optimized_size_bytes_sum", "bytes"),
}
MAX_ROUTE_GROUPS = 256
VERCEL_NATIVE_UNITS = {"origin_gb": "bytes", "cpu_h": "ms"}


def vercel_snapshot(document):
    """Use ungrouped Vercel CLI summary rows, one input per explicitly named meter."""
    versioned(document)
    account = identifier(document["account"])
    usage = {}
    has_images = "image_exports" in document
    exports = document.get("exports", {}) if has_images else document["exports"]
    if not exports and not has_images:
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
    if has_images:
        if "window" not in result:
            raise ValueError("Vercel image observations require an explicit observation window")
        result["image_observability"] = image_observability(document["image_exports"])
    return result


def image_observability(exports):
    if not isinstance(exports, dict) or not exports or not exports.keys() <= IMAGE_OBSERVATIONS.keys():
        raise ValueError("image observations require reviewed transform-count or transformed-size exports")
    metrics = {}
    for name, (field, unit) in IMAGE_OBSERVATIONS.items():
        export = exports.get(name, {"summary": []})
        if not isinstance(export, dict) or "summary" not in export:
            raise ValueError("image observation must include an ungrouped summary")
        metrics[name] = dict(value=ungrouped_total(export, field), unit=unit)
    return dict(kind="observability", coverage="partial", metrics=metrics,
                billing=dict(image_transformations=None, image_cache_reads=None, image_cache_writes=None))


def vercel_attribution_scope(export, *, grouped=False):
    fields = ("account", "project", "environment", "filter", "window")
    required = {*fields, "summary"}
    allowed = required | {"selection"} if grouped else required
    if not isinstance(export, dict) or not required <= export.keys() <= allowed:
        raise ValueError("Vercel attribution requires explicit scope and summary for both exports")
    scope = {key: identifier(export[key]) for key in fields if key != "window"}
    if scope["environment"] not in {"production", "preview", "development"}:
        raise ValueError("Vercel attribution requires a recognized environment")
    window = export["window"]
    if not isinstance(window, dict) or set(window) != {"start", "end"}:
        raise ValueError("Vercel attribution requires an exact observation window")
    scope["window"] = utc_window(window)
    return scope


def route_ranking(selection, values, *, consistent):
    if (not isinstance(selection, dict) or set(selection) != {"mode", "limit"}
            or not isinstance(selection["mode"], str)
            or type(selection["limit"]) is not int or not 1 <= selection["limit"] <= MAX_ROUTE_GROUPS):
        raise ValueError("route selection needs a ranking mode and a limit from 1 to 256")
    if selection["mode"] != "exact-value-descending":
        return dict(status="unverified", omitted_max=None)
    ordered = list(values.values())
    if (not consistent or len(ordered) != selection["limit"] or None in ordered
            or any(left < right for left, right in zip(ordered, ordered[1:]))):
        return dict(status="unusable", omitted_max=None)
    return dict(status="compatible", omitted_max=ordered[-1])


def ungrouped_total(export, field):
    rows = export["summary"]
    if (not isinstance(rows, list) or len(rows) > 1
            or (rows and (not isinstance(rows[0], dict) or set(rows[0]) != {field}))):
        raise ValueError("expected at most one ungrouped total")
    value = rows[0][field] if rows else None
    return None if value is None else number(value)


def _vercel_attribution(document):
    versioned(document)
    meter = document.get("meter")
    if (set(document) != {"version", "meter", "ungrouped", "grouped"}
            or not isinstance(meter, str) or meter not in VERCEL_METRICS):
        raise ValueError("Vercel attribution requires one supported metric and two exports")
    field, unit, _ = VERCEL_METRICS[meter]
    total_export, route_export = document["ungrouped"], document["grouped"]
    scope = vercel_attribution_scope(total_export)
    grouped_scope = vercel_attribution_scope(route_export, grouped=True)
    report = dict(version=1, kind="observability", coverage="partial", meter=meter, unit=unit, **scope)
    mismatches = [key for key in scope if scope[key] != grouped_scope[key]]
    if mismatches:
        return dict(report, status="scope-mismatch", mismatches=mismatches, observed_total=None,
                    attributed=None, unattributed=None, groups={})

    total = ungrouped_total(total_export, field)
    groups = route_export["summary"]
    if not isinstance(groups, list) or len(groups) > MAX_ROUTE_GROUPS:
        raise ValueError("expected at most 256 route groups")
    values = {}
    for row in groups:
        if not isinstance(row, dict) or set(row) != {field, "route"}:
            raise ValueError("route attribution requires single-dimension summary rows")
        route = row["route"]
        if type(route) is not int or not 0 <= route <= 2**31 - 1 or route in values:
            raise ValueError("route groups need distinct opaque nonnegative 32-bit integers")
        values[route] = None if row[field] is None else number(row[field])

    # Compare in native units before rounding individual values for display.
    with localcontext() as context:
        context.prec = 64
        attributed = sum((value for value in values.values() if value is not None), ZERO)
        remainder = None
        if total is None:
            status = "unknown-total"
        elif attributed > total:
            status = "inconsistent"
        else:
            remainder = total - attributed
            if not values:
                status = "no-groups"
            elif remainder or None in values.values():
                status = "partial-attribution"
            else:
                status = "reconciled"
    result = dict(report, status=status, observed_total=total, attributed=attributed,
                  unattributed=remainder, groups=values)
    if "selection" in route_export:
        result["ranking"] = route_ranking(route_export["selection"], values, consistent=status != "inconsistent")
    return result


def vercel_attribution(document):
    """Attribute reviewed Observability totals to opaque, single-dimension route groups."""
    report = _vercel_attribution(document)
    _, _, divisor = VERCEL_METRICS[report["meter"]]
    total, remainder = report["observed_total"], report["unattributed"]
    with localcontext() as context:
        context.prec = 64
        precision = number("1e-18")
        share_precision = number("1e-6")

        def displayed(value):
            return None if value is None else (value / divisor).quantize(precision)

        rankings = sorted(report["groups"].items(), key=lambda item: (item[1] is None, -(item[1] or ZERO), item[0]))
        rows = [dict(id=route, value=displayed(value),
                     share_of_total=(value / total).quantize(share_precision)
                     if total and remainder is not None and value is not None else None)
                for route, value in rankings]
        result = dict(report, observed_total=displayed(total), attributed=displayed(report["attributed"]),
                      unattributed=displayed(remainder), groups=rows)
        if "ranking" in result:
            ranking = result["ranking"]
            result["ranking"] = dict(ranking, omitted_max=displayed(ranking["omitted_max"]))
        return result


def route_interval(report, route):
    value = report["groups"].get(route)
    if value is not None:
        return value, value
    maximum = report["unattributed"]
    if route not in report["groups"]:
        ranked_max = report.get("ranking", {}).get("omitted_max")
        if ranked_max is not None and (maximum is None or ranked_max < maximum):
            maximum = ranked_max
    return ZERO, maximum


def delta_direction(low, high):
    if low is not None and low > ZERO:
        return "increased"
    if high is not None and high < ZERO:
        return "decreased"
    return "unchanged" if low == high == ZERO else "unknown"


def route_delta(baseline, candidate, route):
    before_low, before_high = route_interval(baseline, route)
    after_low, after_high = route_interval(candidate, route)
    low = None if before_high is None else after_low - before_high
    high = None if after_high is None else after_high - before_low
    return dict(id=route, delta=dict(low=low, high=high), direction=delta_direction(low, high))


def traffic_adjusted_attribution(exports, baseline, candidate, routes, unit):
    if not isinstance(exports, dict) or set(exports) != {"baseline", "candidate"}:
        raise ValueError("reference requests need baseline and candidate exports")
    field, _, _ = VERCEL_METRICS["edge_requests"]
    counts, blockers = {}, []
    for side, report in (("baseline", baseline), ("candidate", candidate)):
        export = exports[side]
        scope = vercel_attribution_scope(export)
        if any(report[key] != value for key, value in scope.items()):
            blockers.append(side + "-request-scope-mismatch")
            continue
        count = ungrouped_total(export, field)
        if count is None:
            blockers.append(side + "-missing-requests")
        elif count != count.to_integral_value():
            raise ValueError("reference request counts must be whole numbers")
        elif not count:
            blockers.append(side + "-zero-requests")
        else:
            counts[side] = count
    if blockers:
        return dict(status="unknown", blockers=blockers)

    per_requests = 1000
    precision = number("1e-18")
    with localcontext() as context:
        # Compare cross products before division can erase a small change.
        context.prec = 128
        before, after = counts["baseline"], counts["candidate"]
        denominator = before * after

        def numerator(left, right):
            return None if left is None or right is None else right * before - left * after

        def display(value, rounding):
            return None if value is None else (value * per_requests / denominator).quantize(precision,
                                                                                            rounding=rounding)

        def interval(low, high):
            return dict(low=display(low, ROUND_FLOOR), high=display(high, ROUND_CEILING))

        changes = []
        for route in routes:
            before_low, before_high = route_interval(baseline, route)
            after_low, after_high = route_interval(candidate, route)
            low, high = numerator(before_high, after_low), numerator(before_low, after_high)
            changes.append(dict(id=route, delta=interval(low, high), direction=delta_direction(low, high)))
        total = numerator(baseline["observed_total"], candidate["observed_total"])
        return dict(status="comparable", unit=unit, per_requests=per_requests, reference_requests=counts,
                    total_delta=None if total is None else interval(total, total), routes=changes)


def compare_vercel_attribution(document):
    """Bound observed route changes without interpreting omitted groups as zero."""
    versioned(document)
    required = {"version", "baseline", "candidate"}
    if not required <= document.keys() <= required | {"reference_requests"}:
        raise ValueError("provide baseline and candidate Vercel attribution exports")
    before, after = (_vercel_attribution(document[side]) for side in ("baseline", "candidate"))
    blockers = [f"{side}-{sample['status']}" for side, sample in (("baseline", before), ("candidate", after))
                if sample["status"] in {"scope-mismatch", "inconsistent"}]
    for field in ("meter", "account", "project", "environment", "filter"):
        if before[field] != after[field]:
            blockers.append("different-" + field)
    past, present = before["window"], after["window"]
    if past["end"] > present["start"]:
        blockers.append("overlapping-or-reversed-windows")
    if window_seconds(past) != window_seconds(present):
        blockers.append("different-duration")
    meter = before["meter"] if before["meter"] == after["meter"] else None
    unit = None if meter is None else VERCEL_NATIVE_UNITS.get(meter, before["unit"])
    report = dict(version=1, kind="observability", coverage="partial", meter=meter, unit=unit,
                  baseline_window=past, candidate_window=present, status="incomparable", total_delta=None, routes=[])
    if blockers:
        return dict(report, blockers=blockers)

    with localcontext() as context:
        context.prec = 64
        left, right = before["observed_total"], after["observed_total"]
        routes = sorted(before["groups"].keys() | after["groups"].keys())
        result = dict(report, status="comparable", project=before["project"], environment=before["environment"],
                      total_delta=None if None in (left, right) else right - left,
                      unattributed=dict(baseline=before["unattributed"], candidate=after["unattributed"]),
                      routes=[route_delta(before, after, route) for route in routes])
        if "ranking" in before or "ranking" in after:
            result["ranking"] = dict(baseline=before.get("ranking"), candidate=after.get("ranking"))
        if "reference_requests" in document:
            result["traffic_adjusted"] = traffic_adjusted_attribution(
                document["reference_requests"], before, after, routes, unit)
        return result


def cloudflare_export_account(response):
    if response.get("errors") not in (None, []):
        raise ValueError("Cloudflare Analytics response contains errors")
    accounts = response["data"]["viewer"]["accounts"]
    if not isinstance(accounts, list) or len(accounts) != 1 or not isinstance(accounts[0], dict):
        raise ValueError("expected an export scoped to one Cloudflare account")
    return accounts[0]


def cloudflare_export_rows(response, dataset):
    return cloudflare_export_account(response)[dataset]


def cloudflare_snapshot(document):
    """Normalize a reviewed single-account, ungrouped Workers Analytics export."""
    versioned(document)
    account = identifier(document["account"])
    scope = identifier(document["scope"])
    period = utc_window(document["window"])
    rows = cloudflare_export_rows(document["response"], "workersInvocationsAdaptive")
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
