"""Sweep equal demand through two measured D1 workload shapes."""

from decimal import Decimal
import inspect
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import comparison
from engine.cost import prices
from engine.data import as_json, load

SUITE = "matched-demand-cost-sweep"
PROTOCOL = "rsi/matched-demand-sweep-protocol-v1.json"
HARNESS = "benchmarks/rsi_matched_demand_sweep.py"
EVIDENCE = "rsi/evidence/d1-partial-index-tradeoff.json"
AXIS = "archive_batches"
VALUES = [0, 600000, 650000, 1000000]
DATE = "2026-12-03"


def datum(value):
    return dict(value=value, evidence="assumed", source="Local replay scenario")


def workload(stage, *, default=0):
    storage = Decimal(stage["migration"]["bytes"]) / 10**9
    variables = {AXIS: datum(default), "archive_reads": datum(stage["archive_listing"]["reads"]),
                 "active_reads": datum(stage["active_listing"]["reads"] * 100000),
                 "ingest_writes": datum(stage["archive_ingest"]["writes"] * 10000), "storage": datum(storage)}
    formulas = {("worker/d1_rows_read", "count"): "active_reads + archive_reads * archive_batches",
                ("worker/d1_rows_written", "count"): "ingest_writes",
                ("inventory/d1_storage_gb_month", "GB-month"): "storage"}
    return dict(version=1, scope="hypothetical-d1-account", workload="history-listing", coverage="complete",
                currency="USD", accounts={"worker": "cloudflare-workers-paid", "inventory": "cloudflare-d1-storage-paid"},
                variables=variables, metrics={"archive": {"expression": AXIS, "unit": "count"}},
                terms=[dict(meter=meter, unit=unit, expression=expression, source="Local replay scenario")
                       for (meter, unit), expression in formulas.items()])


def background(before, reads, writes, storage):
    return dict(version=1, scope=before["scope"], evidence="assumed", source="Fixed illustrated co-usage",
                usage={"worker/d1_rows_read": dict(unit="count", value=reads),
                       "worker/d1_rows_written": dict(unit="count", value=writes),
                       "inventory/d1_storage_gb_month": dict(unit="GB-month", value=storage)})


def exact(value):
    return None if value is None else format(Decimal(value).normalize(), "f")


def summary(report):
    return dict(points=[[int(point["value"]), point["direction"], exact(point["delta"])] for point in report["points"]],
                brackets=[[int(value) for value in pair] for pair in report["brackets"]],
                ties=[int(value) for value in report["ties"]], apply_to=report.get("apply_to"))


def measure(contract):
    profile_book = prices(load(ROOT / "pricing/catalog.json"))
    variants = load(ROOT / EVIDENCE)["rows"]["5"]
    supported = "apply_to" in inspect.signature(comparison.sweep_workloads).parameters
    rows = {}
    for name in contract["scenarios"]:
        before, after = (workload(variants[arm]["stage"], default=default)
                         for arm, default in (("full", 0), ("partial", 95 if name == "different-defaults" else 0)))
        shared = background(before, 25000000000, 50000000, 5)
        as_of, axis, points, mode = DATE, AXIS, VALUES, "both"
        if name == "write-headroom":
            shared = background(before, 25000000000, 0, 0)
        elif name == "read-headroom":
            shared = background(before, 0, 50000000, 0)
        elif name == "unknown":
            shared["usage"]["worker/d1_rows_read"]["value"] = None
        elif name == "stale":
            as_of = "2027-03-01"
        elif name == "mismatched":
            before["metrics"]["archive"]["expression"] = AXIS + " + 1"
        elif name == "missing-axis":
            before["variables"]["history"] = before["variables"].pop(AXIS)
        elif name == "invalid-mode":
            mode = "baseline"
        elif name == "invalid-order":
            points = [0, 650000, 600000]
        elif name == "legacy":
            before["metrics"]["archive"]["expression"] = after["metrics"]["archive"]["expression"] = "0"
        elif name == "cli":
            if not supported:
                rows[name] = None
                continue
            with TemporaryDirectory() as directory:
                files = []
                for label, data in (("first", before), ("second", after), ("shared", shared),
                                    ("axis", dict(version=1, variable=axis, values=points, apply_to=mode))):
                    path = Path(directory) / (label + ".json")
                    path.write_text(as_json(data))
                    files.append(str(path))
                a, b, context, sweep = files
                output = subprocess.check_output(
                    [sys.executable, str(ROOT / "scripts/frugal.py"), "compare-workloads", a, b, "--demand",
                     "archive", "--shared-usage", context, "--sweep", sweep, "--as-of", as_of], timeout=15)
                rows[name] = summary(json.loads(output))
            continue
        if not supported and name != "legacy":
            rows[name] = None
            continue
        options = {} if name == "legacy" else {"apply_to": mode}
        try:
            with patch.object(comparison, "simulate", wraps=comparison.simulate) as simulation:
                result = comparison.sweep_workloads(before, after, profile_book, "archive", axis, points, as_of,
                                                    shared_usage=shared, **options)
        except ValueError as error:
            rows[name] = {"error": str(error)}
            continue
        rows[name] = summary(result)
        rows[name]["simulations"] = simulation.call_count
    return rows


def compare(rows, baseline, contract):
    return (rows["legacy"] == baseline["legacy"] and
            all(rows[name] == expected and baseline[name] is None for name, expected in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(EVIDENCE,))
