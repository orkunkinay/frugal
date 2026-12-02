"""Summarize an offline PostgreSQL JSON plan without copying source text."""

from decimal import Context, localcontext

from .data import ZERO, identifier, number, output_hashes, utc_window, versioned, workload_digest

SCAN_TYPES = frozenset({"Seq Scan", "Sample Scan", "Index Scan", "Index Only Scan", "Bitmap Heap Scan",
                        "Tid Scan", "Tid Range Scan"})
BUFFERS = {"shared_hits": "Shared Hit Blocks", "shared_reads": "Shared Read Blocks",
           "local_hits": "Local Hit Blocks", "local_reads": "Local Read Blocks",
           "temp_reads": "Temp Read Blocks", "temp_writes": "Temp Written Blocks"}
WAL = {"wal_records": "WAL Records", "wal_bytes": "WAL Bytes", "wal_full_page_images": "WAL FPI"}
MAX_NODES = 512
MAX_DEPTH = 32


def counter(value, *, count_of=None):
    if value is None:
        return None
    try:
        amount = number(value)
    except ValueError:
        raise ValueError("invalid plan counter") from None
    if count_of and amount != amount.to_integral_value():
        raise ValueError(f"plan {count_of} require nonnegative whole counts")
    return amount


def plan_nodes(root):
    pending = [(root, 1)]
    count = 0
    while pending:
        node, depth = pending.pop()
        count += 1
        if depth > MAX_DEPTH:
            raise ValueError("PostgreSQL plan exceeds the inspection limits")
        if not isinstance(node, dict) or not isinstance(node.get("Node Type"), str) or not node["Node Type"]:
            raise ValueError("invalid PostgreSQL plan node")
        children = node.get("Plans", [])
        if not isinstance(children, list):
            raise ValueError("plan children must be a list")
        if count + len(pending) + len(children) > MAX_NODES:
            raise ValueError("PostgreSQL plan exceeds the inspection limits")
        pending.extend((child, depth + 1) for child in reversed(children))
        yield node


def observed_scan_rows(node, loops):
    if loops is None or not loops:
        return loops
    rows = [counter(node.get("Actual Rows")), counter(node.get("Rows Removed by Filter", 0)),
            counter(node.get("Rows Removed by Index Recheck", 0))]
    return None if None in rows else sum(rows, ZERO) * loops


def transaction_function_stats(raw):
    required = {"basis", "counts"}
    if (not isinstance(raw, dict) or not required <= raw.keys() <= required | {"self_ms", "inclusive_ms"}
            or raw["basis"] != "transaction"):
        raise ValueError("expected transaction-scoped PostgreSQL function stats")
    counts = raw["counts"]
    if not isinstance(counts, dict) or not 1 <= len(counts) <= 32:
        raise ValueError("provide 1–32 reviewed PostgreSQL function counters")
    called = {}
    for alias, value in counts.items():
        identifier(f"function.{identifier(alias)}")
        called[alias] = counter(value, count_of="function calls")
    result = {"function_calls": called}
    for field in ("self_ms", "inclusive_ms"):
        if field not in raw:
            continue
        observed = raw[field]
        if not isinstance(observed, dict) or not observed or observed.keys() - counts.keys():
            raise ValueError("function timings must name declared counters")
        timing = {}
        for alias, value in observed.items():
            if field == "self_ms":
                identifier(f"function_self.{alias}")
            amount = counter(value)
            if called[alias] == ZERO and amount not in (None, ZERO):
                raise ValueError("zero function calls cannot include positive timing")
            timing[alias] = amount
        result[f"function_{field}"] = timing
    inclusive = result.get("function_inclusive_ms", {})
    for alias, own in result.get("function_self_ms", {}).items():
        total = inclusive.get(alias)
        if own is not None and total is not None and own > total:
            raise ValueError("function self time exceeds inclusive time")
    return result


def summarize_postgres_plan(document):
    """Report measured proxies separately from planned row estimates."""
    versioned(document)
    scope, source = document.get("scope"), document.get("source")
    if any(not isinstance(item, str) or not item.strip() or len(item) > 200 for item in (scope, source)):
        raise ValueError("plan evidence requires reviewed scope and source labels")
    plans = document.get("explain")
    if (not isinstance(plans, list) or len(plans) != 1 or not isinstance(plans[0], dict)
            or not isinstance(plans[0].get("Plan"), dict)):
        raise ValueError("expected one PostgreSQL JSON statement plan")
    statement = plans[0]
    root = statement["Plan"]
    with localcontext(Context(prec=96)):
        summary = summarize_statement(root, statement, scope, source)
        if "function_stats" in document:
            if summary["mode"] != "executed":
                raise ValueError("function stats require observed plan execution")
            summary.update(transaction_function_stats(document["function_stats"]))
        return summary


