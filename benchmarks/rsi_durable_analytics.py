"""Validate a diagnostic import of Cloudflare Durable Objects Analytics."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json, decode_json
from engine.imports import cloudflare_snapshot

SUITE = "durable-object-analytics-estimates"
PROTOCOL = "rsi/durable-analytics-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_analytics.py"
INVOCATIONS = "durableObjectsInvocationsAdaptiveGroups"
PERIODIC = "durableObjectsPeriodicGroups"
STORAGE = "durableObjectsStorageGroups"
ESTIMATES = ("invocation_requests", "response_body_bytes", "periodic_cpu_time", "max_stored_bytes")
PRIVATE = "PRIVATE_EXPORT_IDENTIFIER"


def document(accounts, **extra):
    return dict(version=1, account="object-account", scope="local-review",
                window=dict(start="2026-12-01T00:00:00Z", end="2026-12-02T00:00:00Z"),
                response=dict(data=dict(viewer=dict(accounts=accounts)), **extra))


def compact(report):
    estimates = report["estimates"]
    return dict(values=[estimates[name]["value"] for name in ESTIMATES],
                coverage=report["coverage"], kind=report["kind"], sampling=report["sampling"],
                scope=report["scope"], units=[estimates[name]["unit"] for name in ESTIMATES],
                usage={key: row["value"] for key, row in report["usage"].items()},
                private=PRIVATE in as_json(report))


def measure(contract):
    before = cloudflare_snapshot(document([{
        "workersInvocationsAdaptive": [{"sum": dict(requests=44, errors=1, subrequests=15)}]
    }]))
    rows = dict(workers=decode_json(as_json(before)))
    if not (ROOT / "engine/durable_analytics.py").exists():
        return dict(rows, **dict.fromkeys(set(contract["scenarios"]) - rows.keys()))
    from engine.durable_analytics import analytics_snapshot

    source = {INVOCATIONS: [{"sum": dict(requests="25.5", responseBodySize=48012)}],
              PERIODIC: [{"sum": dict(cpuTime=1204500, duration=878)}],
              STORAGE: [{"max": dict(storedBytes=10244301)}], "accountTag": PRIVATE}
    examples = {
        "reviewed": document([source], errors=None),
        "zero": document([{INVOCATIONS: [{"sum": dict(requests=0, responseBodySize=0)}],
                           PERIODIC: [{"sum": dict(cpuTime=0)}], STORAGE: [{"max": dict(storedBytes=0)}]}]),
        "missing": document([{INVOCATIONS: [], PERIODIC: None, "accountTag": PRIVATE}]),
        "null-field": document([{INVOCATIONS: [{"sum": dict(requests=50, responseBodySize=None)}]}]),
        "multiple-accounts": document([source, source]),
        "provider-error": document([source], errors=[{"message": PRIVATE}]),
        "grouped": document([dict(source, **{STORAGE: [
            {"dimensions": {"namespaceId": PRIVATE}, "max": dict(storedBytes=80)}
        ]})]),
        "multiple-rows": document([dict(source, **{PERIODIC: source[PERIODIC] * 2})]),
        "wrong-aggregate": document([dict(source, **{STORAGE: [{"sum": dict(storedBytes=80)}]})]),
        "negative": document([dict(source, **{STORAGE: [{"max": dict(storedBytes=-1)}]})]),
    }
    for name, fixture in examples.items():
        try:
            rows[name] = decode_json(as_json(compact(analytics_snapshot(fixture))))
        except ValueError:
            rows[name] = "invalid"
    with TemporaryDirectory() as directory:
        path = Path(directory) / "analytics.json"
        command = [sys.executable, str(ROOT / "scripts/frugal.py"), "import-cloudflare-durable", str(path)]
        path.write_text(as_json(examples["reviewed"]), encoding="utf-8")
        good = subprocess.run(command, capture_output=True, timeout=10)
        path.write_text(as_json(examples["provider-error"]), encoding="utf-8")
        bad = subprocess.run(command, capture_output=True, timeout=10)
        rows["cli"] = (good.returncode == 0 and compact(decode_json(good.stdout)) == rows["reviewed"]
                       and bad.returncode == 2 and PRIVATE.encode() not in bad.stdout + bad.stderr)
    return rows


def compare(rows, reference, contract):
    if rows["workers"] != reference["workers"] or not rows["cli"] or reference["cli"] is not None:
        return False
    for name, values in contract["estimates"].items():
        expected = dict(contract["report"], values=values)
        if rows[name] != expected or reference[name] is not None:
            return False
    return all(rows[name] == "invalid" and reference[name] is None for name in contract["invalid"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
