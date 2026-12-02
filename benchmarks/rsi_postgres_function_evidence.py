"""Gate reviewed transaction function counts with matched PostgreSQL executions."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.policy_invocations import wrapped_rls_expression
from benchmarks.frozen import run
from benchmarks.rsi_policy_invocations import context, setup
from benchmarks.rsi_supabase_exact_count import disposable_postgres
from engine.data import as_json, decode_json
from engine.measurement import measurement
from engine.policy import check
from engine.postgres_plan import postgres_plan_measurement, summarize_postgres_plan

SUITE = "postgres-transaction-helper-evidence"
PROTOCOL = "rsi/postgres-function-evidence-protocol-v1.json"
HARNESS = "benchmarks/rsi_postgres_function_evidence.py"
INPUTS = ("benchmarks/rsi_policy_invocations.py", "benchmarks/fixtures/policy_invocations.py",
          "benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py")
PRIVATE = "SYNTHETIC PRIVATE SQL TEXT"
METER = "postgres/function.policy-identity"
SCOPED = {"basis": "transaction"}
ABSENT = object()
INVALID = {
    "cumulative": dict(basis="database", counts={"policy-identity": 10}),
    "negative": dict(SCOPED, counts={"policy-identity": -1}),
    "fractional": dict(SCOPED, counts={"policy-identity": "1.5"}),
    "unsafe-alias": dict(SCOPED, counts={PRIVATE: 3}),
    "long-alias": dict(SCOPED, counts={"a" * 56: 3}),
    "extra": dict(SCOPED, counts={"policy-identity": 3}, raw=PRIVATE),
    "missing-table": dict(SCOPED, counts=None),
    "too-many": dict(SCOPED, counts={f"func-{index}": 1 for index in range(33)}),
}


def envelope(explain, recorded=ABSENT, *, observed=None):
    result = dict(version=1, scope="policy-call-test", source="reviewed-local-plan",
                  workload="authorized-list", output_sha256={"rows": observed}, explain=explain)
    if recorded is not ABSENT:
        result["function_stats"] = recorded
    return result


def fixture(name):
    root = {"Node Type": "Seq Scan", "Plan Rows": 2, "Filter": PRIVATE}
    if name != "planned":
        root.update({"Actual Rows": 2, "Actual Loops": 1})
    counts = {"policy-identity": None if name == "unavailable" else 0}
    if name == "mixed":
        counts.update({"row-filter": "17", "opaque-helper": None})
    evidence = INVALID.get(name, dict(SCOPED, counts=counts)) if name != "legacy" else ABSENT
    return envelope([{"Plan": root, "Query Text": PRIVATE}], evidence)


def database_pair():
    reports = []
    with disposable_postgres() as sql:
        setup(sql, 20000)
        source = "SELECT id FROM item ORDER BY id"
        principal = context("fixture_reader", 1)
        for expression in ("owner_id = fixture_identity()", wrapped_rls_expression(False)):
            sql(f"DROP POLICY IF EXISTS visible ON item; CREATE POLICY visible ON item FOR SELECT TO fixture_reader USING ({expression});")
            raw = sql("BEGIN; SET LOCAL track_functions='all'; " + principal +
                      " EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) " + source + "; RESET ROLE; "
                      "SELECT coalesce((SELECT calls FROM pg_stat_xact_user_functions WHERE funcname='fixture_identity'),0); ROLLBACK;")
            plan, calls = raw.strip().rsplit("\n", 1)
            output = sql("BEGIN; " + principal + source + "; ROLLBACK;").encode()
            observed = sha256(output).hexdigest()
            reports.append(envelope(decode_json(plan.encode()), dict(SCOPED, counts={"policy-identity": int(calls)}),
                                    observed=observed))
    return reports


def gate(sample, baseline=None):
    policy = dict(version=1, scope=sample["scope"], workload=sample["workload"],
                  constraints=[dict(id="policy-work", metric=METER, unit="count",
                                    op="max" if baseline is None else "max_increase", limit=0)])
    if baseline is not None:
        policy["match_outputs"] = ["rows"]
    result = check(policy, measurement(sample), measurement(baseline) if baseline is not None else None)
    return [result["pass_"], result["checks"][0]["status"], result.get("output_match", {}).get("rows")]


def observe(raw, baseline, name):
    saved = deepcopy(raw)
    legacy = None
    errors = []
    rendered = []
    counts = usage = decision = None
    try:
        summary = summarize_postgres_plan(raw)
        legacy = [summary["mode"], summary["scans"], summary["output_rows_proxy"]]
        counts = summary.get("function_calls")
        rendered.append(as_json(summary))
        sample = postgres_plan_measurement(raw)
        rendered.append(as_json(sample))
    except ValueError as error:
        errors.append(str(error))
    else:
        usage = {key.split("function.", 1)[1]: value for key, value in sample["usage"].items()
                 if key.startswith("postgres/function.")}
        decision = gate(sample, baseline) if name in {"live-improved", "live-reverse", "changed-output"} else (
            gate(sample) if name in {"legacy", "zero", "unavailable"} else None)
    return decode_json(as_json(dict(legacy=legacy, error=errors[0] if errors else None, counts=counts,
                                    usage=usage, gate=decision, unchanged=raw == saved,
                                    private=all(PRIVATE not in value for value in (*rendered, *errors)))).encode())


def measure(contract):
    direct, improved = database_pair()
    changed = deepcopy(improved)
    changed["output_sha256"]["rows"] = "0" * 64
    live = {"live-improved": (improved, direct), "live-reverse": (direct, improved), "changed-output": (changed, direct)}
    rows = {}
    for name in contract["scenarios"]:
        raw, baseline = live[name] if name in live else (fixture(name), None)
        observed = observe(raw, postgres_plan_measurement(baseline) if baseline is not None else None, name)
        if name in live:
            observed["obtained"] = str(raw["function_stats"]["counts"]["policy-identity"])
        rows[name] = observed
    return rows


def compare(rows, baseline, contract):
    for name, row in rows.items():
        old = baseline[name]
        if not (row["unchanged"] is row["private"] is True and old["counts"] is None
                and row["error"] == contract["errors"].get(name)):
            return False
        if row["error"] is not None:
            continue
        required = {"policy-identity": row["obtained"]} if name in contract["live"] else contract["counts"].get(name)
        usage = {} if required is None else {field: dict(unit="count", value=value) for field, value in required.items()}
        if not (row["legacy"] == old["legacy"] and row["counts"] == required and row["usage"] == usage
                and row["gate"] == contract["gates"].get(name)):
            return False
    return (int(rows["live-reverse"]["obtained"]) >= contract["minimum_direct"]
            and rows["live-improved"]["obtained"] == rows["changed-output"]["obtained"] == "1")


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
