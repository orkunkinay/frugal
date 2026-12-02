"""Compare sanitized execution counters with synthetic and real local plan evidence."""

from copy import deepcopy
from fractions import Fraction
from importlib import import_module
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_supabase_exact_count import disposable_postgres
from engine.data import as_json, decode_json

SUITE = "postgres-execution-plan-evidence"
PROTOCOL = "rsi/postgres-plan-protocol-v1.json"
HARNESS = "benchmarks/rsi_postgres_plan.py"
INPUTS = ("benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py")
PRIVATE = "PRIVATE_PLAN_CONTENT"


def plan(kind, estimate, loops=None, rows=None, **details):
    result = {"Node Type": kind, "Plan Rows": estimate, **details}
    if loops is not None:
        result["Actual Loops"] = loops
    if rows is not None:
        result["Actual Rows"] = rows
    return result


def fixture(name):
    seq = plan("Seq Scan", 5, 1, 7, Filter=PRIVATE, **{"Rows Removed by Filter": 1, "Shared Hit Blocks": 50})
    index = plan("Index Scan", 2, 3, 2, **{"Rows Removed by Filter": 1, "Shared Read Blocks": 2, "Index Name": PRIVATE})
    node = plan("Nested Loop", 20, 1, 6, Plans=[seq, index], **{"Shared Hit Blocks": 100, "Shared Read Blocks": 3})
    if name == "parallel":
        bitmap = plan("Bitmap Index Scan", 100, 1, 30, **{"Shared Hit Blocks": 16})
        heap = plan("Bitmap Heap Scan", 4, 3, 3, Plans=[bitmap], Workers=[{"Actual Rows": 999}],
                    **{"Rows Removed by Filter": 2, "Rows Removed by Index Recheck": 1})
        node = plan("Gather", 12, 1, 9, Plans=[heap], **{"Shared Hit Blocks": 70, "Shared Read Blocks": 0})
    elif name == "planned":
        node = plan("Seq Scan", 500, Filter=PRIVATE, **{"Shared Hit Blocks": 9})
    elif name == "zero-loops":
        node = plan("Append", 1, 1, 0, Plans=[plan("Index Scan", 1, 0)])
    elif name == "incomplete":
        node = plan("Append", 20, 1, 11, Plans=[plan("Seq Scan", 9, 1, 7), plan("Index Scan", 11, 2)])
    elif name == "unsupported":
        node = plan("Append", 20, 1, 11, Plans=[plan("Seq Scan", 9, 1, 7), plan(f"{PRIVATE} Scan", 7, 1, 4)])
    elif name == "empty":
        node = plan("Result", 1, 1, 1)
    elif name == "fractional":
        node = plan("Index Scan", 2, 4, "1.8")
    elif name == "no-buffers":
        node = plan("Seq Scan", 2, 1, 3)
    elif name == "bad-loops":
        node = plan("Index Scan", 2, "1.5", 1)
    elif name == "negative":
        node = plan("Index Scan", 2, 1, -3)
    elif name == "deep":
        for _ in range(35):
            node = plan("Append", 1, Plans=[node])
    data = [{"Plan": node, "Query Text": PRIVATE}]
    return data * 2 if name == "multiple" else data


def real_plan():
    with disposable_postgres() as sql:
        sql("""CREATE UNLOGGED TABLE plan_fixture (id integer, active boolean);
               INSERT INTO plan_fixture SELECT n, n % 100 = 0 FROM generate_series(1, 20000) n;
               ANALYZE plan_fixture;""")
        content = sql("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) SELECT count(*) FROM plan_fixture WHERE active;")
    return decode_json(content.encode())


def rational(value):
    return None if value is None else str(Fraction(value))


def inspect(report, name):
    buffers = report["execution_buffers"] or {}
    counts = report["scans"].get("Index Scan", {})
    return [report["mode"], rational(report["row_visits_proxy"]), rational(report["known_row_visits_proxy"]),
            report["unmodeled_scan_nodes"], rational(report["output_rows_proxy"]), rational(report["planned_output_rows"]),
            None if name == "database" else [rational(buffers.get(key)) for key in ("shared_hits", "shared_reads")],
            [rational(counts.get(key)) for key in ("loops", "row_visits_proxy")]]


def measure(contract):
    try:
        importer = import_module("engine.postgres_plan").summarize_postgres_plan
    except ModuleNotFoundError:
        importer = None
    rows = {}
    for name in contract["scenarios"]:
        raw = real_plan() if name == "database" else fixture(name)
        doc = dict(version=1, scope="fixture", source="reviewed local plan", explain=raw)
        saved = deepcopy(doc)
        report, values, error = None, None, None
        if importer is not None:
            try:
                report = importer(doc)
            except ValueError as problem:
                error = str(problem)
            else:
                values = inspect(report, name)
        rows[name] = dict(available=importer is not None, unchanged=doc == saved, private=PRIVATE not in as_json(report),
                          values=values, error=error, actual_database_time=(name != "database" or
                            (report is not None and report["execution_ms"] is not None)))
    return rows


def compare(rows, baseline, contract):
    return (all(not row["available"] for row in baseline.values()) and all(
        row["available"] is True and row["unchanged"] is True and row["private"] is True
        and row["actual_database_time"] is True and row["error"] == contract["errors"].get(key)
        and row["values"] == contract["targets"].get(key) for key, row in rows.items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
