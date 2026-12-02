"""Exercise sanitized WAL counters and write policies against real and synthetic plans."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_postgres_index_write_cost import fixture as database_fixture
from benchmarks.rsi_supabase_exact_count import disposable_postgres
from engine.data import as_json, decode_json
from engine.measurement import measurement
from engine.policy import check
from engine.postgres_plan import postgres_plan_measurement, summarize_postgres_plan

SUITE = "postgres-plan-write-evidence"
PROTOCOL = "rsi/postgres-plan-wal-protocol-v1.json"
HARNESS = "benchmarks/rsi_postgres_plan_wal.py"
INPUTS = ("benchmarks/rsi_postgres_index_write_cost.py", "benchmarks/rsi_supabase_exact_count.py",
          "benchmarks/rsi_supabase_default_select.py")
METERS = ("wal_records", "wal_bytes", "wal_full_page_images")
KEYS = ("WAL Records", "WAL Bytes", "WAL FPI")
PRIVATE = "PRIVATE_PLAN_WAL_ANNOTATION"


def envelope(explain, output=None):
    return dict(version=1, scope="wal-fixture", source="captured local plan", workload="write-batch",
                output_sha256={"rows": sha256(output).hexdigest() if output is not None else None}, explain=explain)


def synthetic(case):
    root = {"Node Type": "ModifyTable", "Actual Loops": 1, "Actual Rows": 0, "Relation Name": PRIVATE}
    child = {"Node Type": "Result", "Actual Loops": 3, "Actual Rows": 10, "WAL Records": 77, "WAL Bytes": 777}
    if case == "zero":
        values = (0, 0, 0)
    elif case == "partial":
        values = (None, 42, None)
    elif case == "absent":
        values = (None, None, None)
    elif case == "negative":
        values = (8, -1, 2)
    elif case == "fractional":
        values = ("1.5", 1024, 2)
    else:
        values = (8, 1024, 2)
    root.update({key: value for key, value in zip(KEYS, values, strict=True) if value is not None})
    statement = {"Plan": dict(root, Plans=[child]), "Query Text": PRIVATE, "Execution Time": "1.5",
                 "Planning": {"WAL Records": 10, "WAL Bytes": 777}}
    if case == "planned":
        del statement["Execution Time"]
        for node in (statement["Plan"], child):
            node.pop("Actual Rows")
            node.pop("Actual Loops")
    return envelope([statement])


def captures():
    documents = []
    with disposable_postgres() as sql:
        database_fixture(sql)
        for side in ("control", "indexed"):
            table = side + "_fixture"
            plan = sql("EXPLAIN (ANALYZE, WAL, BUFFERS, TIMING OFF, FORMAT JSON) "
                       f"INSERT INTO {table} SELECT n, true, n * 3 FROM generate_series(20001, 20100) n;")
            output = sql(f"SELECT id, flagged, payload FROM {table} WHERE id > 20000 ORDER BY id;").encode()
            documents.append(envelope(decode_json(plan.encode()), output))
    return documents


def inspect(document, baseline, name):
    original = deepcopy(document)
    try:
        summary = summarize_postgres_plan(document)
    except ValueError as error:
        return dict(error=str(error), unchanged=document == original, private=PRIVATE not in str(error))
    row = dict(mode=summary["mode"], legacy=[summary["output_rows_proxy"], summary["row_visits_proxy"]],
               fields=summary.get("execution_wal"), usage=None, gate=None, export_error=None)
    texts = [as_json(summary)]
    try:
        sample = postgres_plan_measurement(document)
    except ValueError as error:
        texts.append(str(error))
        row["export_error"] = str(error)
    else:
        row["usage"] = {key: sample["usage"][f"postgres/{key}"] for key in METERS if f"postgres/{key}" in sample["usage"]}
        texts.append(as_json(sample))
        if name in {"local-indexed", "local-unindexed", "absent"}:
            limits = dict(version=1, scope=sample["scope"], workload=sample["workload"], match_outputs=["rows"],
                          constraints=[dict(id="wal-growth", metric="postgres/wal_bytes", unit="bytes", op="max_increase", limit=0)])
            if name == "absent":
                limits.pop("match_outputs")
            result = check(limits, measurement(sample), measurement(baseline))
            row["gate"] = [result["pass_"], result["checks"][0]["status"],
                           result.get("output_match", {}).get("rows")]
    row.update(error=None, unchanged=document == original, private=all(PRIVATE not in text for text in texts))
    return decode_json(as_json(row).encode())


def measure(contract):
    control, indexed = captures()
    baseline = postgres_plan_measurement(control)
    database = {"local-unindexed": control, "local-indexed": indexed}
    rows = {}
    for name in contract["scenarios"]:
        document = database[name] if name in database else synthetic(name)
        row = inspect(document, baseline, name)
        if name in database:
            row["raw"] = [str(document["explain"][0]["Plan"][field]) for field in KEYS]
        rows[name] = row
    return rows


def compare(rows, baseline, contract):
    for key, row in rows.items():
        previous = baseline[key]
        if not (row["unchanged"] is True and row["private"] is True and previous["fields"] is None
                and not previous["usage"] and row["error"] == contract["errors"].get(key)):
            return False
        if row["error"] is not None:
            continue
        if not (row["legacy"] == previous["legacy"] and row["mode"] == previous["mode"]
                and row["export_error"] == previous["export_error"] and row["gate"] == contract["gates"].get(key)):
            return False
        values = row.get("raw") if key in contract["database"] else contract["values"].get(key)
        fields = None if values is None else dict(zip(METERS, values, strict=True))
        usage = None if key == "planned" else ({name: {"unit": "bytes" if name == "wal_bytes" else "count", "value": value}
                                                for name, value in fields.items()} if fields else {})
        if row["fields"] != fields or row["usage"] != usage:
            return False
    before, after = (rows[key]["raw"] for key in contract["database"])
    return all(int(new) > int(old) > 0 for old, new in zip(before[:2], after[:2], strict=True))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
