"""Import selected meter totals from offline Cloud provider exports."""

from decimal import localcontext

from .data import identifier, number, versioned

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
    return dict(version=1, kind="measured", source=document["source"], scope=document["scope"],
                workload=document.get("workload"), coverage="partial", usage=usage)
