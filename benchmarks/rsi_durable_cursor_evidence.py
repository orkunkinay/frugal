"""Feed reviewed SQLite cursor states into measured policy checks."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json, decode_json, load
from engine.measurement import measurement
from engine.policy import check

SUITE = "durable-object-cursor-evidence"
PROTOCOL = "rsi/durable-cursor-evidence-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_cursor_evidence.py"
TRACE = "rsi/evidence/durable-object-bounded-cursor.json"
SCOPE = "local-page-replay"
KEYS = ("objects/sqlite_rows_read", "objects/sqlite_rows_written")
PRIVATE = "private-test-query-data"


def request(cursors, expected=1):
    return dict(version=1, account="objects", scope=SCOPE, workload="same-first-page",
                window=dict(start="2026-12-01T00:00:00Z", end="2026-12-02T00:00:00Z"),
                expected_cursors=expected, cursors=cursors, workload_sha256="a" * 64,
                output_sha256={"page": "b" * 64})


def row(status, reads, writes):
    return dict(status=status, rowsRead=reads, rowsWritten=writes)


def decide(convert, record):
    policy = dict(version=1, scope=SCOPE, constraints=[
        dict(id="page-read-cap", metric=KEYS[0], unit="count", op="max", limit=10, allow_bounded=True),
    ])
    result = check(policy, measurement(convert(request([record]))))
    return [result["checks"][0]["status"], result["pass_"]]


def compact(report):
    return dict(values=[report["usage"][key]["value"] for key in KEYS],
                lower=[report.get("usage_bounds", {}).get(key, {}).get("low") for key in KEYS],
                diagnostics=report["diagnostics"],
                partial_scope=report["coverage"] == "partial" and report["kind"] == "measured",
                fingerprints=report["workload_sha256"] == "a" * 64 and report["output_sha256"] == {"page": "b" * 64})


def measure(contract):
    if not (ROOT / "engine/durable_sql.py").is_file():
        return dict.fromkeys(contract["scenarios"])
    from engine.durable_sql import cursor_measurement

    local = load(ROOT / TRACE)["rows"]
    baseline = local["baseline"]["cases"]["primary"]
    bounded = local["bounded"]["cases"]["primary"]
    costly = local["bounded"]["cases"]["dense"]
    fixtures = {
        "final": request([row("final", bounded["reads"], 0)]),
        "partial": request([row("partial", baseline["initial"], 0)]),
        "mixed": request([row("final", 6, 2), row("partial", 4, None)], 2),
        "partial-field": request([row("final", None, 3)]),
        "failed": request([row("failed", 900, 7)]),
        "missing": request([row("final", 6, 0)], 2),
        "unknown-expected": request([row("final", 6, 0)], None),
        "zero": request([], 0),
        "excess": request([row("final", 6, 0)], 0),
        "negative": request([row("partial", -1, 0)]),
        "fractional": request([row("partial", "1.5", 0)]),
        "invalid-status": request([row("done", 6, 0)]),
        "private-field": request([dict(row("final", 6, 0), sql=PRIVATE)]),
    }
    rows = {}
    for name, fixture in fixtures.items():
        try:
            rows[name] = compact(cursor_measurement(fixture))
        except ValueError:
            rows[name] = "invalid"
    rows["policy"] = [decide(cursor_measurement, rec) for rec in
                      (row("final", bounded["reads"], 0), row("partial", baseline["initial"], 0),
                       row("final", baseline["reads"], 0), row("partial", costly["initial"], 0))]
    with TemporaryDirectory() as directory:
        path = Path(directory) / "measurement.json"
        command = [sys.executable, str(ROOT / "scripts/frugal.py"), "import-cloudflare-durable-sql", str(path)]
        path.write_text(as_json(fixtures["final"]), encoding="utf-8")
        good = subprocess.run(command, capture_output=True, timeout=10)
        path.write_text(as_json(fixtures["private-field"]), encoding="utf-8")
        bad = subprocess.run(command, capture_output=True, timeout=10)
        rows["cli"] = (good.returncode == 0 and compact(decode_json(good.stdout)) == rows["final"]
                       and bad.returncode == 2 and PRIVATE.encode() not in bad.stderr + bad.stdout)
    return rows


def compare(rows, reference, contract):
    return rows == contract["expected"] and all(row is None for row in reference.values())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(TRACE,))
