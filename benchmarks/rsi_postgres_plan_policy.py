"""Exercise real before-and-after plans through the existing measured policy CLI."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_supabase_exact_count import disposable_postgres
from engine.data import as_json, decode_json

SUITE = "postgres-plan-policy-proxies"
PROTOCOL = "rsi/postgres-plan-policy-protocol-v1.json"
HARNESS = "benchmarks/rsi_postgres_plan_policy.py"
INPUTS = ("benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py")
MARKER = "PRIVATE_PLAN_POLICY_VALUE"
VISITS = "postgres/scan_row_visits_proxy"
OUTPUT = "postgres/query_output_rows_proxy"
READS = "postgres/shared_block_reads"
WINDOW = dict(start="2026-10-01T10:00:00Z", end="2026-10-01T10:00:01Z")
QUERY = "SELECT count(*) FROM plan_policy WHERE flagged;"


def captures():
    with disposable_postgres() as sql:
        sql("""CREATE UNLOGGED TABLE plan_policy (id integer, flagged boolean);
               INSERT INTO plan_policy SELECT n, n % 100 = 0 FROM generate_series(1, 20000) n;
               VACUUM ANALYZE plan_policy;""")

        def capture():
            plan = decode_json(sql("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) " + QUERY).encode())
            plan[0]["Query Text"] = MARKER
            content = sql(QUERY).encode()
            measured = dict(version=1, scope="plan-policy-fixture", source="local plan",
                            workload="count-flagged", window=dict(**WINDOW, private=MARKER),
                            output_sha256={"response": sha256(content).hexdigest()}, explain=plan,
                            cost={"currency": "USD", "value": 0}, access_token=MARKER)
            return measured, int(content)

        before, before_count = capture()
        sql("CREATE INDEX plan_policy_flagged ON plan_policy (id) WHERE flagged; ANALYZE plan_policy;")
        after, after_count = capture()
        planned = decode_json(sql("EXPLAIN (FORMAT JSON) " + QUERY).encode())
    return before, after, planned, [before_count, after_count]


def cli(*args):
    result = subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), *map(str, args)],
                            capture_output=True, timeout=10)
    return result.returncode, result.stdout, result.stderr


def write(path, value):
    path.write_text(as_json(value))
    return path


def measure(contract):
    baseline, indexed, planned, counts = captures()
    rows = {}
    with TemporaryDirectory(prefix="frugal-plan-policy-") as directory:
        scratch = Path(directory)
        candidate_path, baseline_path = scratch / "plan.json", scratch / "before.json"
        output_path, policy_path = scratch / "after.json", scratch / "policy.json"
        indexed_path = scratch / "indexed.json"
        write(candidate_path, indexed)
        status, summary, _ = cli("import-postgres-plan", candidate_path)
        if status:
            raise ValueError("default plan importer failed")
        legacy_after = decode_json(summary)
        status, help_text, _ = cli("import-postgres-plan", "--help")
        available = status == 0 and b"--measurement" in help_text
        if available:
            status, reading, _ = cli("import-postgres-plan", candidate_path, "--measurement")
            if status:
                raise ValueError("indexed measurement export failed")
            indexed_path.write_bytes(reading)
        status, summary, _ = cli("import-postgres-plan", write(candidate_path, baseline))
        if status:
            raise ValueError("default plan importer failed")
        legacy_before = decode_json(summary)
        if available:
            status, reading, _ = cli("import-postgres-plan", candidate_path, "--measurement")
            if status:
                raise ValueError("baseline measurement export failed")
            baseline_path.write_bytes(reading)
        for name in contract["scenarios"]:
            raw = deepcopy(indexed)
            policy = dict(version=1, scope=baseline["scope"], workload=baseline["workload"], match_outputs=["response"],
                          match={OUTPUT: "count"},
                          constraints=[dict(id="scan-growth", metric=VISITS, unit="count", op="max_increase", limit=0)])
            if name == "regression":
                raw = deepcopy(baseline)
            elif name == "changed-output":
                raw["output_sha256"]["response"] = sha256(b"201\n").hexdigest()
            elif name == "missing-output":
                del raw["output_sha256"]
            elif name == "bad-digest":
                raw["output_sha256"]["response"] = MARKER
            elif name == "different-workload":
                raw["workload"] = "different-count"
            elif name == "planned-only":
                raw["explain"] = planned
            elif name == "cost-unavailable":
                policy["constraints"].append(dict(id="cost", metric="cost", unit="USD", op="max", limit=0))
            elif name == "missing-scan":
                raw["explain"][0]["Plan"]["Plans"][0].pop("Actual Rows")
            row = dict(available=available, legacy=[legacy_before["row_visits_proxy"], legacy_after["row_visits_proxy"]],
                       counts=counts, export_status=None, gate=None)
            if available:
                status, normalized, errors = cli("import-postgres-plan", write(candidate_path, raw), "--measurement")
                row["export_status"] = status
                row["private"] = MARKER.encode() not in normalized + errors
                if status == 0:
                    sample = decode_json(normalized)
                    usage = sample["usage"]
                    row.update(version=sample["version"], coverage=sample["coverage"],
                               no_cost="cost" not in sample and "pricing" not in sample,
                               window=sample["window"], values=[usage[key]["value"] for key in (VISITS, OUTPUT, READS)],
                               known_duration=usage["postgres/execution_ms"]["value"] is not None)
                    output_path.write_bytes(normalized)
                    reference = indexed_path if name == "regression" else baseline_path
                    code, report, error = cli("check", write(policy_path, policy), output_path,
                                              "--baseline", reference, "--kind", "measured")
                    row["private"] &= MARKER.encode() not in report + error
                    decision = decode_json(report) if code in {0, 1} else {}
                    row["gate"] = [code, [item["status"] for item in decision.get("checks", [])],
                                   decision.get("output_match", {}).get("response")]
            rows[name] = row
    return rows


def compare(rows, baseline, contract):
    return all(not baseline[key]["available"] and row["available"] is True and row["private"] is True
               and row["legacy"] == baseline[key]["legacy"] == ["20000", "200"]
               and row["counts"] == baseline[key]["counts"] == [200, 200]
               and row["export_status"] == (2 if key in contract["invalid"] else 0)
               and row["gate"] == contract["targets"].get(key)
               and (key in contract["invalid"] or (row["coverage"] == "partial" and row["no_cost"] is True
                   and row["version"] == 1 and row["window"] == contract["window"] and row["known_duration"] is True
                   and row["values"][:2] == [contract["scan_values"].get(key, "200"), "1"]))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
