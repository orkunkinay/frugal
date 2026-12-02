"""Verify separately scoped PostgreSQL helper timing and measured policy gates."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_postgres_function_evidence import envelope
from benchmarks.rsi_postgres_inclusive_time import setup
from benchmarks.rsi_supabase_exact_count import disposable_postgres
from engine.data import as_json, decode_json
from engine.measurement import measurement
from engine.policy import check
from engine.postgres_plan import postgres_plan_measurement, summarize_postgres_plan

SUITE = "postgres-self-time-meter-evidence"
PROTOCOL = "rsi/postgres-self-time-protocol-v1.json"
HARNESS = "benchmarks/rsi_postgres_self_time.py"
INPUTS = ("benchmarks/rsi_postgres_function_evidence.py", "benchmarks/rsi_postgres_inclusive_time.py",
          "benchmarks/rsi_policy_invocations.py", "benchmarks/fixtures/policy_invocations.py",
          "benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py")
BASE = dict(basis="transaction", counts={"policy-helper": 12})
PRIVATE = "SYNTHETIC PRIVATE QUERY TEXT"
OPTIONS = {
    "counts-only": BASE,
    "both": dict(BASE, self_ms={"policy-helper": "1.7"}, inclusive_ms={"policy-helper": "8"}),
    "unavailable": dict(BASE, self_ms={"policy-helper": None}, inclusive_ms={"policy-helper": "2"}),
    "inclusive-only": dict(BASE, inclusive_ms={"policy-helper": "8"}),
    "zero": dict(basis="transaction", counts={"policy-helper": 0}, self_ms={"policy-helper": 0}),
    "count-unknown": dict(basis="transaction", counts={"policy-helper": None}, self_ms={"policy-helper": "3.9"}),
    "negative": dict(BASE, self_ms={"policy-helper": "-0.01"}),
    "inconsistent": dict(BASE, self_ms={"policy-helper": "5"}, inclusive_ms={"policy-helper": "4"}),
    "unexpected-alias": dict(BASE, self_ms={PRIVATE: 1}),
    "time-on-zero": dict(basis="transaction", counts={"policy-helper": 0}, inclusive_ms={"policy-helper": "2"}),
    "invalid-shape": dict(BASE, inclusive_ms=None),
    "time-alias-length": dict(basis="transaction", counts={"a" * 51: 3}, self_ms={"a" * 51: 1}),
    "alias-separation": dict(basis="transaction", counts={"policy-helper": 12, "policy-helper.self_ms": 4},
                             self_ms={"policy-helper": "1"}),
}


def local_report():
    with disposable_postgres() as sql:
        setup(sql, 6000)
        raw = sql("""BEGIN; SET LOCAL track_functions='all';
          EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) SELECT sum(fixture_parent(n)) FROM generate_series(1,64) n;
          SELECT jsonb_object_agg(substr(funcname,9),
            jsonb_build_object('calls',calls,'total',total_time,'own',self_time)) FROM pg_stat_xact_user_functions;
          ROLLBACK;""")
    explained, raw_stats = raw.strip().rsplit("\n", 1)
    stats = decode_json(raw_stats.encode())
    receipt = dict(basis="transaction", counts={name: item["calls"] for name, item in stats.items()},
                   self_ms={name: item["own"] for name, item in stats.items()},
                   inclusive_ms={name: item["total"] for name, item in stats.items()})
    return envelope(decode_json(explained.encode()), receipt)


def with_stats(stats):
    plan = {"Plan": {"Node Type": "Seq Scan", "Actual Rows": 1, "Actual Loops": 1, "Filter": PRIVATE}}
    return envelope([plan], stats)


def gate(sample, target):
    policy = dict(version=1, scope=sample["scope"], workload=sample["workload"], constraints=[
        dict(id="helper-elapsed", metric=target, unit="ms", op="max", limit=10000)])
    result = check(policy, measurement(sample))
    return [result["pass_"], result["checks"][0]["status"]]


def observe(original, name):
    source = deepcopy(original)
    raw = source["function_stats"]
    before = deepcopy(source)
    before["function_stats"] = {"basis": "transaction", "counts": raw["counts"]}
    legacy = sha256(as_json(postgres_plan_measurement(before)).encode()).hexdigest()
    try:
        summary = summarize_postgres_plan(source)
        sample = postgres_plan_measurement(source)
        body = as_json(summary) + as_json(sample)
    except ValueError as error:
        return dict(legacy=legacy, error=str(error), private=PRIVATE not in str(error), unchanged=source == original)
    prefix = "postgres/"
    selected = {key.removeprefix(prefix): value for key, value in sample["usage"].items()
                if key.startswith(("postgres/function.", "postgres/function_self."))}
    gates = [gate(sample, prefix + "function_self." + ("leaf" if name == "live" else "policy-helper")),
             gate(sample, prefix + "function_inclusive." + ("parent" if name == "live" else "policy-helper"))]
    result = dict(legacy=legacy, error=None, private=PRIVATE not in body, unchanged=source == original,
                  self_ms=summary.get("function_self_ms"), inclusive_ms=summary.get("function_inclusive_ms"),
                  usage=selected, gates=gates, coverage=sample["coverage"])
    return decode_json(as_json(result).encode())


def measure(contract):
    raw = local_report()
    output = {name: observe(raw if name == "live" else with_stats(OPTIONS[name]), name) for name in contract["scenarios"]}
    live = raw["function_stats"]
    output["live"]["obtained"] = decode_json(as_json({key: live[key] for key in ("counts", "self_ms", "inclusive_ms")}).encode())
    return output


def measure_maps(data):
    calls = {f"function.{key}": dict(unit="count", value=None if value is None else str(value))
             for key, value in data["counts"].items()}
    times = {f"function_self.{key}": dict(unit="ms", value=value) for key, value in data.get("self_ms", {}).items()}
    return calls | times


def compare(rows, baseline, contract):
    for name, row in rows.items():
        old = baseline[name]
        if not (row["private"] is row["unchanged"] is True and row["error"] == contract["errors"].get(name)
                and (name == "live" or row["legacy"] == old["legacy"])):
            return False
        if row["error"] is not None:
            continue
        data = row["obtained"] if name == "live" else contract["expected"][name]
        if not (row["self_ms"] == data.get("self_ms") and row["inclusive_ms"] == data.get("inclusive_ms")
                and row["usage"] == measure_maps(data) and row["coverage"] == "partial"
                and row["gates"] == [contract["self_gate"][name], [False, "unknown"]]):
            return False
    return rows["live"]["obtained"]["counts"] == baseline["live"]["obtained"]["counts"] == {"parent": 64, "leaf": 128}


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
