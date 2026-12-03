"""Validate redacted D1 query-row evidence through measured policy checks."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json, decode_json
from engine.measurement import measurement
from engine.policy import check

SUITE = "d1-query-row-evidence"
PROTOCOL = "rsi/d1-row-metadata-protocol-v1.json"
HARNESS = "benchmarks/rsi_d1_row_metadata.py"
SCOPE = "fictional-d1-replay"


def row(read, wrote):
    return dict(success=True, meta=dict(rows_read=read, rows_written=wrote))


def fixture(name):
    params = dict(version=1, account="workers", scope=SCOPE, workload="same-checkout",
                  window=dict(start="2026-12-01T00:00:00Z", end="2026-12-02T00:00:00Z"),
                  expected_statements=2, statements=[row(5000, 0), row(45, 3)],
                  workload_sha256="a" * 64, output_sha256={"results": "b" * 64})
    if name == "missing-statement":
        params["statements"].pop()
    elif name == "null-expected":
        params["expected_statements"] = None
    elif name == "partial-meta":
        params["statements"][1]["meta"].pop("rows_read")
    elif name == "failed":
        params["statements"][1]["success"] = False
    elif name == "no-meta":
        params["statements"][1].pop("meta")
    elif name == "real-zero":
        params.update(expected_statements=0, statements=[])
    elif name == "excess":
        params["expected_statements"] = 1
    elif name == "private-result":
        params["statements"][0]["results"] = [{"secret": "sensitive-fixture"}]
    elif name == "private-meta":
        params["statements"][0]["meta"]["query"] = "sensitive-fixture"
    elif name == "negative":
        params["statements"][0]["meta"]["rows_written"] = -1
    elif name == "fraction":
        params["statements"][0]["meta"]["rows_read"] = "1.5"
    elif name == "invalid-status":
        params["statements"][0]["success"] = 1
    return params


def decision(convert):
    data = fixture("matched")
    original = measurement(convert(data))
    data["statements"] = [row(10, 0), row(45, 8)]
    candidate = measurement(convert(data))
    limits = dict(version=1, scope=SCOPE, match_window="exact", match_workload_digest=True,
                  match_outputs=["results"], constraints=[
                      dict(id="reads", metric="workers/d1_rows_read", unit="count", op="max_increase", limit=0),
                      dict(id="writes", metric="workers/d1_rows_written", unit="count", op="max_increase", limit=0),
                  ])
    report = check(limits, candidate, original)
    return [[rule["status"], format(rule["result"], "f")] for rule in report["checks"]], report["output_match"], report["pass_"]


def compact(answer):
    keys = [f"workers/d1_rows_{kind}" for kind in ("read", "written")]
    diagnostics = answer["diagnostics"]
    return [[answer["usage"][key]["value"] for key in keys],
            [answer.get("usage_bounds", {}).get(key) for key in keys],
            [diagnostics[key] for key in ("expected_statements", "observed_statements", "failed_statements", "missing_statements")],
            answer["coverage"], answer["workload_sha256"] == "a" * 64 and answer["output_sha256"] == {"results": "b" * 64}]


def evaluate(name):
    try:
        from engine.d1 import query_measurement
    except ModuleNotFoundError as error:
        if error.name != "engine.d1":
            raise
        return None
    if name == "measured-policy":
        return list(decision(query_measurement))
    raw = fixture(name)
    try:
        outcome = query_measurement(raw)
    except ValueError:
        return "invalid"
    if name == "cli":
        with TemporaryDirectory(prefix="frugal-d1-query-rows-") as folder:
            path = Path(folder) / "responses.json"
            path.write_text(as_json(raw), encoding="utf-8")
            result = subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), "import-cloudflare-d1", str(path)],
                                    capture_output=True, timeout=10, check=True)
            if result.stderr or decode_json(result.stdout) != outcome:
                return "cli-mismatch"
    return compact(outcome)


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return rows == contract["expected"] and all(value is None for value in baseline.values())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
