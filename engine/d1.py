"""Normalize reviewed Cloudflare D1 statement row counters."""

from .data import identifier, number, output_hashes, utc_window, versioned, workload_digest

ROW_FIELDS = ("rows_read", "rows_written")


def row_count(value):
    amount = number(value)
    if amount != amount.to_integral_value():
        raise ValueError("D1 counters require whole quantities")
    return int(amount)


def query_measurement(document):
    """Export row use and any confirmed lower limits for a reviewed workload."""
    versioned(document)
    required = {"version", "account", "scope", "window", "expected_statements", "statements"}
    optional = {"workload", "workload_sha256", "output_sha256"}
    if not required <= document.keys() <= required | optional:
        raise ValueError("expected a redacted D1 statement evidence envelope")
    account, scope = (identifier(document[key]) for key in ("account", "scope"))
    period = utc_window(document["window"])
    target = document["expected_statements"]
    expected = None if target is None else row_count(target)
    statements = document["statements"]
    if not isinstance(statements, list) or len(statements) > 10000:
        raise ValueError("provide up to 10000 redacted D1 statement results")
    observed = len(statements)
    if expected is not None and observed > expected:
        raise ValueError("received more statements than the reviewed scope permits")

    totals = dict.fromkeys(ROW_FIELDS, 0)
    counted = dict.fromkeys(ROW_FIELDS, 0)
    failed = 0
    for statement in statements:
        if not isinstance(statement, dict) or statement.keys() not in ({"success"}, {"success", "meta"}):
            raise ValueError("D1 statements require only success and redacted row metadata")
        success = statement["success"]
        if type(success) is not bool:
            raise ValueError("D1 statement success must be a boolean")
        meta = statement.get("meta", {})
        if not isinstance(meta, dict) or any(field not in ROW_FIELDS for field in meta):
            raise ValueError("D1 metadata must contain only reviewed row counters")
        failed += not success
        for field, value in meta.items():
            if value is None:
                continue
            count = row_count(value)
            if success:
                totals[field] += count
                counted[field] += 1

    usage, bounds = {}, {}
    for field in ROW_FIELDS:
        key, count = f"{account}/d1_{field}", row_count(totals[field])
        complete = counted[field] == expected
        usage[key] = dict(unit="count", value=count if complete else None)
        if not complete:
            bounds[key] = dict(low=count, high=None)
    workload = identifier(document["workload"]) if document.get("workload") is not None else None
    report = dict(version=1, kind="measured", scope=scope, source="Cloudflare D1 statement row metadata",
                  workload=workload, window=period, coverage="partial", usage=usage,
                  diagnostics=dict(expected_statements=expected, observed_statements=observed, failed_statements=failed,
                                   missing_statements=None if expected is None else expected - observed))
    if bounds:
        report["usage_bounds"] = bounds
    if "workload_sha256" in document:
        report["workload_sha256"] = workload_digest(document["workload_sha256"])
    if "output_sha256" in document:
        report["output_sha256"] = output_hashes(document["output_sha256"])
    return report