def postgres_plan_measurement(document):
    """Export executed plan counters for the existing measured policy gate."""
    summary = summarize_postgres_plan(document)
    if summary["mode"] != "executed":
        raise ValueError("plan measurements require observed execution")
    buffers = summary["execution_buffers"] or {}
    values = {
        "scan_row_visits_proxy": ("count", summary["row_visits_proxy"]),
        "query_output_rows_proxy": ("count", summary["output_rows_proxy"]),
        "execution_ms": ("ms", summary["execution_ms"]),
        "shared_block_reads": ("count", buffers.get("shared_reads")),
    }
    for name, value in summary.get("execution_wal", {}).items():
        values[name] = ("bytes" if name == "wal_bytes" else "count", value)
    for alias, value in summary.get("function_calls", {}).items():
        values[f"function.{alias}"] = ("count", value)
    for alias, value in summary.get("function_self_ms", {}).items():
        values[f"function_self.{alias}"] = ("ms", value)
    usage = {f"postgres/{name}": dict(unit=unit, value=None if value is None else number(value))
             for name, (unit, value) in values.items()}
    workload = identifier(document["workload"]) if document.get("workload") is not None else None
    result = dict(version=1, kind="measured", scope=summary["scope"], source=summary["source"],
                  coverage="partial", workload=workload, usage=usage)
    if "window" in document:
        result["window"] = utc_window(document["window"])
    if "output_sha256" in document:
        result["output_sha256"] = output_hashes(document["output_sha256"])
    if "workload_sha256" in document:
        result["workload_sha256"] = workload_digest(document["workload_sha256"])
    return result


def summarize_statement(root, statement, scope, source):
    scans = {}
    known_visits = None
    unmodeled_nodes = count = 0
    executed = statement.get("Execution Time") is not None
    for node in plan_nodes(root):
        count += 1
        executed |= node.get("Actual Rows") is not None or node.get("Actual Loops") is not None
        kind = node["Node Type"]
        if kind not in SCAN_TYPES:
            unmodeled_nodes += kind.endswith(" Scan") and kind != "Bitmap Index Scan"
            continue
        loops = counter(node.get("Actual Loops"), count_of="loops and blocks")
        visits = observed_scan_rows(node, loops)
        if visits is not None:
            known_visits = (known_visits or ZERO) + visits
        grouped = scans.setdefault(kind, dict(nodes=0, loops=ZERO, row_visits_proxy=ZERO))
        grouped["nodes"] += 1
        grouped["loops"] = None if loops is None or grouped["loops"] is None else grouped["loops"] + loops
        prior = grouped["row_visits_proxy"]
        grouped["row_visits_proxy"] = None if prior is None or visits is None else prior + visits

    root_loops = counter(root.get("Actual Loops"), count_of="loops and blocks")
    root_rows = counter(root.get("Actual Rows"))
    output_rows = None if root_loops is None or root_rows is None else root_rows * root_loops
    estimated_output = counter(root.get("Plan Rows"))
    buffers = None
    if executed and any(key in root for key in BUFFERS.values()):
        # Root buffers already include their children, so summing nodes double-counts them.
        buffers = {name: counter(root.get(key), count_of="loops and blocks") for name, key in BUFFERS.items()}
    complete = not unmodeled_nodes and all(row["row_visits_proxy"] is not None for row in scans.values())
    summary = dict(version=1, kind="observability", scope=scope, source=source,
                   mode="executed" if executed else "planned", nodes=count, scans=scans,
                   row_visits_proxy=known_visits if complete else None, known_row_visits_proxy=known_visits,
                   unmodeled_scan_nodes=unmodeled_nodes, output_rows_proxy=output_rows, planned_output_rows=estimated_output,
                   execution_ms=counter(statement.get("Execution Time")), execution_buffers=buffers)
    if executed and any(key in root for key in WAL.values()):
        # Node instrumentation includes its children. Planning and later work are separate.
        summary["execution_wal"] = {name: counter(root.get(key), count_of="WAL counters") for name, key in WAL.items()}
    return summary
