"""Test whether the read benefit of a partial index extends to writes and storage."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_supabase_exact_count import disposable_postgres
from engine.data import decode_json

SUITE = "postgres-read-only-index-benefit"
PROTOCOL = "rsi/postgres-index-write-cost-protocol-v1.json"
HARNESS = "benchmarks/rsi_postgres_index_write_cost.py"
INPUTS = ("benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py")
SIDES = ("control", "indexed")
WAL = ("WAL Records", "WAL Bytes", "WAL FPI")


def fixture(sql):
    sql("""CREATE TABLE control_fixture (id integer, flagged boolean, payload integer);
           INSERT INTO control_fixture
           SELECT n, n % 100 = 0, n * 3 FROM generate_series(1, 20000) n;
           CREATE TABLE indexed_fixture (LIKE control_fixture);
           INSERT INTO indexed_fixture SELECT * FROM control_fixture;
           CREATE INDEX flagged_index ON indexed_fixture (id) WHERE flagged;
           VACUUM ANALYZE control_fixture;
           VACUUM ANALYZE indexed_fixture;""")


def observation(sql, query, *, read=False):
    statement, = decode_json(sql("EXPLAIN (ANALYZE, BUFFERS, WAL, TIMING OFF, FORMAT JSON) " + query).encode())
    root = statement["Plan"]
    visits = None
    if read:
        scan, = root["Plans"]
        supported = {"Seq Scan", "Index Scan", "Index Only Scan", "Bitmap Heap Scan"}
        if scan["Node Type"] not in supported or scan["Actual Loops"] != 1:
            raise ValueError("local read used an unsupported scan")
        visits = scan["Actual Rows"] + scan.get("Rows Removed by Filter", 0) + scan.get("Rows Removed by Index Recheck", 0)
    if any(type(root.get(key)) is not int or root[key] < 0 for key in WAL):
        raise ValueError("local PostgreSQL did not report comparable WAL counters")
    return dict(visits=visits, wal_records=root[WAL[0]], wal_bytes=root[WAL[1]], full_page_images=root[WAL[2]],
                shared_blocks=root.get("Shared Hit Blocks", 0) + root.get("Shared Read Blocks", 0),
                execution_ms=statement["Execution Time"])


def measure(contract):
    repetitions = contract["repetitions"]
    rows = {}
    with disposable_postgres() as sql:
        fixture(sql)
        for name in contract["scenarios"]:
            start = 20001 + 100 * repetitions * len(rows)
            metrics = {side: [] for side in SIDES}
            count_before = int(sql("SELECT count(*) FROM control_fixture;"))
            for run_number in range(repetitions):
                for side in SIDES[::1 if run_number % 2 == 0 else -1]:
                    table = side + "_fixture"
                    read = name == "selective-read"
                    if read:
                        query = f"SELECT count(*) FROM {table} WHERE flagged;"
                    else:
                        first = start + 100 * run_number
                        predicate = {"excluded-insert": "false", "eligible-insert": "true", "mixed-insert": "id % 5 = 0"}[name]
                        query = (f"INSERT INTO {table} SELECT id, {predicate}, id * 3 "
                                 f"FROM generate_series({first}, {first + 99}) id;")
                    metrics[side].append(observation(sql, query, read=read))
            parity = sql("""SELECT NOT EXISTS (
                (SELECT * FROM control_fixture EXCEPT ALL SELECT * FROM indexed_fixture)
                UNION ALL
                (SELECT * FROM indexed_fixture EXCEPT ALL SELECT * FROM control_fixture));""").strip() == "t"
            counts = [int(sql(f"SELECT count(*) FROM {side}_fixture WHERE flagged;")) for side in SIDES]
            total = int(sql("SELECT count(*) FROM control_fixture;"))
            index_bytes = int(sql("SELECT pg_relation_size('flagged_index');"))
            rows[name] = dict(contents_equal=parity, count_results=counts, inserted=total - count_before,
                              index_bytes=index_bytes, samples=metrics)
    return rows


def compare(rows, baseline, contract):
    for key, row in rows.items():
        old = baseline[key]
        if not (row["contents_equal"] is old["contents_equal"] is True
                and row["count_results"] == old["count_results"] == [contract["expected_counts"][key]] * 2
                and row["inserted"] == old["inserted"] == contract["inserted"][key]
                and all(len(row["samples"][side]) == len(old["samples"][side]) == contract["repetitions"] for side in SIDES)):
            raise ValueError("index trial did not preserve the frozen workload and output")
    approved = all(row["index_bytes"] <= contract["additional_index_bytes_limit"] and all(
        trial["wal_records"] <= original["wal_records"] and trial["wal_bytes"] <= original["wal_bytes"]
        for original, trial in zip(row["samples"]["control"], row["samples"]["indexed"], strict=True))
        for row in rows.values())
    reads = rows["selective-read"]["samples"]
    return approved and all(trial["visits"] * contract["required_scan_reduction"] <= original["visits"]
                            for original, trial in zip(reads["control"], reads["indexed"], strict=True))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
