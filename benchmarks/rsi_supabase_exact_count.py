"""Check exact-count source signals and characterize local PostgreSQL count work."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shlex
from shutil import which
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_supabase_default_select import CREATE, FROM, digest
from engine.discovery import scan

SUITE = "supabase-exact-count-cost-signal"
PROTOCOL = "rsi/supabase-exact-count-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_exact_count.py"
INPUTS = ("benchmarks/rsi_supabase_default_select.py",)
RULE = "exact-row-count"


def query(columns, options, suffix=""):
    return CREATE + f"{FROM}.select({columns}, {options}){suffix};"


FIXTURES = {
    "head-exact": query("'*'", "{head: true, count: 'exact'}"),
    "rows-exact": query("'*'", "{head: false, count: 'exact'}"),
    "narrow-filtered": query("'id'", "{count: 'exact'}", ".eq('id', 1)"),
    "dynamic-columns": query("columns", "{count: 'exact'}"),
    "undefined-columns": query("undefined", "{head: true, count: 'exact'}"),
    "quoted": query("'*'", "{ 'head': true, /* count for pagination */ \"count\": 'exact', }"),
    "planned": query("'*'", "{head: true, count: 'planned'}"),
    "estimated": query("'*'", "{count: 'estimated'}"),
    "mutation": CREATE + f"{FROM}.update({{flagged: true}}).select('*', {{count: 'exact'}});",
    "unknown-options": query("'id'", "params"),
    "override": query("'id'", "{count: 'exact', count: 'planned'}"),
    "spread": query("'id'", "{count: 'exact', ...extra}"),
    "string-hint": query("'id'", "{note: 'count: exact'}"),
}


@contextmanager
def disposable_postgres():
    bin_dir = os.environ.get("FRUGAL_POSTGRES_BIN")
    binary = {name: which(name, path=bin_dir) for name in ("initdb", "pg_ctl", "psql")}
    if not all(binary.values()):
        raise ValueError("install PostgreSQL binaries or set FRUGAL_POSTGRES_BIN")
    # A short private path fits Unix socket limits. The server does not listen on TCP.
    with TemporaryDirectory(prefix="frugal-count-", dir="/tmp") as location:
        scratch = Path(location)
        data = scratch / "data"
        log = scratch / "postgres.log"
        port = "55432"
        subprocess.run([binary["initdb"], "-D", str(data), "-U", "frugal", "--auth=trust", "--no-locale",
                        "--encoding=UTF8"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True, timeout=20)
        options = shlex.join(["-k", str(scratch), "-p", port, "-c", "listen_addresses=", "-c", "autovacuum=off",
                              "-c", "max_parallel_workers_per_gather=0"])
        control = [binary["pg_ctl"], "-D", str(data)]
        try:
            subprocess.run(control + ["-l", str(log), "-o", options, "-w", "-t", "10", "start"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True, timeout=20)

            def sql(source):
                return subprocess.check_output([binary["psql"], "-h", str(scratch), "-p", port, "-U", "frugal",
                                                "-d", "postgres", "-X", "-qAt", "-w", "-v", "ON_ERROR_STOP=1"],
                                               input=source, text=True, stderr=subprocess.PIPE, timeout=10)

            yield sql
        finally:
            if (data / "postmaster.pid").is_file():
                subprocess.run(control + ["-m", "fast", "-w", "-t", "10", "stop"], stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, check=True, timeout=20)


def inspect_count(sql, predicate):
    query = f"SELECT count(*) FROM count_fixture WHERE {predicate};"
    observed = int(sql(query))
    actual = json.loads(sql("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) " + query))[0]
    scan_node, = actual["Plan"]["Plans"]
    planned = json.loads(sql(f"EXPLAIN (FORMAT JSON) SELECT 1 FROM count_fixture WHERE {predicate};"))[0]["Plan"]
    visits = scan_node["Actual Rows"] + scan_node.get("Rows Removed by Filter", 0)
    return dict(actual=observed, visits=visits, estimated=planned["Plan Rows"],
                planned_executed="Actual Rows" in planned, plan=scan_node["Node Type"],
                buffers=sum(scan_node.get(key, 0) for key in ("Shared Hit Blocks", "Shared Read Blocks")),
                execution_ms=actual["Execution Time"])


def database():
    with disposable_postgres() as sql:
        version = int(sql("SHOW server_version_num;"))
        sql("""CREATE UNLOGGED TABLE count_fixture (id integer PRIMARY KEY, flagged boolean,
               payload text);
               INSERT INTO count_fixture SELECT n, n % 100 = 0, repeat('x', 64)
               FROM generate_series(1, 20000) n;
               ANALYZE count_fixture;""")
        initial = inspect_count(sql, "flagged")
        indexed = inspect_count(sql, "id = 1234")
        sql("UPDATE count_fixture SET flagged = true WHERE id <= 10000 AND NOT flagged;")
        drift = inspect_count(sql, "flagged")
    return dict(version=version, initial=initial, indexed=indexed, drift=drift)


def measure(contract):
    rows = {}
    ordinary = digest(scan(ROOT / "benchmarks/fixtures/node"))
    with TemporaryDirectory() as directory:
        target = Path(directory) / "query.ts"
        for name in contract["scenarios"]:
            if name == "database":
                rows[name] = database()
                continue
            target.write_text(FIXTURES[name])
            findings = scan(target.parent)["findings"]
            rows[name] = dict(lines=[row["line"] for row in findings if row["rule"] == RULE],
                              other=digest([row for row in findings if row["rule"] != RULE]), ordinary=ordinary)
    return rows


def compare(rows, baseline, contract):
    work = rows["database"]
    before, indexed, drift = (work[key] for key in ("initial", "indexed", "drift"))
    return (all(row["lines"] == ([3] if name in contract["positive"] else []) and
                row["other"] == baseline[name]["other"] and row["ordinary"] == baseline[name]["ordinary"]
                for name, row in rows.items() if name != "database") and
            all(not row["lines"] for name, row in baseline.items() if name != "database") and
            before["actual"] == 200 and before["visits"] == 20000 and indexed["visits"] == indexed["actual"] == 1 and
            drift["actual"] == 10100 and drift["visits"] == 20000 and drift["estimated"] * 4 < drift["actual"] and
            all(case["planned_executed"] is False for case in (before, indexed, drift)))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
