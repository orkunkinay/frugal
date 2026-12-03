"""Normalize reviewed Durable Object SQLite cursor counters."""

from .data import identifier, number, output_hashes, utc_window, versioned, workload_digest

ROW_METERS = {"rowsRead": "sqlite_rows_read", "rowsWritten": "sqlite_rows_written"}
STATUSES = ("final", "partial", "failed")


def row_count(value):
    amount = number(value)
    if amount != amount.to_integral_value():
        raise ValueError("SQLite cursor counters require whole quantities")
    return int(amount)


def cursor_measurement(document):
    versioned(document)
    required = {"version", "account", "scope", "window", "expected_cursors", "cursors"}
    optional = {"workload", "workload_sha256", "output_sha256"}
    if not required <= document.keys() <= required | optional:
        raise ValueError("expected a redacted Durable Object cursor evidence envelope")
    account, scope = (identifier(document[key]) for key in ("account", "scope"))
    window = utc_window(document["window"])
    raw_expected = document["expected_cursors"]
    expected = None if raw_expected is None else row_count(raw_expected)
    cursors = document["cursors"]
    if not isinstance(cursors, list) or len(cursors) > 10000:
        raise ValueError("provide up to 10000 redacted cursor records")
    if expected is not None and len(cursors) > expected:
        raise ValueError("received more cursors than the reviewed scope permits")
    totals = dict.fromkeys(ROW_METERS, 0)
    final_counts = dict.fromkeys(ROW_METERS, 0)
    occurrences = dict.fromkeys(STATUSES, 0)
    for record in cursors:
        if not isinstance(record, dict) or not {"status"} <= record.keys() <= {"status", *ROW_METERS}:
            raise ValueError("cursors require only status and redacted row counters")
        status = record["status"]
        if status not in STATUSES:
            raise ValueError("cursor status requires final, partial or failed")
        occurrences[status] += 1
        for field in ROW_METERS:
            raw = record.get(field)
            if raw is None:
                continue
            count = row_count(raw)
            if status != "failed":
                totals[field] += count
                final_counts[field] += status == "final"
    usage, bounds = {}, {}
    for field, meter in ROW_METERS.items():
        key, total = f"{account}/{meter}", row_count(totals[field])
        complete = final_counts[field] == expected
        usage[key] = dict(unit="count", value=total if complete else None)
        if not complete:
            bounds[key] = dict(low=total, high=None)
    workload = identifier(document["workload"]) if document.get("workload") is not None else None
    report = dict(version=1, kind="measured", scope=scope, window=window, workload=workload, coverage="partial",
                  source="Cloudflare Durable Object SQLite cursor counters", usage=usage,
                  diagnostics=dict(expected=expected, observed=len(cursors), partial=occurrences["partial"],
                                   failed=occurrences["failed"]))
    if bounds:
        report["usage_bounds"] = bounds
    if "workload_sha256" in document:
        report["workload_sha256"] = workload_digest(document["workload_sha256"])
    if "output_sha256" in document:
        report["output_sha256"] = output_hashes(document["output_sha256"])
    return report
