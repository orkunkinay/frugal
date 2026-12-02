"""Test whether summing PostgreSQL inclusive function times double-counts work."""

from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_supabase_exact_count import disposable_postgres
from engine.data import as_json, decode_json

SUITE = "postgres-inclusive-function-time-additivity"
PROTOCOL = "rsi/postgres-inclusive-time-protocol-v1.json"
HARNESS = "benchmarks/rsi_postgres_inclusive_time.py"
INPUTS = ("benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py")
EXPRESSIONS = {
    "nested": "fixture_parent(n)",
    "top-level": "fixture_leaf(n) + fixture_sibling(n)",
    "mixed": "fixture_parent(n) + fixture_leaf(n + 2)",
    "omitted-child": "fixture_parent(n)",
    "not-tracked": "fixture_parent(n)",
}


def setup(sql, steps):
    sql(f"""
      CREATE FUNCTION fixture_leaf(n integer) RETURNS integer STABLE LANGUAGE plpgsql
        AS $$ DECLARE value integer := n; BEGIN
        FOR step IN 1..{steps} LOOP value := (value + step) % 32749; END LOOP;
        RETURN value; END; $$;
      CREATE FUNCTION fixture_parent(n integer) RETURNS integer STABLE LANGUAGE plpgsql
        AS $$ BEGIN RETURN fixture_leaf(n) + fixture_leaf(n + 1); END; $$;
      CREATE FUNCTION fixture_sibling(n integer) RETURNS integer STABLE LANGUAGE plpgsql
        AS $$ BEGIN RETURN n * 2; END; $$;
    """)


def expected(name, inputs, steps):
    offset = steps * (steps + 1) // 2

    def leaf(index):
        return (index + offset) % 32749

    values = range(1, inputs + 1)
    if name == "top-level":
        return sum(leaf(index) + index * 2 for index in values)
    return sum(leaf(index) + leaf(index + 1) + (leaf(index + 2) if name == "mixed" else 0) for index in values)


def observed(sql, name, contract):
    track = "none" if name == "not-tracked" else "all"
    filter_ = "WHERE funcname <> 'fixture_leaf'" if name == "omitted-child" else ""
    lines = sql(f"""BEGIN; SET LOCAL track_functions='{track}';
                    SELECT sum({EXPRESSIONS[name]}) FROM generate_series(1,{contract["inputs"]}) n;
                    SELECT funcname,calls,total_time,self_time FROM pg_stat_xact_user_functions {filter_} ORDER BY funcname;
                    ROLLBACK;""").splitlines()
    output, *statistics = lines
    parsed = {}
    for record in statistics:
        alias, calls, inclusive, exclusive = record.split("|")
        parsed[alias.removeprefix("fixture_")] = dict(calls=int(calls), inclusive_ms=Decimal(inclusive),
                                                     self_ms=Decimal(exclusive))
    return dict(result=int(output), oracle=expected(name, contract["inputs"], contract["steps"]) == int(output),
                functions=parsed, inclusive_sum_ms=sum(row["inclusive_ms"] for row in parsed.values()) if parsed else None,
                self_sum_ms=sum(row["self_ms"] for row in parsed.values()) if parsed else None)


def measure(contract):
    with disposable_postgres() as sql:
        setup(sql, contract["steps"])
        result = {name: observed(sql, name, contract) for name in contract["scenarios"]}
    return decode_json(as_json(result).encode())


def compare(rows, baseline, contract):
    for name, row in rows.items():
        prior = baseline[name]
        if not (row["oracle"] is prior["oracle"] is True and row["result"] == prior["result"]
                and {key: value["calls"] for key, value in row["functions"].items()} == contract["calls"][name]
                and {key: value["calls"] for key, value in prior["functions"].items()} == contract["calls"][name]):
            raise ValueError("function profiling workload changed")
        if not row["functions"]:
            if row["inclusive_sum_ms"] is not None or row["self_sum_ms"] is not None:
                raise ValueError("untracked time must remain unknown")
            continue
        for value in row["functions"].values():
            if not Decimal(value["inclusive_ms"]) >= Decimal(value["self_ms"]) >= 0:
                raise ValueError("invalid function timing counters")
        if Decimal(row["inclusive_sum_ms"]) < Decimal(row["self_sum_ms"]):
            raise ValueError("invalid aggregate function timings")
    top = rows["top-level"]
    if abs(Decimal(top["inclusive_sum_ms"]) - Decimal(top["self_sum_ms"])) > Decimal(".01"):
        raise ValueError("independent top-level functions do not agree")
    return all(100 * Decimal(rows[name]["inclusive_sum_ms"])
               <= contract["maximum_ratio_percent"] * Decimal(rows[name]["self_sum_ms"])
               for name in contract["complete"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
